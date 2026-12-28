"""Duet: the computer and the singer take turns. The computer starts."""

import threading
import time

from matching import SECONDS_PER_LETTER, letters

COMPUTER, HUMAN = "computer", "human"
CHECK_EVERY = 0.04  # seconds
EARLY = 0.15  # seconds before a line to hand over, so its first letter is not cut off


def turns(lines: list[dict], size: int) -> list[str | None]:
    """Who sings each line, when the turn changes every size lines. None for a line without words, or without duet."""
    result, sung = [], 0
    for line in lines:
        if not size or not line["text"]:
            result.append(None)
            continue
        result.append(HUMAN if sung // size % 2 else COMPUTER)
        sung += 1
    return result


def line_starts(lines: list[dict], shift: float, words: dict, starts: list | None) -> list[float | None]:
    """The best known start of each line: from its words, else from the lyrics. None when nothing is known yet."""
    result, previous = [], 0.0
    for number, line in enumerate(lines):
        start = starts[number] if starts else line["time"] + shift
        if heard := words.get(number):
            first = min(heard)
            start = heard[first][0] - sum(len(letters(w)) for w in line["text"].split()[:first]) * SECONDS_PER_LETTER
        if start is not None:
            start = previous = max(start, previous)
        result.append(start)
    return result


def singer_at(position: float, who: list[str | None], starts: list[float | None]) -> str | None:
    """Whose turn it is. Before the first line that is the one who starts."""
    singer = next((name for name in who if name), None)
    for name, start in zip(who, starts):
        if start is not None and start - EARLY > position:
            break
        if name and start is not None:
            singer = name
    return singer


class Duet:
    """Tells the player whose turn it is, following the sound that is heard."""

    def __init__(self, player, heard_song):
        """heard_song returns the position, who sings each line and the line starts, or None."""
        self._player = player
        self._heard_song = heard_song
        self._closed = False
        threading.Thread(target=self._follow, daemon=True).start()

    def close(self):
        self._closed = True

    def _follow(self):
        while not self._closed:
            song = self._heard_song()
            self._player.computer_sings = song is not None and singer_at(*song) == COMPUTER
            time.sleep(CHECK_EVERY)
