import numpy as np

from karaoke.lyrics.clock import SongClock, find_offset
from karaoke.lyrics.matching import FRAME
from karaoke.lyrics.songbook import SongBook
from karaoke.lyrics.words import RATE, WordTimer
from karaoke.spotify.timeline import Sample, Timeline, Track

SIZE = round(RATE * FRAME)
KNOWN = np.repeat(np.random.default_rng(1).uniform(0.01, 0.3, 300), 10).astype(np.float32)  # 60 seconds of singing


def sing(begin: float, end: float, loudness=KNOWN) -> np.ndarray:
    """The vocals between two seconds of the song."""
    level = np.repeat(loudness[round(begin / FRAME) : round(end / FRAME)], SIZE)
    return (level * np.where(np.arange(len(level)) % 2, 1, -1)).astype(np.float32)


def test_the_offset_is_found_in_the_loudness_of_the_singing():
    for offset in (-0.34, 0.0, 0.16):
        assert abs(find_offset(sing(20, 30), RATE, end=30 - offset, known=KNOWN) - offset) < 0.011


def test_without_certainty_there_is_no_offset():
    assert find_offset(sing(20, 30), RATE, end=40, known=KNOWN) is None  # another part of the song
    assert find_offset(sing(20, 24), RATE, end=24, known=KNOWN) is None  # too short
    assert find_offset(sing(20, 30) * 0.01, RATE, end=30, known=KNOWN) is None  # hardly any singing
    beat = np.tile(np.repeat([0.05, 0.3], 10), 150).astype(np.float32)  # the same every 0.4 seconds
    assert find_offset(sing(20, 30, beat), RATE, end=30, known=beat) is None
    assert find_offset(sing(50, 60), RATE, end=90, known=KNOWN) is None  # past the end of what is known


def test_the_clock_remembers_the_song_that_is_still_heard():
    clock = SongClock()
    clock.start("a", KNOWN)
    clock.compare("a", sing(20, 30), RATE, end=29.8)
    clock.start("b", None)
    clock.compare("b", sing(20, 30), RATE, end=29.8)
    assert abs(clock.offset("a") - 0.2) < 0.011 and clock.offset("b") == 0
    clock.start("a", KNOWN)
    assert clock.offset("a") == 0  # a new time, with a new difference


def test_a_song_that_was_played_before_gets_the_clock_of_that_time(tmp_path):
    songs = SongBook(tmp_path / "songs")
    np.savez_compressed(songs.recording("a"), loudness=KNOWN)
    timer = WordTimer(listen=lambda vocals: None, songs=songs)
    timer.add(np.repeat(sing(20, 30)[:, None], 2, axis=1), rate=RATE, second=0)
    timeline = Timeline()
    timeline.add(Sample(second=0, position=19.7, playing=True, track=Track("a", "Song", "Artist", "Album", 60)))
    timer.update(timeline, get_lines=lambda _track: [])
    assert abs(timer.offset("a") - 0.3) < 0.011
