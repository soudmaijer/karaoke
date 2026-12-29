import numpy as np

from karaoke.modes.duet import COMPUTER, HUMAN, line_starts, silence_before, singer_at, turns
from karaoke.sound.audio import VOICE_OUT, Player
from karaoke.sound.loudness import Levels
from karaoke.sound.separator import SAMPLE_RATE

LINES = [{"time": time, "text": text} for time, text in ((10, "een"), (14, "twee"), (18, ""), (20, "drie"), (24, "vier"))]


def test_computer_starts_and_turns_alternate_over_sung_lines():
    assert turns(LINES, 1) == [COMPUTER, HUMAN, None, COMPUTER, HUMAN]
    assert turns(LINES, 2) == [COMPUTER, COMPUTER, None, HUMAN, HUMAN]
    assert turns(LINES, 0) == [None] * 5


def test_turn_changes_when_the_line_is_really_sung():
    starts = line_starts(LINES, shift=1.0, words={1: {0: [16.0, 16.5]}}, starts=None)
    assert starts == [11.0, 16.0, 19.0, 21.0, 25.0]
    who = turns(LINES, 1)
    assert [singer_at(p, who, starts) for p in (0, 12, 15.5, 16, 19.5, 21, 26)] == [
        COMPUTER, COMPUTER, COMPUTER, HUMAN, HUMAN, COMPUTER, HUMAN]


def test_unknown_lines_do_not_change_the_turn():
    assert singer_at(17, turns(LINES, 1), [10.0, 14.0, None, None, None]) == HUMAN


def test_computer_fades_out_while_the_singer_starts(tmp_path):
    player = Player(Levels(memory=tmp_path / "levels.json"))
    player.levels.set(lead=1.0, backing=1.0, duet=1)
    player.lead = player.backing = 0.0
    second = np.hstack([np.zeros((SAMPLE_RATE, 2)), np.tile([0.3, 0.1], (SAMPLE_RATE, 1)), np.ones((SAMPLE_RATE, 1))])
    second = second.astype(np.float32)
    assert np.allclose(player._mix(second), 0)
    player.computer_sings = True
    assert np.allclose(player._mix(second)[-1], [0.3, 0.1])
    player.computer_sings = False
    fading = np.concatenate([player._mix(second) for _ in range(3)])[:, 0]
    assert 0.1 < fading[int(VOICE_OUT * SAMPLE_RATE / 2)] < 0.2
    assert fading[-1] == 0
    assert np.abs(np.diff(fading)).max() < 2e-5  # no step that can be heard


def test_a_line_that_was_not_heard_waits_until_the_silence_is_over():
    starts = line_starts(LINES, shift=0.0, words={0: {0: [10.0, 10.5]}}, starts=None, silences=[[11.0, 17.5]])
    assert starts == [10.0, 17.5, 18, 20, 24]


def test_the_note_of_a_break_stays_in_the_silence():
    lines = [{"time": 10.0, "text": "one two"}, {"time": 14.0, "text": ""}, {"time": 30.0, "text": "three"}]
    starts = line_starts(lines, shift=0.0, words={0: {0: [10.0, 10.5]}}, starts=None, silences=[[12.0, 30.5]])
    assert starts == [10.0, 14.0, 30.5]


def test_computer_takes_over_when_the_next_line_is_unknown():
    who, starts, ends = turns(LINES, 1), [10.0, 14.0, None, None, None], [12.0, 16.0, None, None, None]
    assert singer_at(17, who, starts, ends) == HUMAN
    assert singer_at(18, who, starts, ends) == COMPUTER
    assert singer_at(18, who, [10.0, 14.0, None, 20.0, 24.0], ends) == HUMAN


def test_computer_starts_to_fade_after_its_last_word():
    who, starts = turns(LINES, 1), [10.0, 14.0, None, 20.0, 24.0]
    assert singer_at(13.1, who, starts, [13.0, 16.0, None, None, None]) == COMPUTER  # never more than 0.8 s ahead
    assert singer_at(13.5, who, starts, [13.4, 16.0, None, None, None]) == HUMAN
    assert singer_at(13.7, who, starts, [14.2, 16.0, None, None, None]) == COMPUTER  # sings on until just before
    assert singer_at(13.8, who, starts, [14.2, 16.0, None, None, None]) == HUMAN


def test_a_song_that_starts_early_is_held_back_until_the_countdown_fits():
    assert abs(silence_before([{"text": ""}, {"text": "one"}], [0.0, 4.34]) - 1.66) < 1e-6
    assert silence_before([{"text": "one"}], [6.5]) == 0
    assert silence_before([{"text": "one"}], [None]) == 0 and silence_before([], []) == 0
