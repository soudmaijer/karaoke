import numpy as np

from karaoke.lyrics.matching import FRAME, letters, match, match_song, phrases, sung_frames, tidy, time_lyrics
from karaoke.lyrics.songbook import SongBook
from karaoke.lyrics.words import RATE, WINDOW, Recording, WordTimer
from karaoke.sound.loudness import MAX_GAIN, Levels, Loudness, mix
from karaoke.spotify.timeline import Sample, Timeline, Track

SONG = Track(id="song", title="A", artist="X", album="", duration=100)


def spoken(frames: int, words: list[tuple[str, int]]) -> np.ndarray:
    """Letter probabilities as the model gives them: each letter for one frame, every 3 frames, blank in between."""
    scores = np.full((frames, 31), -8.0)
    scores[:, 0] = -0.1
    for word, start in words:
        for n, letter in enumerate(letters(word)):
            scores[start + 3 * n, letter], scores[start + 3 * n, 0] = -0.1, -4
    return scores


def test_letters_ignore_accents_and_punctuation():
    assert letters("Één,") == letters("een")
    assert letters("2x") == letters("x")
    assert letters("123") == []


def test_words_are_found_where_they_are_sung():
    found, _mumbled = match(spoken(200, [("mijn", 20), ("woonboot", 90)]), [letters("mijn"), letters("woonboot")], [30, 80], slack=100)
    assert [f[0] for f in found] == [20, 90]


def test_repeated_line_uses_the_occurrence_near_its_expected_time():
    scores = spoken(400, [("ideaal", 40), ("ideaal", 300)])
    assert match(scores, [letters("ideaal")], [250], slack=250)[0][0][0] == 300


def test_a_word_that_is_not_heard_is_skipped():
    words = [letters(word) for word in ("mijn", "onverstaanbaar", "woonboot")]
    found, _mumbled = match(spoken(200, [("mijn", 20), ("woonboot", 90)]), words, [20, 50, 90], slack=100)
    assert found[0][0] == 20 and found[1] is None and found[2][0] == 90


def timer(tmp_path, scores):
    result = WordTimer(listen=lambda vocals: scores, songs=SongBook(tmp_path / "songs"))
    result.add(np.random.default_rng(0).normal(0, 0.1, (WINDOW * RATE, 2)), rate=RATE, second=0)
    return result


def line_up(*samples):
    timeline = Timeline()
    for second, position in samples:
        timeline.add(Sample(second=second, position=position, playing=True, track=SONG))
    return timeline


def test_lines_that_are_each_off_differently_are_all_found(tmp_path):
    names, sung = ["nelis", "leentje", "bootje", "gracht"], [2.0, 5.0, 8.0, 11.0]
    scores = spoken(int(WINDOW / FRAME), [(name, int(at / FRAME)) for name, at in zip(names, sung)])
    lines = [{"time": at + off, "text": name} for name, at, off in zip(names, sung, [0, 1.3, -1, -0.8])]
    result = timer(tmp_path, scores)
    result.update(line_up((-1, -1)), get_lines=lambda _track: lines)
    assert [round(line[0][0], 1) for line in result.words("song").values()] == sung
    assert result.words("other") == {}


def test_vocals_from_before_a_seek_are_not_used(tmp_path):
    result = timer(tmp_path, spoken(int(WINDOW / FRAME), []))
    timeline = line_up((0, 0), (10, 60))
    assert result._unbroken(timeline, "song", timeline.at(WINDOW - FRAME)[1]) == 5


def test_music_returns_to_the_original_loudness_without_clipping():
    rng = np.random.default_rng(0)
    loudness = Loudness()
    for _second in range(5):
        original = rng.normal(0, 0.3, (4410, 2)).astype(np.float32)
        gain = loudness.follow(original * 0.6, original * 0.4)
        result = mix(original * 0.6, original * 0.4, gain, lead=0, backing=0)
    assert abs(result.std() / original.std() - 1) < 0.05
    assert np.abs(result).max() <= 1
    loudness.follow(original * 0.01, original * 10)
    assert loudness.gain <= MAX_GAIN


def test_lead_and_backing_vocals_have_their_own_level():
    music = np.zeros((2, 2), np.float32)
    vocals = np.array([[0.3, 0.3], [0.2, -0.2]], np.float32)  # first the middle, then the sides
    assert np.allclose(mix(music, vocals, np.ones((2, 1)), lead=0, backing=1), [[0, 0], [0.2, -0.2]])
    assert np.allclose(mix(music, vocals, np.ones((2, 1)), lead=1, backing=0), [[0.3, 0.3], [0, 0]])


def test_levels_are_limited_and_remembered(tmp_path):
    Levels(memory=tmp_path / "levels.json").set(lead=0.2, backing=7, duet=2)
    assert Levels(memory=tmp_path / "levels.json").as_dict() == {"lead": 0.2, "backing": 1.0, "duet": 2}


def test_a_whole_song_is_matched_even_when_the_lyrics_are_seconds_off():
    names, sung = ["nelis", "leentje", "bootje", "gracht"], [10.0, 20.0, 30.0, 40.0]
    scores = spoken(int(50 / FRAME), [(name, int(at / FRAME)) for name, at in zip(names, sung)])
    found, shift = match_song(scores, [{"time": at - 2.5, "text": name} for name, at in zip(names, sung)], shift=0.0)
    assert [round(found[n, 0][0]) for n in range(4)] == sung
    assert abs(shift - 2.5) < 0.1


def test_recording_only_counts_lines_that_were_heard_completely():
    recording = Recording()
    recording.add(spoken(int(16 / FRAME), []), begin=10, vocals=np.zeros(16 * RATE, np.float32))
    lines = [{"time": time, "text": "la"} for time in (6, 12, 16, 24)]
    assert recording.heard_lines(lines, shift=0) == {1, 2}


def test_lyrics_without_times_get_them_from_the_singing():
    sung = [("nelis", 10.0), ("bootje", 20.0), ("refrein", 30.0), ("bootje", 40.0)]
    scores = spoken(int(50 / FRAME), [(word, int(at / FRAME)) for word, at in sung])
    lines = [{"time": 0, "text": text} for text in ("nelis", "bootje", "onverstaanbaar", "refrein", "bootje", "gracht")]
    found, starts = time_lyrics(scores, lines, from_start=True)
    assert [starts[n] for n in (0, 1, 3, 4)] == [10.0, 20.0, 30.0, 40.0]
    assert 20 < starts[2] < 30
    assert starts[5] is None and (2, 0) not in found


def test_a_line_is_not_stretched_to_a_word_much_later():
    scores = spoken(int(50 / FRAME), [("high", 500), ("hopes", 520), ("high", 1000), ("hopes", 2300), ("bootje", 2350)])
    lines = [{"time": 0, "text": text} for text in ("high hopes", "high hopes", "bootje")]
    found, _starts = time_lyrics(scores, lines, from_start=True)
    assert (1, 0) not in found or (1, 1) not in found or found[1, 1][0] - found[1, 0][0] < 5


def test_phrases_are_split_at_a_breath():
    loudness = np.full(int(10 / FRAME), 0.001)
    for begin, end in ((1, 3), (3.1, 4), (6, 8)):
        loudness[int(begin / FRAME) : int(end / FRAME)] = 0.1
    assert [(round(begin), round(end)) for begin, end in phrases(loudness)] == [(1, 4), (6, 8)]


def test_lines_that_are_not_understood_each_get_their_own_phrase():
    """High Hopes: the chorus is not understood, but every line is one phrase. Lines that look alike must not shift."""
    sung = [(2, 5), (7, 11), (13, 17), (19, 23), (25, 28)]
    singing = np.zeros(int(30 / FRAME), bool)
    for begin, end in sung:
        singing[int(begin / FRAME) : int(end / FRAME)] = True
    scores = spoken(len(singing), [("nelis", 100), ("got", 960), ("good", 980), ("gracht", 1262)])
    lines = [{"time": 0, "text": text} for text in ("nelis", "got high hopes", "got high hopes", "got one good", "gracht", "bootje")]
    found, starts = time_lyrics(scores, lines, from_start=True, singing=singing)
    assert [start and round(start) for start in starts] == [2, 7, 13, 19, 25, None]
    assert round(found[1, 2][1]) == 11  # its words fill the whole phrase


def test_one_line_does_not_take_a_chorus_without_a_breath():
    """Zombie: nothing is understood and there is no silence between the lines, so only their own times tell them apart."""
    singing = np.zeros(int(40 / FRAME), bool)
    singing[int(4 / FRAME) : int(34 / FRAME)] = True
    lines = [{"time": 4 + 6 * n, "text": "zombie zombie"} for n in range(5)]
    found, _shift = match_song(spoken(len(singing), []), lines, shift=0.0, singing=singing)
    for number, line in enumerate(lines):
        assert abs(found[number, 0][0] - line["time"]) < 0.5
        assert abs(found[number, 1][1] - line["time"] - 6) < 0.7


def test_a_line_is_not_split_by_a_long_silence():
    singing = np.zeros(int(20 / FRAME), bool)
    singing[100:200] = singing[600:750] = True
    # "hey" is heard before the silence, but the line belongs to the phrase after it.
    scores = spoken(len(singing), [("hey", 185), ("does", 620), ("anybody", 650)])
    found, _starts = time_lyrics(scores, [{"time": 0, "text": "hey does anybody"}], from_start=True, singing=singing)
    times = [t[0] for t in found.values()]
    assert max(times) - min(times) < 3


def test_a_line_is_not_stretched_over_music_without_singing():
    """Safe and Sound: "Even in a hurricane of frowns" was spread over 14 seconds of trumpet."""
    text = "Even in a hurricane of frowns"
    line = {0: [53.3, 55.6], 1: [55.6, 56.8], 2: [56.8, 57.4], 3: [57.4, 62.6], 4: [62.6, 63.7], 5: [63.7, 67.2]}
    assert tidy(line, text)[5][1] - 53.3 < 7
    assert tidy(line, text, next_line=55.9)[5][1] == 55.9
    assert tidy(line, text)[0][0] == 53.3


def test_a_long_note_stays_but_an_endless_one_is_cut():
    held = {0: [10.0, 11.0], 1: [11.0, 13.0]}
    assert tidy(held, "high hopes") == held
    cut = tidy({0: [10.0, 10.5], 1: [11.0, 18.6]}, "we divide")
    assert cut[1] == [11.0, 13.5]


def test_a_word_far_from_its_line_is_left_out():
    line = {0: [10.0, 10.3], 1: [10.4, 10.8], 2: [15.0, 15.3]}
    assert tidy(line, "even in frowns") == {0: [10.0, 10.3], 1: [10.4, 10.8]}
    assert tidy({}, "even") == {}


def test_the_last_song_is_kept_when_the_music_stops(tmp_path):
    result = timer(tmp_path, spoken(int(WINDOW / FRAME), [("nelis", 100)]))
    lines, timeline = [{"time": 2.0, "text": "nelis"}], line_up((-1, -1))
    result.update(timeline, get_lines=lambda _track: lines)
    assert not result._songs.get("song").get("heard")
    timeline.add(Sample(second=WINDOW, position=WINDOW, playing=False, track=SONG))
    result.add(np.zeros((RATE, 2)), rate=RATE, second=WINDOW)
    result.update(timeline, get_lines=lambda _track: lines)
    assert result._songs.get("song")["heard"] * FRAME > 10


def test_a_quiet_intro_is_not_singing():
    intro = np.full(int(4 / FRAME), 10**-3.9, np.float32)
    assert not sung_frames(intro).any()
    assert phrases(np.concatenate([intro, np.full(int(4 / FRAME), 0.1, np.float32)]))[0][0] > 3.8


def test_playing_a_part_again_keeps_what_was_learned_of_lyrics_without_times(tmp_path):
    songs = SongBook(tmp_path / "songs")
    names, sung = ["nelis", "leentje", "bootje", "gracht"], [2.0, 12.0, 22.0, 32.0]
    lines = [{"time": 0.0, "text": name} for name in names]
    earlier = Recording()
    earlier.scores = spoken(int(40 / FRAME), [(name, int(at / FRAME)) for name, at in zip(names, sung)]).astype(np.float16)
    earlier.context = np.full(len(earlier.scores), 200, np.int32)
    times = np.arange(len(earlier.scores)) * FRAME
    earlier.loudness = np.where(np.isin(times // 1, sung), 0.1, 1e-4).astype(np.float32)  # only singing where a word is
    earlier.save(songs.recording("song"))
    songs.update("song", lines=lines, timed=False, starts=sung, words={n: {0: [t, t + 0.5]} for n, t in enumerate(sung)}, heard=2000)

    again = WordTimer(listen=lambda vocals: spoken(int(WINDOW / FRAME), [("nelis", int(2 / FRAME))]), songs=songs)
    vocals = np.random.default_rng(0).normal(0, 0.1, (WINDOW * RATE, 2))
    vocals[~np.isin(np.arange(len(vocals)) // RATE, sung)] *= 0.001
    again.add(vocals, rate=RATE, second=0)
    again.update(line_up((0, 0)), get_lines=lambda _track: lines)
    again._finish(lambda _track: lines)  # someone chose another song after 16 seconds
    again._worker.shutdown(wait=True)
    assert [round(start) for start in songs.get("song")["starts"]] == [2, 12, 22, 32]
    assert sorted(songs.get("song")["words"]) == [0, 1, 2, 3]


def test_words_from_another_time_are_not_heard_now(tmp_path):
    songs = SongBook(tmp_path / "songs")
    songs.update("a", lines=[{"time": 1.0, "text": "hello"}], words={0: {0: [1.0, 1.5]}})
    words = WordTimer(listen=lambda vocals: None, songs=songs)
    assert words.words("a") and not words.has_heard_words("a")
    words._live["a"] = {(0, 0): (1.0, 1.4, -0.1)}
    assert words.has_heard_words("a")
