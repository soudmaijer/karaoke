"""The filter and the echo of the mixer. Both stay as they are set, until the app stops."""

import math

import numpy as np
from scipy.signal import sosfilt

from karaoke.sound.loudness import soften
from karaoke.sound.separator import SAMPLE_RATE

DARK, BRIGHT = (18000, 250), (25, 3500)  # Hz: where the low and the high filter begin and end
RESONANCE = 1.1
DELAY = int(0.32 * SAMPLE_RATE)  # frames between two echoes
ECHO = 0.6  # how loud the first echo is with the knob fully open
FEEDBACK = 0.55  # how much of an echo is heard again in the next
GLIDE = 0.05  # seconds, so turning a knob does not click
NOTHING = 1e-4
BLOCK = 128  # frames: the filter moves in steps this small


def filter_for(x: float) -> np.ndarray:
    """x below 0 takes away the high notes, above 0 the low ones. The formulas are those of the Audio EQ Cookbook."""
    begin, end = DARK if x < 0 else BRIGHT
    angle = 2 * math.pi * begin * (end / begin) ** abs(x) / SAMPLE_RATE
    cosine, alpha = math.cos(angle), math.sin(angle) / (2 * RESONANCE)
    b = [(1 - cosine) / 2, 1 - cosine, (1 - cosine) / 2] if x < 0 else [(1 + cosine) / 2, -1 - cosine, (1 + cosine) / 2]
    return np.array([[*b, 1 + alpha, -2 * cosine, 1 - alpha]]) / (1 + alpha)


class Effects:
    def __init__(self):
        self.filter = self.echo = 0.0
        self.filter_killed = self.echo_killed = False
        self._x = self._y = 0.0  # where the sound is now, on its way to the filter and the echo that are wanted
        self._heard = np.zeros((2, 2, 2))  # the last two frames, newest first, that went into and came out of the filter
        self._echo = np.zeros((DELAY, 2), np.float32)
        self._at = 0
        self._ringing = False
        self._heard_echo = 1.0  # goes to 0 when the echo is killed, so the last echoes are gone at once

    def set(self, filter: float, echo: float, filter_killed: bool = False, echo_killed: bool = False):
        """filter: -1 (only low notes) to 1 (only high notes), echo: 0 to 1. A killed effect keeps its position but is not heard."""
        if not (math.isfinite(filter) and math.isfinite(echo)):
            raise ValueError("not a position")
        self.filter, self.echo = min(1.0, max(-1.0, filter)), min(1.0, max(0.0, echo))
        self.filter_killed, self.echo_killed = filter_killed, echo_killed

    def as_dict(self) -> dict:
        return {"filter": self.filter, "echo": self.echo, "filterKilled": self.filter_killed, "echoKilled": self.echo_killed}

    def apply(self, sound: np.ndarray):
        """Changes this block of sound in place."""
        x, y = 0.0 if self.filter_killed else self.filter, 0.0 if self.echo_killed else self.echo
        if not (x or y or self._x or self._y or self._ringing):
            return
        for first in range(0, len(sound), BLOCK):
            self._block(sound[first : first + BLOCK], x, y)

    def _block(self, sound: np.ndarray, x: float, y: float):
        step = 1 - math.exp(-len(sound) / (GLIDE * SAMPLE_RATE))
        before_x, before_y = self._x, self._y
        self._x, self._y = (now + step * (to - now) if abs(to - now) > 0.002 else to for now, to in ((before_x, x), (before_y, y)))
        if before_x * self._x < 0:
            self._x = 0.0  # from one filter to the other goes through the normal sound
        ramp = np.linspace(0, 1, len(sound), dtype=np.float32)[:, None]

        if self._x or before_x:
            filtered = self._filter(filter_for(self._x or before_x), sound)
            wet = [min(1.0, abs(value) / 0.1) for value in (before_x, self._x)]
            amount = wet[0] + (wet[1] - wet[0]) * ramp
            sound[:] = sound * (1 - amount) + filtered * amount
        else:
            self._heard[:] = 0

        if self._y or before_y or self._ringing:
            places = (self._at + np.arange(len(sound))) % DELAY
            echo = self._echo[places]
            self._echo[places] = sound * ECHO * (before_y + (self._y - before_y) * ramp) + echo * FEEDBACK
            self._at = (self._at + len(sound)) % DELAY
            loud_before = self._heard_echo
            self._heard_echo = max(0.0, loud_before - len(sound) / (GLIDE * SAMPLE_RATE)) if self.echo_killed else 1.0
            sound += echo * (loud_before + (self._heard_echo - loud_before) * ramp)
            if not self._heard_echo:
                self._echo[:] = 0
                self._y = 0.0
            self._ringing = bool(np.abs(self._echo).max() > NOTHING)
        soften(sound)

    def _filter(self, sos: np.ndarray, sound: np.ndarray) -> np.ndarray:
        """Starts from the sound itself and not from the state of the previous filter, which would click."""
        _b0, b1, b2, _a0, a1, a2 = sos[0]
        (in1, in2), (out1, out2) = self._heard
        state = np.array([[b1 * in1 + b2 * in2 - a1 * out1 - a2 * out2, b2 * in1 - a2 * out1]])
        filtered, _state = sosfilt(sos, sound, axis=0, zi=state)
        if len(sound) > 1:
            self._heard = np.array([sound[:-3:-1], filtered[:-3:-1]])
        return filtered
