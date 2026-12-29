"""Finds out how far the position that Spotify gives is off, compared to the time the words of a song were learned."""

from pathlib import Path

import numpy as np

from karaoke.lyrics.matching import FRAME

COMPARE = 6  # seconds of vocals
FURTHEST = 1.0  # seconds the position can be off
ALIKE = 0.9  # correlation of the loudness: with these two limits none of 1766 stretches of 41 songs was placed wrongly
CLEARER = 0.1  # how much more alike it must be than any other place
SINGING = 0.2  # part of the loudest singing that a stretch has to reach
STEP = 0.03  # seconds: a smaller change is not worth moving the text for


def load_loudness(recording: Path) -> np.ndarray | None:
    if not recording.exists():
        return None
    with np.load(recording) as saved:
        return saved["loudness"]


def find_offset(vocals: np.ndarray, rate: int, end: float, known: np.ndarray) -> float | None:
    """Seconds to add to the position `end` of these vocals, to get the position in the known loudness. None when unsure."""
    size, count = round(rate * FRAME), round(COMPARE / FRAME)
    if len(vocals) < size * count:
        return None
    now = np.sqrt((vocals[-size * count :].reshape(-1, size) ** 2).mean(axis=1))
    begin, reach = end - COMPARE, round(FURTHEST / FRAME)
    first = max(0, round(begin / FRAME) - reach)
    places = known[first : round(begin / FRAME) + reach + count]
    if len(places) < count or now.max() < SINGING * known.max():
        return None
    places = np.lib.stride_tricks.sliding_window_view(places, count)
    places = places - places.mean(axis=1, keepdims=True)
    now = now - now.mean()
    alike = places @ now / (np.linalg.norm(places, axis=1) * np.linalg.norm(now) + 1e-9)
    best = int(alike.argmax())
    others = alike[np.abs(np.arange(len(alike)) - best) > 0.2 / FRAME]
    if alike[best] < ALIKE or (len(others) and alike[best] - others.max() < CLEARER):
        return None
    return (first + best) * FRAME - begin


class SongClock:
    """Keeps every song on the clock of the time its words were learned: Spotify can differ 0.3 seconds from one time to the next."""

    def __init__(self):
        self._offsets: dict[str, float] = {}  # of this song and the one before, that may still be heard
        self._known: np.ndarray | None = None
        self._compared_to = 0.0

    def start(self, track_id: str, known: np.ndarray | None):
        self._offsets.pop(track_id, None)
        self._offsets = dict(list(self._offsets.items())[-1:]) | {track_id: 0.0}
        self._known, self._compared_to = known, 0.0

    def offset(self, track_id: str) -> float:
        return self._offsets.get(track_id, 0.0)

    def compare(self, track_id: str, vocals: np.ndarray, rate: int, end: float):
        """Once per second, because the position can still change at the start of a song."""
        if self._known is None or abs(end - self._compared_to) < 1:
            return
        self._compared_to = end
        found = find_offset(vocals, rate, end, self._known)
        if found is not None and abs(found - self.offset(track_id)) >= STEP:
            self._offsets[track_id] = found
            print(f"\nPlek in het nummer bijgesteld: {found:+.2f} s")
