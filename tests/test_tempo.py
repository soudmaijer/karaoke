import numpy as np
import pytest

from karaoke.sound.separator import SAMPLE_RATE
from karaoke.sound.tempo import Tempo


def drums(beats_per_minute, seconds=16, noise=0.01):
    """A kick on every beat, a softer hi-hat in between, and a held chord."""
    random = np.random.default_rng(0)
    times = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    sound = noise * random.normal(size=len(times)) + 0.05 * np.sin(2 * np.pi * 220 * times)
    beat = 60 / beats_per_minute
    for number, at in enumerate(np.arange(0.1, seconds - 0.2, beat / 2)):
        first, length = int(at * SAMPLE_RATE), int(0.08 * SAMPLE_RATE)
        fading = np.exp(-np.arange(length) / (0.02 * SAMPLE_RATE))
        hit = np.sin(2 * np.pi * 70 * np.arange(length) / SAMPLE_RATE) if number % 2 == 0 else 0.2 * random.normal(size=length)
        sound[first : first + length] += 0.6 * hit * fading
    return np.tile(sound[:, None], (1, 2)).astype(np.float32)


def follow(tempo, sound):
    for first in range(0, len(sound), SAMPLE_RATE):
        found = tempo.follow(sound[first : first + SAMPLE_RATE])
    return found


@pytest.mark.parametrize("wanted", [84, 100, 117.5, 128, 150])
def test_finds_the_tempo_of_drums(wanted):
    assert follow(Tempo(), drums(wanted)) == pytest.approx(wanted, rel=0.01)


def test_says_nothing_about_silence_or_noise():
    assert follow(Tempo(), np.zeros((16 * SAMPLE_RATE, 2), np.float32)) is None
    noise = np.random.default_rng(1).normal(0, 0.1, (16 * SAMPLE_RATE, 2)).astype(np.float32)
    assert follow(Tempo(), noise) is None


def test_a_new_song_starts_from_nothing():
    tempo = Tempo()
    follow(tempo, drums(100))
    tempo.reset()
    assert tempo.follow(drums(150)[:SAMPLE_RATE]) is None
    assert follow(tempo, drums(150)) == pytest.approx(150, rel=0.02)
