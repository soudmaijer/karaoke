"""Mixes the music with as much of the vocals as wanted, at the loudness the song originally had."""

import json
from pathlib import Path

import numpy as np

MAX_GAIN = 2.5  # about 8 dB
MEMORY = 0.9  # per second: slow, so quiet parts of a song stay quiet
SILENCE = 1e-7
KNEE = 0.8  # above this level peaks are rounded off instead of clipped


class Levels:
    """How much of the vocals to keep, 0.0 to 1.0, and after how many lines a duet changes turns. Remembered between runs."""

    def __init__(self, memory: Path):
        self._memory = memory
        self.lead = self.backing = 0.0
        self.duet = 0  # 0: no duet
        if memory.exists():
            self.set(**json.loads(memory.read_text()))

    def set(self, lead: float, backing: float, duet: int = 0):
        self.lead, self.backing = (min(1.0, max(0.0, float(level))) for level in (lead, backing))
        self.duet = min(4, max(0, int(duet)))
        self._memory.write_text(json.dumps(self.as_dict()))

    def as_dict(self) -> dict:
        return {"lead": self.lead, "backing": self.backing, "duet": self.duet}


class Loudness:
    """Follows how much louder the music must be to make up for the missing vocals."""

    def __init__(self):
        self._original = self._music = 0.0
        self.gain = 1.0

    def follow(self, music: np.ndarray, vocals: np.ndarray) -> np.ndarray:
        """Returns the gain per frame, gliding from the previous value."""
        previous = self.gain
        original = music + vocals
        if (original**2).mean() > SILENCE:
            self._original = MEMORY * self._original + (1 - MEMORY) * float((original**2).mean())
            self._music = MEMORY * self._music + (1 - MEMORY) * float((music**2).mean())
            self.gain = float(np.clip(np.sqrt(self._original / max(self._music, SILENCE)), 1, MAX_GAIN))
        return np.linspace(previous, self.gain, len(music), dtype=np.float32)[:, None]


def mix(music: np.ndarray, vocals: np.ndarray, gain: np.ndarray, lead, backing) -> np.ndarray:
    """The lead singer is usually in the middle of the stereo image, a choir often at the sides."""
    middle = vocals.mean(axis=1, keepdims=True)
    sides = vocals - middle
    result = (music + lead * middle + backing * sides) * (1 + (gain - 1) * (1 - lead))
    soften(result)
    return result


def soften(sound: np.ndarray):
    """Rounds off the peaks, in place."""
    over = np.abs(sound) > KNEE
    sound[over] = np.sign(sound[over]) * (KNEE + (1 - KNEE) * np.tanh((np.abs(sound[over]) - KNEE) / (1 - KNEE)))
