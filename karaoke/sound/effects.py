"""A pad with effects, like the one of a DJ: sideways a filter, upwards an echo. Only works while it is held."""

import math
import time

import numpy as np
from scipy.signal import sosfilt

from karaoke.sound.loudness import soften
from karaoke.sound.separator import SAMPLE_RATE

DARK, BRIGHT = (18000, 250), (25, 3500)  # Hz: where the low and the high filter begin and end
RESONANCE = 1.1
DELAY = int(0.32 * SAMPLE_RATE)  # frames between two echoes
FEEDBACK = 0.55  # how much of an echo is heard again in the next
GLIDE = 0.05  # seconds, so moving the pad does not click
FORGOTTEN = 1.0  # seconds without news from the screen after which the pad counts as released
NOTHING = 1e-4
BLOCK = 128  # frames: the filter moves in steps this small


def filter_for(x: float) -> np.ndarray:
    """x below 0 takes away the high notes, above 0 the low ones. The formulas are those of the Audio EQ Cookbook."""
    begin, end = DARK if x < 0 else BRIGHT
    angle = 2 * math.pi * begin * (end / begin) ** abs(x) / SAMPLE_RATE
    cosine, alpha = math.cos(angle), math.sin(angle) / (2 * RESONANCE)
    b = [(1 - cosine) / 2, 1 - cosine, (1 - cosine) / 2] if x < 0 else [(1 + cosine) / 2, -1 - cosine, (1 + cosine) / 2]
    return np.array([[*b, 1 + alpha, -2 * cosine, 1 - alpha]]) / (1 + alpha)


class EffectPad:
    def __init__(self, clock=time.time):
        self._clock = clock
        self._wanted = (0.0, 0.0)
        self._held_at = 0.0
        self._x = self._y = 0.0  # where the sound is now, on its way to what is wanted
        self._heard = np.zeros((2, 2, 2))  # the last two frames, newest first, that went into and came out of the filter
        self._echo = np.zeros((DELAY, 2), np.float32)
        self._at = 0
        self._ringing = False

    def hold(self, x: float, y: float):
        """x: -1 to 1, y: 0 to 1."""
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError("not a position")
        self._wanted, self._held_at = (min(1.0, max(-1.0, x)), min(1.0, max(0.0, y))), self._clock()

    def release(self):
        self._wanted = (0.0, 0.0)

    def apply(self, sound: np.ndarray):
        """Changes this block of sound in place."""
        if self._clock() - self._held_at > FORGOTTEN:
            self.release()
        x, y = self._wanted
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
            self._echo[places] = sound * (before_y + (self._y - before_y) * ramp) + echo * FEEDBACK
            self._at = (self._at + len(sound)) % DELAY
            sound += echo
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
