import re
from pathlib import Path

import numpy as np
import pytest

from karaoke.sound.effects import EFFECTS, Echo, Effects, Setting
from karaoke.sound.separator import SAMPLE_RATE

BLOCK = 512
OFF = Setting("compressor", "medium", 0.5, on=False)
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
    effects.set([Setting("filter", mode, filter, filter_on), Setting("echo", note, echo, echo_on), OFF])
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


@pytest.mark.parametrize("note", Echo.NOTES)
def test_the_echo_comes_back_after_the_chosen_note(note):
    effects = turn(Effects(), echo=1, note=note)
    effects.tempo = 90
    run(effects, SILENCE[: SAMPLE_RATE // 2])  # the knob is open now
    sound = np.zeros((7 * SAMPLE_RATE, 2), np.float32)
    sound[:20] = 0.5
    after = np.abs(run(effects, sound)[1000:, 0])
    first = 1000 + int(np.argmax(after > 0.2))
    assert first / SAMPLE_RATE == pytest.approx(Echo.NOTES[note] * 60 / 90, abs=0.002)


def test_the_echo_follows_the_tempo_of_the_next_song():
    effects = turn(Effects(), echo=1)
    effects.tempo = 90
    run(effects, tone(200))
    effects.tempo = 140
    run(effects, tone(200))
    assert effects._playing[1]._delay / SAMPLE_RATE == pytest.approx(60 / 140, abs=0.001)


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
    assert len(sound) > Echo.LINGERS and np.isfinite(sound).all()
    turn(Effects(), filter=0.5, echo=1).apply(sound[:1])


@pytest.mark.parametrize("wrong", [dict(filter=float("nan")), dict(echo=float("inf")), dict(mode="loud"), dict(note="1/3")])
def test_an_impossible_position_is_refused(wrong):
    with pytest.raises(ValueError):
        turn(Effects(), **wrong)
    with pytest.raises(ValueError):
        only("echo", "hall")
    with pytest.raises(ValueError):
        Effects().set([])


def test_a_knob_stays_where_it_is_set():
    effects = turn(Effects(), filter=1)
    for _second in range(5):
        assert loudness(run(effects, tone(4000))) < 0.02
    assert effects.settings[0].amount == 1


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
    beat = Echo.NOTES[after] * 0.5 * SAMPLE_RATE  # without a tempo it counts at 120
    assert len(echoes) or beat * 8 < settled
    assert all((place + 5) % beat < 40 for place in echoes)


@pytest.mark.parametrize("ways", [dict(echo=1, note="1/8"), dict(filter=0.3), dict(filter=0.3, mode="hi", echo=0.5)])
def test_effects_do_not_distort_loud_music(ways):
    sound = run(turn(Effects(), **ways), tone(220, 4, level=0.9))[-2 * SAMPLE_RATE :, 0]
    spectrum = np.abs(np.fft.rfft(sound * np.hanning(len(sound))))
    overtones = [spectrum[440 * number - 6 : 440 * number + 7].max() for number in range(1, 8)]
    assert np.linalg.norm(overtones[1:]) < 0.005 * overtones[0]


def only(effect, option, amount=1.0, on=True):
    effects = Effects()
    effects.set([Setting(effect, option, amount, on), Setting("echo", "1/4"), OFF])
    return effects


@pytest.mark.parametrize(("option", "seconds"), [("room", 0.7), ("hall", 2.0), ("space", 5.0)])
def test_a_larger_room_sounds_longer(option, seconds):
    effects = only("reverb", option)
    noise = np.random.default_rng(0).normal(0, 0.1, (SAMPLE_RATE, 2)).astype(np.float32)
    run(effects, noise)
    tail = np.concatenate([run(effects, SILENCE) for _ in range(3)])[:, 0]
    level = [20 * np.log10(np.sqrt((tail[int(at * SAMPLE_RATE) :][:4410] ** 2).mean())) for at in (0.05, 0.05 + seconds / 4)]
    assert 9 < level[0] - level[1] < 26  # 15 dB in a quarter of the time, sooner for high notes


def test_the_flanger_moves_on_the_beat():
    effects = only("flanger", "1/1")
    effects.tempo = 120  # so once up and down takes 2 seconds
    sound = np.random.default_rng(0).normal(0, 0.001, (5 * SAMPLE_RATE, 2)).astype(np.float32)
    ticks = [second * SAMPLE_RATE for second in (1, 2, 3, 4)]
    sound[ticks] = 0.8
    result = np.abs(run(effects, sound)[:, 0])
    delays = [5 + int(np.argmax(result[tick + 5 : tick + 1000])) for tick in ticks]
    assert delays == pytest.approx([309, 18, 309, 18], abs=6)


@pytest.mark.parametrize("effect", ["reverb", "flanger", "echo"])
def test_effects_keep_the_loudness(effect):
    noise = np.random.default_rng(0).normal(0, 0.1, (6 * SAMPLE_RATE, 2)).astype(np.float32)
    result = run(only(effect, EFFECTS[effect].OPTIONS[0]), noise)
    assert 0.8 < loudness(result) / loudness(noise) < 1.25


@pytest.mark.parametrize("effect", EFFECTS)
def test_every_effect_starts_and_stops_without_a_click(effect):
    option = EFFECTS[effect].OPTIONS[0]
    effects, parts = Effects(), []
    for on, amount in ((True, 1), (False, 1), (True, 1), (True, 0), (True, 0.6)):
        effects.set([Setting(effect, option, amount, on), Setting("echo", "1/4"), OFF])
        parts.append(run(effects, tone(200, 0.5)))
    assert np.abs(np.diff(np.concatenate(parts), axis=0)).max() < 0.06


def test_a_knob_can_change_its_effect_while_playing():
    effects, parts = Effects(), []
    for effect in ("reverb", "flanger", "filter", "echo", "reverb"):
        effects.set([Setting(effect, EFFECTS[effect].OPTIONS[0], 1.0), Setting("echo", "1/4"), OFF])
        parts.append(run(effects, tone(200, 0.5)))
        assert isinstance(effects._playing[0], EFFECTS[effect])
    assert np.abs(np.diff(np.concatenate(parts), axis=0)).max() < 0.06


@pytest.mark.parametrize("effect", ["reverb", "flanger"])
def test_an_effect_that_is_off_is_gone(effect):
    effects = only(effect, EFFECTS[effect].OPTIONS[0])
    run(effects, tone(440))
    effects.set([Setting(effect, EFFECTS[effect].OPTIONS[0], 1.0, on=False), Setting("echo", "1/4"), OFF])
    run(effects, tone(440))
    assert np.array_equal(run(effects, tone(440)), tone(440))


def test_the_screen_offers_the_same_choices():
    page = (Path(__file__).parents[1] / "karaoke" / "web" / "screen.html").read_text()
    for name, effect in EFFECTS.items():
        offered = re.search(rf"^  {name}: \[(.*)\],?$", page, re.MULTILINE).group(1)
        assert set(re.findall(r"'([^']+)'", offered)) == set(effect.OPTIONS)


def test_the_knobs_are_remembered(tmp_path):
    memory = tmp_path / "effects.json"
    settings = (Setting("reverb", "space", 0.4, on=True), Setting("flanger", "1/2", 0.7, on=False), Setting("deesser", "5 kHz", 0.2, on=True))
    Effects(memory).set(list(settings))
    assert Effects(memory).settings == settings


def test_the_two_knobs_of_an_earlier_version_stay_and_the_third_is_off(tmp_path):
    memory = tmp_path / "effects.json"
    memory.write_text('[{"effect": "reverb", "option": "hall", "amount": 0.4, "on": true}, {"effect": "echo", "option": "1/8", "amount": 0.7, "on": false}]')
    assert Effects(memory).settings == (Setting("reverb", "hall", 0.4), Setting("echo", "1/8", 0.7, on=False), OFF)


def test_the_third_knob_is_heard():
    effects = Effects()
    effects.set([Setting("filter", "low"), Setting("echo", "1/4"), Setting("filter", "low", 1.0)])
    assert loudness(run(effects, tone(4000))) < 0.02


@pytest.mark.parametrize("damaged", ["", "[]", '[{"effect": "laser", "option": "low"}, {"effect": "echo", "option": "1/4"}]', '[{"other": 1}, {}]'])
def test_a_damaged_memory_does_not_stop_the_app(tmp_path, damaged):
    memory = tmp_path / "effects.json"
    memory.write_text(damaged)
    assert Effects(memory).settings == Effects().settings


def level(sound: np.ndarray) -> float:
    return 20 * np.log10(loudness(sound))


@pytest.mark.parametrize(("option", "difference"), [("soft", 10), ("medium", 5), ("hard", 2)])
def test_the_compressor_brings_loud_and_soft_together(option, difference):
    loud, soft = tone(440) * 0.5 / np.abs(tone(440)).max(), tone(440) * 0.05 / np.abs(tone(440)).max()  # 20 dB apart
    effects = only("compressor", option)
    parts = [run(effects, part) for part in [loud, soft] * 4][-2:]
    ends = [level(part[len(part) // 2 :]) for part in parts]
    assert ends[0] - ends[1] == pytest.approx(difference, abs=3)


def hiss(seconds: float = 1.0) -> np.ndarray:
    from scipy.signal import butter, sosfilt

    noise = np.random.default_rng(0).normal(0, 0.1, (int(seconds * SAMPLE_RATE), 2))
    return sosfilt(butter(4, 7000, "highpass", fs=SAMPLE_RATE, output="sos"), noise, axis=0).astype(np.float32)


def test_the_de_esser_softens_only_sharp_sounds():
    effects = only("deesser", "6 kHz")
    assert level(run(effects, hiss())) < level(hiss()) - 10
    run(effects, SILENCE)
    assert level(run(effects, tone(440))) == pytest.approx(level(tone(440)), abs=0.3)
