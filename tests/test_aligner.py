import time

import numpy as np

from karaoke.lyrics.aligner import Aligner, Stretch, find_stretch, heard_so_far, in_order, place
from karaoke.lyrics.refine import agrees
from karaoke.lyrics.matching import is_exclamation, misplaced
from karaoke.lyrics.songbook import SongBook
from karaoke.lyrics.words import RATE, WordTimer
from karaoke.spotify.timeline import Sample, Timeline, Track

LINES = [{"time": 5.0 * n, "text": f"line {n}"} for n in range(1, 9)]


def test_a_stretch_has_whole_lines_only():
    assert find_stretch(LINES, 0, begin=0, end=22) == Stretch(4.2, 19.9, [0, 1, 2])  # the line at 20 may not be over yet
    assert find_stretch(LINES, 1, begin=12, end=27) == Stretch(15.2, 25.9, [2, 3])
    assert find_stretch(LINES, 0, begin=0, end=6) is None


def test_a_stretch_is_never_longer_than_the_model_takes():
    stretch = find_stretch(LINES, 0, begin=0, end=39)
    assert stretch.end - stretch.begin <= 28 and stretch.lines[-1] == 5


def test_the_last_line_ends_with_the_song():
    assert find_stretch(LINES, 0, begin=20, end=42.9, duration=43).lines[-1] == 7
    assert find_stretch(LINES, 0, begin=20, end=42, duration=100).lines[-1] == 6


def test_empty_lines_are_not_asked_for():
    lines = [{"time": 1.0, "text": "one"}, {"time": 4.0, "text": ""}, {"time": 9.0, "text": "two"}, {"time": 12.0, "text": "three"}]
    assert find_stretch(lines, 0, begin=0, end=12).lines == [0, 2]


def test_lyrics_without_times_go_as_far_as_the_live_model_heard():
    lines = [{"time": 0, "text": text} for text in ("one", "two", "three", "four")]
    heard = heard_so_far(lines, [10.0, 14.0, 18.0, None])
    assert find_stretch(heard, 0, begin=0, end=20) == Stretch(9.2, 17.9, [0, 1])
    assert find_stretch(heard_so_far(lines, []), 0, begin=0, end=20) is None


def test_words_come_back_in_their_own_line():
    stretch = Stretch(10.0, 20.0, [3, 5, 6])
    intervals = [(1, 1.5), (1.5, 2), (4, 4.5), None, (8, 8.2), (9, 9.5)]
    presence = [0.9, 0.9, 0.8, 0.0, 0.05, 0.04]
    # Of the second line one word is not sung; the third line is not there at all.
    assert place(stretch, ["one two", "three four", "five six"], intervals, presence) == {
        3: {0: [11, 11.5], 1: [11.5, 12]}, 5: {0: [14, 14.5]}}


TANGLED = {0: [36.92, 47.34], 1: [37.15, 47.34], 2: [39.77, 47.34], 3: [39.92, 47.34]}  # from "Precious Little Diamond"


def test_a_line_whose_words_run_through_each_other_is_not_used(tmp_path):
    stretch = Stretch(0.0, 20.0, [0, 1])
    intervals = [(1, 1.5), (1.4, 2), (5, 12), (5.2, 12), (7, 12)]
    assert place(stretch, ["one two", "three four five"], intervals, [0.9] * 5) == {0: {0: [1, 1.5], 1: [1.4, 2]}}
    songs = SongBook(tmp_path)
    songs.update("a", lines=LINES, timed=True, words={0: {0: [5.0, 5.5]}, 1: TANGLED}, aligned=[0, 1])
    assert SongBook(tmp_path).aligned("a") == {0} and SongBook(tmp_path).get("a")["words"] == {0: {0: [5.0, 5.5]}}


def test_a_word_never_runs_into_the_next_line():
    assert in_order({0: [10.0, 10.5], 1: [11.0, 20.5]}, until=12.0) == {0: [10.0, 10.5], 1: [11.0, 12.0]}
    assert in_order({0: [10.0, 18.0], 1: [11.0, 11.5]}, until=12.0) == {0: [10.0, 11.0], 1: [11.0, 11.5]}
    assert in_order({0: [10.0, 10.5], 1: [13.0, 13.5]}, until=12.0) == {0: [10.0, 10.5]}  # sung through the next line
    assert in_order({0: [10.0, 10.5], 1: [11.0, 15.0]}, until=None) == {0: [10.0, 10.5], 1: [11.0, 15.0]}


def test_a_word_that_jumps_ahead_or_back_is_left_out():
    words = {0: [10.0, 10.2], 1: [14.0, 14.2], 2: [10.4, 10.6], 3: [10.8, 11.0]}
    assert in_order(words, until=None) == {0: [10.0, 10.2], 2: [10.4, 10.6], 3: [10.8, 11.0]}


def test_a_long_word_in_a_saved_song_does_not_hold_up_the_lyrics(tmp_path):
    songs = SongBook(tmp_path)
    songs.update("a", lines=LINES[:2], timed=True, words={0: {0: [5.0, 5.5], 1: [6.0, 16.0]}, 1: {0: [10.0, 10.5]}}, aligned=[0, 1])
    timer = WordTimer(listen=hears_nothing, songs=songs)
    assert timer.words("a")[0] == {0: [5.0, 5.5], 1: [6.0, 10.0]}


def test_a_placed_line_goes_before_what_the_live_model_learns(tmp_path):
    songs = SongBook(tmp_path)
    songs.update("a", lines=LINES, timed=True)
    songs.align("a", {0: {0: [5.0, 5.4], 1: [5.4, 6.0]}})
    songs.learn("a", found={(0, 0): (7, 8, 0), (0, 1): (8, 9, 0), (1, 0): (10, 11, 0)}, heard_lines={0, 1}, shift=0.1)
    assert songs.get("a")["words"] == {0: {0: [5.0, 5.4], 1: [5.4, 6.0]}, 1: {0: [10, 11]}}
    assert SongBook(tmp_path).aligned("a") == {0}


def test_a_line_that_turns_out_to_be_elsewhere_is_placed_again(tmp_path):
    songs = SongBook(tmp_path)
    songs.update("a", lines=LINES, timed=False)
    songs.align("a", {0: {0: [5.0, 5.4]}, 1: {0: [9.0, 9.4]}})
    words, starts = songs.keep_aligned("a", {0: {0: [5.5, 6.0]}, 1: {0: [30.0, 31.0]}}, [5.5, 30.0, None])
    assert (words, starts) == ({0: {0: [5.0, 5.4]}, 1: {0: [30.0, 31.0]}}, [5.0, 30.0, None])
    assert songs.aligned("a") == {0}


def test_a_guess_of_the_live_model_does_not_move_a_placed_line(tmp_path):
    songs = SongBook(tmp_path)
    songs.update("a", lines=LINES, timed=False)
    songs.align("a", {1: {0: [45.4, 45.6]}})
    heard = {0: {0: [39.8, 40.0]}, 2: {0: [50.8, 51.0]}}  # line 1 was not understood, so its start lies somewhere in between
    words, starts = songs.keep_aligned("a", heard, [39.8, 42.3, 50.8])
    assert words[1] == {0: [45.4, 45.6]} and starts == [39.8, 45.4, 50.8]
    songs.keep_aligned("a", {0: {0: [60.0, 60.2]}, 2: {0: [70.0, 70.2]}}, [60.0, 65.0, 70.0])
    assert songs.aligned("a") == set()  # the lines around it are elsewhere


def test_placed_words_that_connect_are_not_a_guess():
    placed = {0: {n: [10.0 + n, 11.0 + n] for n in range(12)}}
    late = {0: {n: [13.0 + n, 14.0 + n] for n in range(12)}}
    assert not agrees(late, placed, sung=[[0, 60]], placed={0})


def test_placed_lines_stay_when_the_whole_song_was_worked_out(tmp_path):
    songs = SongBook(tmp_path)
    songs.update("a", lines=LINES[:3], timed=False)
    songs.align("a", {0: {0: [5.0, 7.0], 1: [7.0, 8.0]}})
    songs.refine("a", {0: {0: [5.0, 5.4], 1: [5.4, 8.0]}, 1: {0: [10.0, 10.4]}})
    assert songs.get("a")["words"] == {0: {0: [5.0, 7.0], 1: [7.0, 8.0]}, 1: {0: [10.0, 10.4]}}
    assert songs.is_refined("a") and not songs.is_placed("a")


def nothing():
    pass


def fail():
    raise OSError("no internet")


def one_word_per_second(sound, words):
    return [(float(n), n + 0.5) for n in range(len(words))], [1.0] * len(words)


def hears_nothing(vocals):
    scores = np.full((len(vocals) // 320, 31), -8.0)
    scores[:, 0] = 0
    return scores


def wait_for(aligner):
    for _ in range(1000):
        if aligner.wake():
            return
        time.sleep(0.01)
    raise AssertionError("still busy")


def play(songs, lines, seconds=22):
    """Lets the timer hear the start of song "a". Returns its words."""
    aligner = Aligner(run=one_word_per_second, prepare=nothing)
    timer = WordTimer(listen=hears_nothing, songs=songs, aligner=aligner)
    timeline = Timeline()
    timeline.add(Sample(second=0, position=0, playing=True, track=Track("a", "", "", "", 100)))
    wait_for(aligner)
    timer.add(np.random.default_rng(0).normal(0, 0.1, (seconds * RATE, 2)), rate=RATE, second=0)
    timer.update(timeline, get_lines=lambda _track: lines)
    wait_for(aligner)
    timer.close()
    return timer.words("a")


def test_the_words_of_a_song_are_placed_while_it_plays(tmp_path):
    songs = SongBook(tmp_path)
    songs.update("a", lines=LINES, timed=True)
    assert play(songs, LINES)[0] == {0: [4.2, 4.7], 1: [5.2, 5.7]}
    assert songs.aligned("a") == {0, 1, 2}


def test_a_song_from_before_fusealign_is_placed_again(tmp_path):
    songs = SongBook(tmp_path)
    late = [{**line, "time": line["time"] + 30} for line in LINES]  # its words say where the lines really are
    songs.update("a", lines=late, timed=True, refined=True, words={n: {0: [line["time"], line["time"] + 1]} for n, line in enumerate(LINES)})
    assert len(play(songs, late)) == len(LINES)
    assert songs.aligned("a") == {0, 1, 2} and songs.is_refined("a")


def test_without_the_model_the_song_goes_on(tmp_path):
    aligner = Aligner(run=one_word_per_second, prepare=fail)
    aligner.wake()
    time.sleep(0.5)
    assert not aligner.wake()  # so it is never asked
    aligner.close()


def test_the_model_leaves_the_memory_when_there_is_nothing_to_place(monkeypatch):
    aligner = Aligner(run=one_word_per_second, prepare=nothing)
    aligner.rest()
    wait_for(aligner)
    process = aligner._process
    aligner.rest()
    assert aligner._process is process  # it was just needed
    monkeypatch.setattr("karaoke.lyrics.aligner.REST", 0)
    aligner.rest()
    assert aligner._process is None
    wait_for(aligner)  # and it comes back for the next song
    aligner.close()


def test_an_exclamation_in_the_place_of_another_one_is_not_used(tmp_path):
    """From "Use Somebody": the second of four was put at the third, 6 seconds late."""
    due = [73.2, 80.4, 87.3, 88.7, 95.6, 102.8, 109.8, 115.5]
    begins = [73.2, 80.4, 87.3, 88.8, 102.03, 102.02, 109.0, 115.5]
    lines = [{"time": t, "text": "(Oh, oh)" if 3 <= n <= 6 else "some words"} for n, t in enumerate(due)]
    words = {n: {0: [t, t + 0.5]} for n, t in enumerate(begins)}
    songs = SongBook(tmp_path)
    songs.update("a", lines=lines, timed=True)
    songs.align("a", words)
    assert songs.aligned("a") == {0, 1, 2, 3, 5, 6, 7} and 4 not in songs.get("a")["words"]
    songs.update("a", words=words, aligned=list(range(8)))  # as an earlier version saved it
    assert SongBook(tmp_path).aligned("a") == {0, 1, 2, 3, 5, 6, 7}


def test_other_lines_only_have_to_be_in_order():
    lines = [{"time": 5.0 * n, "text": "some words"} for n in range(8)]
    words = {n: {0: [5.0 * n, 5.0 * n + 1]} for n in range(8)}
    assert misplaced(words | {3: {0: [18.0, 19.0]}}, set(range(8)), lines) == set()  # the lyrics can be what is wrong
    assert misplaced(words | {3: {0: [20.5, 21.0]}}, set(range(8)), lines) == {3}


def test_exclamations_are_recognised():
    assert all(is_exclamation(text) for text in ("(Oh, oh)", "La la la", "Hey! Yeah", "Ooh", "Na-na-na"))
    assert not any(is_exclamation(text) for text in ("Oh my love", "", "Mama", "Home"))
