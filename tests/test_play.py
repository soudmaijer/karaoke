import numpy as np

from karaoke.app import hops_of
from karaoke.sound.separator import SAMPLE_RATE
from karaoke.spotify.transitions import Part


def test_the_start_of_a_chosen_song_is_never_taken_for_the_song_before_it(tmp_path):
    for begin in np.random.default_rng(0).uniform(0, 1000, 200):  # rounding went wrong for about half of them
        part = Part(begin, begin + 0.3, starts="a", chosen=True, opening=begin)
        (hop,) = hops_of(part, np.ones((13230, 5), np.float32), wait_for=7, tempo=None)
        assert hop.second >= part.begin and hop.opens == "a" and hop.wait_for == 7


def test_the_end_of_the_song_before_it_is_apart():
    frames = np.arange(5 * SAMPLE_RATE, dtype=np.float32).reshape(-1, 5)
    end, song = hops_of(Part(10.0, 11.0, starts="b", opening=10.25), frames, wait_for=7, tempo=120.0)
    assert (end.second, end.opens, end.wait_for, len(end.frames)) == (10.0, None, 0, SAMPLE_RATE // 4)
    assert (song.second, song.opens, song.wait_for) == (10.25, "b", 7) and len(end.frames) + len(song.frames) == len(frames)
    (halfway,) = hops_of(Part(10.0, 11.0, starts="b"), frames, wait_for=7, tempo=None)
    assert halfway.opens is None and halfway.wait_for == 7
