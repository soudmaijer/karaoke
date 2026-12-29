import numpy as np
import pytest

from karaoke.sound.effects import DELAY, EffectPad
from karaoke.sound.separator import SAMPLE_RATE

BLOCK = 512


def tone(frequency, seconds=1.0, level=0.3):
    wave = level * np.sin(2 * np.pi * frequency * np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE)
    return np.tile(wave[:, None], (1, 2)).astype(np.float32)


def run(pad, sound):
    result = sound.copy()
    for first in range(0, len(result), BLOCK):
        pad.apply(result[first : first + BLOCK])
    return result


def loudness(sound):
    return float(np.sqrt((sound[len(sound) // 2 :] ** 2).mean()))


def pad_at(x, y):
    pad = EffectPad(clock=lambda: 0.0)
    pad.hold(x, y)
    return pad


def test_nothing_changes_without_a_touch():
    sound = tone(440)
    assert np.array_equal(run(EffectPad(), sound), sound)


def test_sideways_takes_away_high_or_low_notes():
    assert loudness(run(pad_at(-1, 0), tone(4000))) < 0.05 * loudness(tone(4000))
    assert loudness(run(pad_at(-1, 0), tone(80))) > 0.8 * loudness(tone(80))
    assert loudness(run(pad_at(1, 0), tone(80))) < 0.05 * loudness(tone(80))
    assert loudness(run(pad_at(1, 0), tone(8000))) > 0.8 * loudness(tone(8000))


def test_upwards_gives_an_echo_that_dies_out_after_release():
    pad = pad_at(0, 1)
    run(pad, tone(440, 0.5))
    pad.release()
    silence = np.zeros((SAMPLE_RATE, 2), np.float32)
    assert np.abs(run(pad, silence)).max() > 0.1
    for _second in range(10):
        run(pad, silence)
    assert np.array_equal(run(pad, tone(440)), tone(440))


def test_moving_does_not_click_and_never_gets_too_loud():
    pad = EffectPad(clock=lambda: 0.0)
    sound, parts = tone(200, 3, level=0.7), []
    for number, first in enumerate(range(0, len(sound), BLOCK)):
        if number % 40 == 0:
            pad.hold(*[(1, 0), (-1, 1), (0, 0), (0.05, 0.3)][number // 40 % 4])
        parts.append(run(pad, sound[first : first + BLOCK]))
    result = np.concatenate(parts)
    assert np.abs(result).max() <= 1
    assert np.abs(np.diff(result, axis=0)).max() < 0.15


def test_a_screen_that_disappears_does_not_leave_the_effect_on():
    now = [0.0]
    pad = EffectPad(clock=lambda: now[0])
    pad.hold(-1, 0)
    assert loudness(run(pad, tone(4000))) < 0.02
    now[0] = 2.0
    assert loudness(run(pad, tone(4000))) > 0.2


def test_blocks_larger_than_the_echo_work():
    sound = tone(440, 2)
    pad_at(0.5, 1).apply(sound)
    assert len(sound) > DELAY and np.isfinite(sound).all()


def test_an_impossible_position_is_refused():
    with pytest.raises(ValueError):
        EffectPad().hold(float("nan"), 0)
