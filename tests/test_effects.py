import numpy as np
import pytest

from karaoke.sound.effects import DELAY, Effects
from karaoke.sound.separator import SAMPLE_RATE

BLOCK = 512


def tone(frequency, seconds=1.0, level=0.3):
    wave = level * np.sin(2 * np.pi * frequency * np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE)
    return np.tile(wave[:, None], (1, 2)).astype(np.float32)


def run(effects, sound):
    result = sound.copy()
    for first in range(0, len(result), BLOCK):
        effects.apply(result[first : first + BLOCK])
    return result


def loudness(sound):
    return float(np.sqrt((sound[len(sound) // 2 :] ** 2).mean()))


def effects_at(x, y):
    effects = Effects()
    effects.set(x, y)
    return effects


def test_nothing_changes_with_both_knobs_off():
    sound = tone(440)
    assert np.array_equal(run(Effects(), sound), sound)


def test_the_filter_takes_away_high_or_low_notes():
    assert loudness(run(effects_at(-1, 0), tone(4000))) < 0.05 * loudness(tone(4000))
    assert loudness(run(effects_at(-1, 0), tone(80))) > 0.8 * loudness(tone(80))
    assert loudness(run(effects_at(1, 0), tone(80))) < 0.05 * loudness(tone(80))
    assert loudness(run(effects_at(1, 0), tone(8000))) > 0.8 * loudness(tone(8000))


def test_the_echo_dies_out_after_it_is_turned_off():
    effects = effects_at(0, 1)
    run(effects, tone(440, 0.5))
    effects.set(0, 0)
    silence = np.zeros((SAMPLE_RATE, 2), np.float32)
    assert np.abs(run(effects, silence)).max() > 0.1
    for _second in range(10):
        run(effects, silence)
    assert np.array_equal(run(effects, tone(440)), tone(440))


def test_moving_does_not_click_and_never_gets_too_loud():
    effects = Effects()
    sound, parts = tone(200, 3, level=0.7), []
    for number, first in enumerate(range(0, len(sound), BLOCK)):
        if number % 40 == 0:
            effects.set(*[(1, 0), (-1, 1), (0, 0), (0.05, 0.3)][number // 40 % 4])
        parts.append(run(effects, sound[first : first + BLOCK]))
    result = np.concatenate(parts)
    assert np.abs(result).max() <= 1
    assert np.abs(np.diff(result, axis=0)).max() < 0.15


def test_blocks_larger_than_the_echo_work():
    sound = tone(440, 2)
    effects_at(0.5, 1).apply(sound)
    assert len(sound) > DELAY and np.isfinite(sound).all()


def test_an_impossible_position_is_refused():
    with pytest.raises(ValueError):
        Effects().set(float("nan"), 0)


def test_a_knob_stays_where_it_is_set():
    effects = effects_at(-1, 0)
    for _second in range(5):
        assert loudness(run(effects, tone(4000))) < 0.02
    assert effects.as_dict() == {"filter": -1, "echo": 0, "filterKilled": False, "echoKilled": False}


def test_killing_the_echo_ends_the_last_echoes_at_once_without_a_click():
    effects = effects_at(0, 1)
    sound = tone(200, 2)
    before = run(effects, sound[:SAMPLE_RATE])
    effects.set(0, 1, echo_killed=True)
    after = run(effects, sound[SAMPLE_RATE:])
    gone = int(0.1 * SAMPLE_RATE)
    assert np.array_equal(after[gone:], sound[SAMPLE_RATE + gone :])
    assert np.abs(np.diff(np.concatenate([before, after]), axis=0)).max() < 0.05
    effects.set(0, 1)
    run(effects, tone(200))
    assert np.abs(run(effects, np.zeros((SAMPLE_RATE, 2), np.float32))).max() > 0.1


def test_each_effect_is_killed_by_itself_and_comes_back():
    effects = effects_at(-1, 1)
    run(effects, tone(4000))
    effects.set(-1, 1, filter_killed=True)
    run(effects, tone(4000))
    assert loudness(run(effects, tone(4000))) > 0.1  # the high notes are back
    assert np.abs(run(effects, np.zeros((SAMPLE_RATE, 2), np.float32))).max() > 0.1  # and the echo stayed
    effects.set(-1, 1, echo_killed=True)
    run(effects, tone(4000))
    assert loudness(run(effects, tone(4000))) < 0.02
