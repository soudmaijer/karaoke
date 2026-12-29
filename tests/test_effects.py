import numpy as np
import pytest

from karaoke.sound.effects import MEMORY, NOTES, Effects
from karaoke.sound.separator import SAMPLE_RATE

BLOCK = 512
SILENCE = np.zeros((SAMPLE_RATE, 2), np.float32)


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


def turn(effects, filter=0.0, echo=0.0, mode="low", note="1/4", filter_on=True, echo_on=True):
    effects.set(filter=filter, filter_mode=mode, filter_on=filter_on, echo=echo, echo_note=note, echo_on=echo_on)
    return effects


def kept(mode, frequency):
    """The part of a tone that is left with the filter fully open."""
    return loudness(run(turn(Effects(), filter=1, mode=mode), tone(frequency))) / loudness(tone(frequency))


def test_nothing_changes_with_both_knobs_off():
    assert np.array_equal(run(Effects(), tone(440)), tone(440))


def test_the_filter_keeps_the_chosen_notes():
    assert kept("low", 80) > 0.8 and kept("low", 1000) < 0.1 and kept("low", 6000) < 0.05
    assert kept("mid", 80) < 0.05 and kept("mid", 1000) > 0.7 and kept("mid", 8000) < 0.06
    assert kept("hi", 80) < 0.05 and kept("hi", 1000) < 0.15 and kept("hi", 8000) > 0.8


@pytest.mark.parametrize("note", NOTES)
def test_the_echo_comes_back_after_the_chosen_note(note):
    effects = turn(Effects(), echo=1, note=note)
    effects.tempo = 90
    run(effects, SILENCE[: SAMPLE_RATE // 2])  # the knob is open now
    sound = np.zeros((7 * SAMPLE_RATE, 2), np.float32)
    sound[:20] = 0.5
    after = np.abs(run(effects, sound)[1000:, 0])
    first = 1000 + int(np.argmax(after > 0.2))
    assert first / SAMPLE_RATE == pytest.approx(NOTES[note] * 60 / 90, abs=0.002)


def test_the_echo_follows_the_tempo_of_the_next_song():
    effects = turn(Effects(), echo=1)
    effects.tempo = 90
    run(effects, tone(200))
    effects.tempo = 140
    run(effects, tone(200))
    assert effects._delay / SAMPLE_RATE == pytest.approx(60 / 140, abs=0.001)


def test_the_echo_dies_out_after_it_is_turned_off():
    effects = turn(Effects(), echo=1, note="1/8")
    run(effects, tone(440, 0.5))
    turn(effects, note="1/8")
    assert np.abs(run(effects, SILENCE)).max() > 0.1
    for _second in range(26):
        run(effects, SILENCE)
    assert np.array_equal(run(effects, tone(440)), tone(440))


def test_moving_does_not_click_and_never_gets_too_loud():
    effects, sound, parts = Effects(), tone(200, 6, level=0.7), []
    ways = [dict(filter=1, mode="hi"), dict(filter=1, echo=1, mode="low", note="1/16"), dict(), dict(filter=0.5, echo=0.8, mode="mid", note="1/8")]
    for number, first in enumerate(range(0, len(sound), BLOCK)):
        if number % 40 == 0:
            turn(effects, **ways[number // 40 % 4])
        parts.append(run(effects, sound[first : first + BLOCK]))
    result = np.concatenate(parts)
    assert np.abs(result).max() <= 1
    assert np.abs(np.diff(result, axis=0)).max() < 0.15


def test_blocks_of_any_length_work():
    sound = tone(440, 26)
    turn(Effects(), filter=0.5, echo=1).apply(sound)
    assert len(sound) > MEMORY and np.isfinite(sound).all()
    turn(Effects(), filter=0.5, echo=1).apply(sound[:1])


@pytest.mark.parametrize("wrong", [dict(filter=float("nan")), dict(echo=float("inf")), dict(mode="loud"), dict(note="1/3")])
def test_an_impossible_position_is_refused(wrong):
    with pytest.raises(ValueError):
        turn(Effects(), **wrong)


def test_a_knob_stays_where_it_is_set():
    effects = turn(Effects(), filter=1)
    for _second in range(5):
        assert loudness(run(effects, tone(4000))) < 0.02
    assert effects.as_dict()["filter"] == 1


def test_switching_the_echo_off_ends_the_last_echoes_at_once_without_a_click():
    effects = turn(Effects(), echo=1)
    sound = tone(200, 2)
    before = run(effects, sound[:SAMPLE_RATE])
    turn(effects, echo=1, echo_on=False)
    after = run(effects, sound[SAMPLE_RATE:])
    gone = int(0.1 * SAMPLE_RATE)
    assert np.array_equal(after[gone:], sound[SAMPLE_RATE + gone :])
    assert np.abs(np.diff(np.concatenate([before, after]), axis=0)).max() < 0.05
    turn(effects, echo=1)
    run(effects, tone(200))
    assert np.abs(run(effects, SILENCE)).max() > 0.1


def test_each_effect_is_switched_off_by_itself_and_comes_back():
    effects = turn(Effects(), filter=1, echo=1)
    run(effects, tone(4000))
    turn(effects, filter=1, echo=1, filter_on=False)
    run(effects, tone(4000))
    assert loudness(run(effects, tone(4000))) > 0.1  # the high notes are back
    assert np.abs(run(effects, SILENCE)).max() > 0.1  # and the echo stayed
    turn(effects, filter=1, echo=1, echo_on=False)
    run(effects, tone(4000))
    assert loudness(run(effects, tone(4000))) < 0.02


@pytest.mark.parametrize(("before", "after"), [("1/4", "1/16"), ("1/16", "1/4"), ("1/8", "1/64"), ("1/1", "1/8"), ("1/32", "1/2")])
def test_another_note_leaves_nothing_of_the_old_rhythm(before, after):
    effects = turn(Effects(), echo=1, note=before)
    run(effects, SILENCE)
    sound = np.zeros((5 * SAMPLE_RATE, 2), np.float32)
    sound[:20] = 0.5
    changed = 40 * BLOCK
    first = run(effects, sound[:changed])
    turn(effects, echo=1, note=after)
    heard = np.abs(np.concatenate([first, run(effects, sound[changed:])])[:, 0])
    settled = changed + int(0.07 * SAMPLE_RATE)  # after the short crossfade
    echoes = settled + np.flatnonzero(heard[settled:] > 0.01)
    beat = NOTES[after] * 0.5 * SAMPLE_RATE  # without a tempo it counts at 120
    assert len(echoes) or beat * 8 < settled
    assert all((place + 5) % beat < 40 for place in echoes)


@pytest.mark.parametrize("ways", [dict(echo=1, note="1/8"), dict(filter=0.3), dict(filter=0.3, mode="hi", echo=0.5)])
def test_effects_do_not_distort_loud_music(ways):
    sound = run(turn(Effects(), **ways), tone(220, 4, level=0.9))[-2 * SAMPLE_RATE :, 0]
    spectrum = np.abs(np.fft.rfft(sound * np.hanning(len(sound))))
    overtones = [spectrum[440 * number - 6 : 440 * number + 7].max() for number in range(1, 8)]
    assert np.linalg.norm(overtones[1:]) < 0.005 * overtones[0]
