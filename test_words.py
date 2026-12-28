import numpy as np

from loudness import MAX_GAIN, Levels, Loudness, mix
from spotify import Sample, Timeline, Track
from words import FRAME, RATE, WINDOW, WordTimer, letters, match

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
    found = match(spoken(200, [("mijn", 20), ("woonboot", 90)]), [letters("mijn"), letters("woonboot")], [30, 80], slack=100)
    assert [f[0] for f in found] == [20, 90]


def test_repeated_line_uses_the_occurrence_near_its_expected_time():
    scores = spoken(400, [("ideaal", 40), ("ideaal", 300)])
    assert match(scores, [letters("ideaal")], [250], slack=250)[0][0] == 300


def test_a_word_that_is_not_heard_is_skipped():
    words = [letters(word) for word in ("mijn", "onverstaanbaar", "woonboot")]
    found = match(spoken(200, [("mijn", 20), ("woonboot", 90)]), words, [20, 50, 90], slack=100)
    assert found[0][0] == 20 and found[1] is None and found[2][0] == 90


def timer(tmp_path, scores):
    result = WordTimer(listen=lambda vocals: scores, memory=tmp_path / "shifts.json")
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
    Levels(memory=tmp_path / "levels.json").set(lead=0.2, backing=7)
    assert Levels(memory=tmp_path / "levels.json").as_dict() == {"lead": 0.2, "backing": 1.0}
