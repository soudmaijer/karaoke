import numpy as np

from audio import Player
from duet import COMPUTER, HUMAN, line_starts, singer_at, turns
from loudness import Levels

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
    assert singer_at(50, turns(LINES, 1), [10.0, 14.0, None, None, None]) == HUMAN


def test_vocals_are_only_heard_when_the_computer_sings(tmp_path):
    player = Player(Levels(memory=tmp_path / "levels.json"))
    player.levels.set(lead=1.0, backing=0.0, duet=1)
    player.lead = 0.0
    part = np.hstack([np.zeros((100, 2)), np.full((100, 2), 0.3), np.ones((100, 1))]).astype(np.float32)
    assert np.allclose(player._mix(part), 0)
    player.computer_sings = True
    player._mix(part)
    assert np.allclose(player._mix(part), 0.3)
