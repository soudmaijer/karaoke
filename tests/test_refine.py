import time

import numpy as np

from karaoke.lyrics.refine import Refiner, SongRecorder, agrees, place_words
from karaoke.lyrics.songbook import SongBook
from karaoke.spotify.timeline import Track

RATE = 100
SONG = Track(id="a", title="A", artist="X", album="", duration=20)
NEXT = Track(id="b", title="B", artist="X", album="", duration=20)


def recorder(wanted=True):
    songs = []
    return SongRecorder(RATE, is_wanted=lambda _id: wanted, on_complete=songs.append), songs


def second(value=0.0):
    return np.full((RATE, 2), value, np.float32)


def test_a_complete_song_is_handed_over_once():
    recording, songs = recorder()
    for end in range(1, 21):
        recording.add(SONG, end + 0.1, second(end))
    recording.finish()
    recording.add(NEXT, 1, second())
    assert len(songs) == 1
    assert abs(songs[0].begin - 0.1) < 0.01 and len(songs[0].sound) >= 18 * RATE


def test_a_song_that_was_not_heard_completely_is_not():
    recording, songs = recorder()
    for end in range(1, 11):
        recording.add(SONG, end, second())
    recording.add(NEXT, 1, second())  # skipped halfway
    for end in range(8, 21):
        recording.add(SONG, end, second())  # started halfway
    for end in [*range(1, 5), *range(9, 21)]:
        recording.add(NEXT, end, second())  # jumped ahead
    recording.finish()
    assert songs == []


def test_a_pause_does_not_spoil_the_recording():
    recording, songs = recorder()
    for end in range(1, 11):
        recording.add(SONG, end, second())
    recording.finish()  # paused
    for end in range(11, 21):
        recording.add(SONG, end + 0.05, second())
    assert len(songs) == 1


def test_nothing_is_recorded_of_a_song_that_is_done():
    recording, songs = recorder(wanted=False)
    for end in range(1, 21):
        recording.add(SONG, end, second())
    assert songs == []


def test_words_that_are_split_differently_get_their_times():
    heard = [["I", 1.0, 1.2], ["m", 1.2, 1.3], ["here", 2.0, 2.4]]
    assert place_words("I'm - here", heard, begin=0.1) == {0: [1.1, 1.4], 2: [2.1, 2.5]}
    assert place_words("heart-break", [["heart", 1.0, 1.2], ["break", 1.3, 1.5]], begin=0) == {0: [1.0, 1.5]}


def test_agreement_with_what_was_heard_live():
    known = {0: {n: [10.0 + n, 10.5 + n] for n in range(12)}}
    late = {0: {n: [13.0 + n, 13.5 + n] for n in range(12)}}
    assert agrees(known, known, sung=[])
    assert not agrees(late, known, sung=[[0, 60]])
    assert agrees(late, {}, sung=[[12, 26]])
    assert not agrees(late, {}, sung=[[40, 50]])
    assert not agrees({}, {}, sung=[[40, 50]])


def test_words_that_were_only_guessed_live_do_not_count():
    """Zombie: half of its words were spread over the singing, so they say nothing about where they are really sung."""
    heard = {0: {n: [10.0 + n, 10.5 + n] for n in range(12)}}
    guessed = {1: {n: [30.0 + n, 31.0 + n] for n in range(12)}}
    better = heard | {1: {n: [33.0 + n / 2, 33.4 + n / 2] for n in range(12)}}
    assert agrees(better, heard | guessed, sung=[])


def refined(songs, answer):
    refiner = Refiner(songs, align=answer)
    recording = SongRecorder(RATE, is_wanted=refiner.is_wanted, on_complete=refiner.add)
    for end in range(1, 21):
        recording.add(SONG, end, second())
    while refiner.is_busy("a"):
        time.sleep(0.01)
    refiner.close()
    return songs.get("a")


def test_lyrics_without_times_become_final(tmp_path):
    songs = SongBook(tmp_path)
    lines = [{"time": 0.0, "text": "high hopes"}, {"time": 0.0, "text": ""}, {"time": 0.0, "text": "again"}]
    songs.update("a", lines=lines, timed=False, starts=[1, None, None], sung=[[4, 12]])
    song = refined(songs, lambda _song, texts: [[["high", 5, 5.5], ["hopes", 6, 7]], [["again", 9, 10]]])
    assert song["refined"] and song["timed"]
    assert song["words"] == {0: {0: [5, 5.5], 1: [6, 7]}, 2: {0: [9, 10]}}
    assert [line["time"] for line in song["lines"]] == [5, 5, 9]
    songs.update_live("a", words={}, shift=3)
    songs.learn("a", found={(0, 0): (1, 2, 0), (0, 1): (2, 3, 0)}, heard_lines={0}, shift=1)
    assert songs.get("a")["words"][0][0] == [5, 5.5]


def test_a_result_that_does_not_fit_is_not_used_and_not_tried_again(tmp_path):
    songs = SongBook(tmp_path)
    songs.update("a", lines=[{"time": 5.0, "text": "again"}], timed=True, words={}, sung=[[4, 8]])
    refined(songs, lambda _song, _texts: [[["again", 15, 16]]])
    assert songs.is_finished("a") and not songs.is_refined("a") and songs.get("a")["words"] == {}


def test_a_song_that_did_not_pass_an_earlier_check_gets_another_chance(tmp_path):
    songs = SongBook(tmp_path)
    songs.update("a", lines=[{"time": 5.0, "text": "again"}], timed=True, words={}, sung=[[4, 8]], refined=False)
    refined(songs, lambda _song, _texts: [[["again", 5, 6]]])
    assert songs.is_refined("a")


def test_a_crash_is_tried_again_next_time(tmp_path):
    songs = SongBook(tmp_path)
    songs.update("a", lines=[{"time": 5.0, "text": "again"}], timed=True)

    def crash(_song, _texts):
        raise OSError("no internet")

    refined(songs, crash)
    assert not songs.is_finished("a")
