"""Duet: the computer and the singer take turns. The computer starts."""

import threading
import time

from karaoke.lyrics.matching import SECONDS_PER_LETTER, letters

COMPUTER, HUMAN = "computer", "human"
CHECK_EVERY = 0.04  # seconds
PATIENCE = 1.5  # seconds after a line of the singer before the computer takes over, if it is unclear what comes next
FADE_AHEAD = (0.25, 0.8)  # seconds before a line of the singer that the computer fades out: at least, at most
EARLY = 0.5  # seconds before a line of the computer to hand over, because its voice comes in gradually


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


def line_starts(
    lines: list[dict], shift: float, words: dict, starts: list | None, silences: list[list[float]] = ()
) -> list[float | None]:
    """The best known start of each line: from its words, else from the lyrics. None when nothing is known yet.

    A line never starts in a silence: when its words were not heard, it waits until the voice is back. An empty line is a break, so
    that one does.
    """
    result, previous = [], 0.0
    for number, line in enumerate(lines):
        start = starts[number] if starts else line["time"] + shift
        if heard := words.get(number):
            first = min(heard)
            start = heard[first][0] - sum(len(letters(w)) for w in line["text"].split()[:first]) * SECONDS_PER_LETTER
        elif start is not None and line["text"]:
            start = next((end for begin, end in silences if begin <= start < end), start)
        if start is not None:
            start = previous = max(start, previous)
        result.append(start)
    return result


COUNTDOWN = 6.0  # seconds: three phrases of two seconds, see PEP_TIME in screen.html


def silence_before(lines: list[dict], starts: list[float | None]) -> float:
    """Seconds to hold back a song in which the singing starts too early to count down."""
    first = next((start for line, start in zip(lines, starts) if line["text"]), None)
    return 0.0 if first is None else max(0.0, COUNTDOWN - first)


def line_ends(lines: list[dict], words: dict) -> list[float | None]:
    """When each line is over, None when its words were not heard."""
    return [max(end for _start, end in words[n].values()) if words.get(n) else None for n in range(len(lines))]


def singer_at(
    position: float, who: list[str | None], starts: list[float | None], ends: list[float | None] | None = None
) -> str | None:
    """Whose turn it is. Before the first line that is the one who starts.

    When it is unclear where the next line starts the computer takes over, so the singing never just stops.
    """
    singer = next((name for name in who if name), None)
    current = None
    for number, (name, start) in enumerate(zip(who, starts)):
        if start is not None:
            early = EARLY
            if name == HUMAN and singer == COMPUTER:
                # As soon as the last word of the computer is over, so it is gone when the singer starts.
                over = ends[current] if ends and current is not None and ends[current] else start
                early = min(max(start - over, FADE_AHEAD[0]), FADE_AHEAD[1])
            if start - early > position:
                return singer
        if name and start is not None:
            singer, current = name, number
    if singer == HUMAN and any(name for name in who[current + 1 :]):
        over = ends[current] if ends and ends[current] else starts[current] + 4
        if position > over + PATIENCE:
            return COMPUTER
    return singer


class Duet:
    """Tells the player whose turn it is, following the sound that is heard."""

    def __init__(self, player, heard_song):
        """heard_song returns the arguments of singer_at, or None."""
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
