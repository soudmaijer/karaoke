"""The filter and the echo of the mixer. Both stay as they are set, until the app stops."""

import math

import numpy as np
from scipy.signal import sosfilt

from karaoke.sound.separator import SAMPLE_RATE

MODES = ("low", "mid", "hi")  # which notes the filter keeps
LOW_PASS, HIGH_PASS = {"low": (18000, 250), "mid": (18000, 1500)}, {"hi": (25, 3500), "mid": (25, 700)}  # Hz: from closed knob to open
RESONANCE = 0.707  # no peak at the edge, which would make some notes louder
NOTES = {"2/1": 8, "1/1": 4, "1/2": 2, "1/4": 1, "1/8": 1 / 2, "1/16": 1 / 4, "1/32": 1 / 8, "1/64": 1 / 16}  # beats between two echoes
USUAL_TEMPO = 120  # beats per minute, until the music tells
MEMORY = 25 * SAMPLE_RATE  # frames: four repeats of the longest note in the slowest tempo
REPEATS = 8  # after which an echo is too soft to hear
ECHO = 0.6  # how loud the first echo is with the knob fully open
FEEDBACK = 0.55  # how loud each echo is compared with the one before
GLIDE = 0.05  # seconds, so turning a knob does not click
LOUDEST = 0.98
RECOVERY = 0.4  # seconds in which the volume comes back after a peak
NOTHING = 1e-4
BLOCK = 128  # frames: the filter moves in steps this small


def filters_for(mode: str, amount: float) -> np.ndarray:
    """One row per filter. The formulas are those of the Audio EQ Cookbook."""
    rows = []
    for edges, sign in ((LOW_PASS, -1), (HIGH_PASS, 1)):
        if mode in edges:
            begin, end = edges[mode]
            angle = 2 * math.pi * begin * (end / begin) ** amount / SAMPLE_RATE
            cosine, alpha = math.cos(angle), math.sin(angle) / (2 * RESONANCE)
            side = (1 + sign * cosine) / 2
            rows.append(np.array([side, -sign * 2 * side, side, 1 + alpha, -2 * cosine, 1 - alpha]) / (1 + alpha))
    return np.array(rows)


class Effects:
    def __init__(self):
        self.filter = self.echo = 0.0  # 0 to 1
        self.filter_mode, self.echo_note = "low", "1/4"
        self.filter_on = self.echo_on = True
        self.tempo = None  # beats per minute of what is playing now
        self._mode = self.filter_mode
        self._x = self._y = 0.0  # where the sound is now, on its way to the filter and the echo that are wanted
        self._heard = np.zeros((2, 2, 2, 2))  # per filter the last two frames, newest first, that went in and came out
        self._echo = np.zeros((MEMORY, 2), np.float32)
        self._at = 0
        self._quiet = MEMORY  # frames since something went into the echo
        self._delay = self._next_delay = self._wanted_delay()
        self._moved = 1.0  # from the one delay to the next
        self._gain = 1.0
        self._heard_echo = 1.0  # goes to 0 when the echo is switched off, so the last echoes are gone at once

    def set(self, filter: float, filter_mode: str, filter_on: bool, echo: float, echo_note: str, echo_on: bool):
        """An effect that is off keeps its position but is not heard."""
        if not (math.isfinite(filter) and math.isfinite(echo) and filter_mode in MODES and echo_note in NOTES):
            raise ValueError("not a position")
        self.filter, self.echo = min(1.0, max(0.0, filter)), min(1.0, max(0.0, echo))
        self.filter_mode, self.echo_note = filter_mode, echo_note
        self.filter_on, self.echo_on = filter_on, echo_on

    def as_dict(self) -> dict:
        return {"filter": self.filter, "filterMode": self.filter_mode, "filterOn": self.filter_on,
                "echo": self.echo, "echoNote": self.echo_note, "echoOn": self.echo_on, "tempo": self.tempo}

    def _wanted_delay(self) -> int:
        return round(NOTES[self.echo_note] * 60 / (self.tempo or USUAL_TEMPO) * SAMPLE_RATE)

    def apply(self, sound: np.ndarray):
        """Changes this block of sound in place."""
        x, y = self.filter if self.filter_on else 0.0, self.echo if self.echo_on else 0.0
        if self._mode != self.filter_mode:  # goes through the normal sound
            if self._x:
                x = 0.0
            else:
                self._mode = self.filter_mode
        if not (x or y or self._x or self._y or self._quiet < MEMORY or self._gain < 1):
            return
        for first in range(0, len(sound), BLOCK):
            self._block(sound[first : first + BLOCK], x, y)

    def _block(self, sound: np.ndarray, x: float, y: float):
        step = 1 - math.exp(-len(sound) / (GLIDE * SAMPLE_RATE))
        before_x, before_y = self._x, self._y
        self._x, self._y = (now + step * (to - now) if abs(to - now) > 0.002 else to for now, to in ((before_x, x), (before_y, y)))
        ramp = np.linspace(0, 1, len(sound), dtype=np.float32)[:, None]

        if self._x or before_x:
            filtered = self._filter(filters_for(self._mode, self._x or before_x), sound)
            wet = [min(1.0, value / 0.1) for value in (before_x, self._x)]
            amount = wet[0] + (wet[1] - wet[0]) * ramp
            sound[:] = sound * (1 - amount) + filtered * amount
        else:
            self._heard[:] = 0

        if self._y or before_y or self._quiet < MEMORY:
            level = before_y + (self._y - before_y) * ramp
            self._add_echo(sound, level, ramp)
            sound /= np.sqrt(1 + 0.5 * level**2)  # as loud as without the echo
        self._limit(sound, ramp)

    def _limit(self, sound: np.ndarray, ramp: np.ndarray):
        """Turns the volume down for a moment at a peak. Rounding the peaks off would be heard as distortion."""
        before, peak = self._gain, float(np.abs(sound).max())
        back = min(1.0, before + len(sound) / (RECOVERY * SAMPLE_RATE))
        self._gain = min(back, LOUDEST / peak) if peak > LOUDEST else back
        sound *= before + (self._gain - before) * ramp
        np.clip(sound, -1, 1, out=sound)

    def _add_echo(self, sound: np.ndarray, level: np.ndarray, ramp: np.ndarray):
        fade = len(sound) / (GLIDE * SAMPLE_RATE)
        echo = self._repeats(self._delay, len(sound))
        if self._moved >= 1 and abs(self._wanted_delay() - self._delay) > 0.01 * self._delay:
            self._next_delay, self._moved = self._wanted_delay(), 0.0
        if self._moved < 1:
            before, self._moved = self._moved, min(1.0, self._moved + fade)
            part = before + (self._moved - before) * ramp
            echo = echo * (1 - part) + self._repeats(self._next_delay, len(sound)) * part
            if self._moved >= 1:
                self._delay = self._next_delay
        new = sound * ECHO * level
        self._echo[(self._at + np.arange(len(sound))) % MEMORY] = new
        self._at = (self._at + len(sound)) % MEMORY
        self._quiet = 0 if np.abs(new).max() > NOTHING else self._quiet + len(sound)

        loud_before = self._heard_echo
        self._heard_echo = 1.0 if self.echo_on else max(0.0, loud_before - fade)
        sound += echo * (loud_before + (self._heard_echo - loud_before) * ramp)
        if not self._heard_echo:
            self._echo[:] = 0
            self._quiet = MEMORY
            self._y = 0.0

    def _repeats(self, delay: int, frames: int) -> np.ndarray:
        """Taken from the sound itself and not from earlier echoes, so after another choice nothing of the old rhythm is left."""
        places = self._at + np.arange(frames)
        count = min(REPEATS, MEMORY // delay)
        return sum(self._echo[(places - number * delay) % MEMORY] * FEEDBACK ** (number - 1) for number in range(1, count + 1))

    def _filter(self, rows: np.ndarray, sound: np.ndarray) -> np.ndarray:
        """Starts from the sound itself and not from the state of the previous filter, which would click."""
        for row, heard in zip(rows, self._heard):
            _b0, b1, b2, _a0, a1, a2 = row
            (in1, in2), (out1, out2) = heard
            state = np.array([[b1 * in1 + b2 * in2 - a1 * out1 - a2 * out2, b2 * in1 - a2 * out1]])
            filtered, _state = sosfilt(row[None], sound, axis=0, zi=state)
            if len(sound) > 1:
                heard[:] = sound[:-3:-1], filtered[:-3:-1]
            sound = filtered
        return sound
