"""The three effect knobs of the mixer."""

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import numpy as np
from scipy.linalg import hadamard
from scipy.signal import butter, lfilter, sosfilt

from karaoke.sound.separator import SAMPLE_RATE

LOW_PASS, HIGH_PASS = {"low": (18000, 250), "mid": (18000, 1500)}, {"hi": (25, 3500), "mid": (25, 700)}  # Hz: from closed knob to open
RESONANCE = 0.707  # no peak at the edge, which would make some notes louder
USUAL_TEMPO = 120  # beats per minute, until the music tells
GLIDE = 0.05  # seconds, so turning a knob does not click
LOUDEST = 0.98
RECOVERY = 0.4  # seconds in which the volume comes back after a peak
NOTHING = 1e-4
BLOCK = 128  # frames: the effects move in steps this small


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


@lru_cache
def ramp(frames: int) -> np.ndarray:
    return np.linspace(0, 1, frames, dtype=np.float32)[:, None]


def run_filters(rows: np.ndarray, before: np.ndarray, sound: np.ndarray) -> np.ndarray:
    """Starts from the sound itself and not from the state of the previous filter, which would click. Updates what was before."""
    for row, heard in zip(rows, before):
        _b0, b1, b2, _a0, a1, a2 = row
        (in1, in2), (out1, out2) = heard
        state = np.array([[b1 * in1 + b2 * in2 - a1 * out1 - a2 * out2, b2 * in1 - a2 * out1]])
        filtered, _state = sosfilt(row[None], sound, axis=0, zi=state)
        if len(sound) > 1:
            heard[:] = sound[:-3:-1], filtered[:-3:-1]
        sound = filtered
    return sound


def softer_above(frequency: float, less: float) -> np.ndarray:
    """A filter that turns down the notes above a frequency by this many dB (a "high shelf")."""
    a = 10 ** (-less / 40)
    turn = 2 * math.pi * frequency / SAMPLE_RATE
    cos, slope = math.cos(turn), math.sqrt(2 * a) * math.sin(turn)
    b = [a * ((a + 1) + (a - 1) * cos + slope), -2 * a * ((a - 1) + (a + 1) * cos), a * ((a + 1) + (a - 1) * cos - slope)]
    a = [(a + 1) - (a - 1) * cos + slope, 2 * ((a - 1) - (a + 1) * cos), (a + 1) - (a - 1) * cos - slope]
    return np.array([[*b, *a]]) / a[0]


class Effect:
    OPTIONS: tuple[str, ...]  # the first one is the usual one

    def __init__(self):
        self.option = self.OPTIONS[0]
        self.level = 0.0  # where the sound is now, on its way to the amount that is wanted

    @property
    def is_heard(self) -> bool:
        return self.level > 0

    def _glide(self, wanted: float, frames: int) -> np.ndarray:
        """The level per frame."""
        before, step = self.level, 1 - math.exp(-frames / (GLIDE * SAMPLE_RATE))
        self.level = before + step * (wanted - before) if abs(wanted - before) > 0.002 else wanted
        return before + (self.level - before) * ramp(frames)

    def apply(self, sound: np.ndarray, amount: float, option: str, on: bool, tempo: float):
        """Changes a block of sound in place. An effect that is off must be gone at once."""
        raise NotImplementedError


class Filter(Effect):
    """Keeps only some of the notes."""

    OPTIONS = ("low", "mid", "hi")

    def __init__(self):
        super().__init__()
        self._heard = np.zeros((2, 2, 2, 2))  # per filter the last two frames, newest first, that went in and came out

    def apply(self, sound, amount, option, on, tempo):
        wanted = amount if on else 0.0
        if option != self.option:  # goes through the normal sound
            if self.level:
                wanted = 0.0
            else:
                self.option = option
        if not (wanted or self.level):
            self._heard[:] = 0
            return
        level = self._glide(wanted, len(sound))
        filtered = run_filters(filters_for(self.option, float(level.max())), self._heard, sound)
        wet = np.minimum(1, level / 0.1)
        sound[:] = sound * (1 - wet) + filtered * wet


class Lingering(Effect):
    """Adds something to the sound that goes on for a while after the knob is closed."""

    LINGERS: int  # frames
    ADDED = 0.5  # how much power it adds with the knob fully open: the whole becomes softer to make up for it

    def __init__(self):
        super().__init__()
        self._quiet = self.LINGERS  # frames since something went in
        self._volume = 1.0  # goes to 0 when it is switched off
        self._forget()

    @property
    def is_heard(self):
        return self.level > 0 or self._quiet < self.LINGERS

    def apply(self, sound, amount, option, on, tempo):
        self.option = option
        wanted = amount if on else 0.0
        if not (wanted or self.is_heard):
            return
        level = self._glide(wanted, len(sound))
        sent = sound * level
        self._quiet = 0 if np.abs(sent).max() > NOTHING else self._quiet + len(sound)
        added = self._added(sent, tempo)
        before = self._volume
        self._volume = 1.0 if on else max(0.0, before - len(sound) / (GLIDE * SAMPLE_RATE))
        sound += added * (before + (self._volume - before) * ramp(len(sound)))
        sound /= np.sqrt(1 + self.ADDED * level**2)
        if not self._volume:
            self.level, self._quiet = 0.0, self.LINGERS
        if not self.is_heard:
            self._forget()

    def _added(self, sent: np.ndarray, tempo: float) -> np.ndarray:
        raise NotImplementedError

    def _forget(self):
        raise NotImplementedError


class Echo(Lingering):
    """Repeats the sound on the beat."""

    NOTES = {"1/4": 1, "2/1": 8, "1/1": 4, "1/2": 2, "1/8": 1 / 2, "1/16": 1 / 4, "1/32": 1 / 8, "1/64": 1 / 16}  # beats between two echoes
    OPTIONS = tuple(NOTES)
    LINGERS = 25 * SAMPLE_RATE  # four repeats of the longest note in the slowest tempo
    REPEATS = 8  # after which an echo is too soft to hear
    FIRST, NEXT = 0.6, 0.55  # how loud the first echo is, and each one compared with the one before

    def __init__(self):
        super().__init__()
        self._delay = self._next_delay = None
        self._moved = 1.0  # from the one delay to the next

    def _forget(self):
        self._sent = np.zeros((self.LINGERS, 2), np.float32)
        self._at = 0

    def _added(self, sent, tempo):
        frames, wanted = len(sent), round(self.NOTES[self.option] * 60 / tempo * SAMPLE_RATE)
        self._delay = self._delay or wanted
        echo = self._repeats(self._delay, frames)
        if self._moved >= 1 and abs(wanted - self._delay) > 0.01 * self._delay:
            self._next_delay, self._moved = wanted, 0.0
        if self._moved < 1:
            before, self._moved = self._moved, min(1.0, self._moved + frames / (GLIDE * SAMPLE_RATE))
            part = before + (self._moved - before) * ramp(frames)
            echo = echo * (1 - part) + self._repeats(self._next_delay, frames) * part
            if self._moved >= 1:
                self._delay = self._next_delay
        self._sent[(self._at + np.arange(frames)) % self.LINGERS] = sent * self.FIRST
        self._at = (self._at + frames) % self.LINGERS
        return echo

    def _repeats(self, delay: int, frames: int) -> np.ndarray:
        """Taken from the sound itself and not from earlier echoes, so after another choice nothing of the old rhythm is left."""
        places = self._at + np.arange(frames)
        count = min(self.REPEATS, self.LINGERS // delay)
        return sum(self._sent[(places - number * delay) % self.LINGERS] * self.NEXT ** (number - 1) for number in range(1, count + 1))


class Reverb(Lingering):
    """The sound of a room: sixteen delays that keep feeding each other, softer every time."""

    SECONDS = {"hall": 2.0, "room": 0.7, "space": 5.0}  # until it is a thousand times softer
    OPTIONS = tuple(SECONDS)
    LINGERS = 8 * SAMPLE_RATE
    DELAYS = np.array([743, 829, 953, 1069, 1187, 1301, 1433, 1559, 1693, 1823, 1951, 2089, 2239, 2389, 2543, 2711])  # frames, primes: no ringing
    MEMORY = 4096  # frames, more than the longest delay and a block
    MIXING = (hadamard(16) / 4).astype(np.float32)
    DULL = 0.35  # high notes die out sooner, as in a real room
    WET = 0.75

    def _forget(self):
        self._lines = np.zeros((self.MEMORY, 16), np.float32)
        self._soft = np.zeros((1, 16))
        self._at = 0

    def _added(self, sent, tempo):
        places = self._at + np.arange(len(sent))
        heard = self._lines[(places[:, None] - self.DELAYS) % self.MEMORY, np.arange(16)]
        heard, self._soft = lfilter([1 - self.DULL], [1, -self.DULL], heard, axis=0, zi=self._soft)
        remains = 10 ** (-3 * self.DELAYS / (self.SECONDS[self.option] * SAMPLE_RATE))
        entering = np.tile(sent, 8) * np.sqrt(1 - remains**2)  # as loud in a large room as in a small one
        self._lines[places % self.MEMORY] = (heard @ self.MIXING) * remains + entering
        self._at = (self._at + len(sent)) % self.MEMORY
        return self.WET * np.stack([heard[:, 0::2].sum(axis=1), heard[:, 1::2].sum(axis=1)], axis=1) / math.sqrt(8) * 2


class Flanger(Lingering):
    """Mixes the sound with itself, a few thousandths of a second later, and moves that time up and down on the beat."""

    NOTES = {"2/1": 8, "4/1": 16, "1/1": 4, "1/2": 2, "1/4": 1}  # beats for once up and down
    OPTIONS = tuple(NOTES)
    SHORTEST, LONGEST = 0.0004 * SAMPLE_RATE, 0.007 * SAMPLE_RATE  # frames
    REPEATS, NEXT = 4, 0.55
    LINGERS = 2048  # frames, more than the longest delay times the repeats, and a block
    DEPTH = 0.8
    ADDED = 0.9

    def _forget(self):
        self._sent = np.zeros((self.LINGERS, 2), np.float32)
        self._at = 0
        self._turn = 0.0  # 0 to 1: how far it is on its way up and down

    def _added(self, sent, tempo):
        places = self._at + np.arange(len(sent))
        self._sent[places % self.LINGERS] = sent
        turns = self._turn + np.arange(len(sent)) * tempo / 60 / self.NOTES[self.option] / SAMPLE_RATE
        self._turn = (self._turn + len(sent) * tempo / 60 / self.NOTES[self.option] / SAMPLE_RATE) % 1
        added = np.zeros_like(sent)
        for side, ahead in enumerate((0, 0.15)):  # not the same left and right, which makes it wide
            height = (1 - np.cos(2 * np.pi * (turns + ahead))) / 2
            delays = self.SHORTEST * (self.LONGEST / self.SHORTEST) ** height
            for number in range(1, self.REPEATS + 1):
                exact = places - number * delays
                whole = np.floor(exact).astype(int)
                rest = (exact - whole).astype(np.float32)
                line = self._sent[:, side]
                added[:, side] += self.NEXT ** (number - 1) * (line[whole % self.LINGERS] * (1 - rest) + line[(whole + 1) % self.LINGERS] * rest)
        self._at = (self._at + len(sent)) % self.LINGERS
        return self.DEPTH * added


def decibels(sound: np.ndarray) -> float:
    return 10 * math.log10(float((sound**2).mean()) + 1e-10)


def follow(value: float, wanted: float, frames: int, rising: float, falling: float) -> float:
    """One step on the way to a value, with the seconds it takes to get most of the way up or down."""
    return wanted + (value - wanted) * math.exp(-frames / ((rising if wanted > value else falling) * SAMPLE_RATE))


class Compressor(Effect):
    """Brings loud and soft parts closer together. The whole stays about as loud."""

    RATIOS = {"medium": 4, "soft": 2, "hard": 10}  # how many dB more go in for each dB more that comes out
    OPTIONS = tuple(RATIOS)
    HIGHEST, LOWEST = -10, -40  # dB above which it works, with the knob closed and fully open
    ATTACK, RELEASE = 0.01, 0.15  # seconds
    AVERAGE = 2.0  # seconds over which the lost volume is given back

    def __init__(self):
        super().__init__()
        self._forget()

    def _forget(self):
        self._less = self._usual = 0.0  # dB taken off now, and on average
        self._gain = 1.0

    def apply(self, sound, amount, option, on, tempo):
        self.option = option
        wanted = amount if on else 0.0
        if not (wanted or self.level):
            return
        frames, loudness = len(sound), decibels(sound)
        self._glide(wanted, frames)
        limit = self.HIGHEST + (self.LOWEST - self.HIGHEST) * self.level
        less = max(0.0, loudness - limit) * (1 - 1 / self.RATIOS[option])
        self._less = follow(self._less, less, frames, rising=self.ATTACK, falling=self.RELEASE)
        if loudness > -60:  # a silence says nothing about the music
            self._usual = follow(self._usual, self._less, frames, rising=self.AVERAGE, falling=self.AVERAGE)
        before, self._gain = self._gain, 10 ** ((self._usual - self._less) * min(1.0, self.level / 0.1) / 20)
        sound *= before + (self._gain - before) * ramp(frames)
        if not self.level:
            self._forget()


class DeEsser(Effect):
    """Softens sharp s sounds: turns down only the high notes, and only while they stand out."""

    FROM = {"6 kHz": 6000, "5 kHz": 5000, "8 kHz": 8000}  # lower for a low voice, higher for a high one
    OPTIONS = tuple(FROM)
    FILTERS = {option: butter(2, start, "highpass", fs=SAMPLE_RATE, output="sos") for option, start in FROM.items()}
    HIGHEST, LOWEST = -6, -24  # dB of the high notes compared with everything, from where it works: closed and fully open
    MOST = 20  # dB
    ATTACK, RELEASE = 0.002, 0.06  # seconds

    def __init__(self):
        super().__init__()
        self._forget()

    def _forget(self):
        self._state = np.zeros((1, 2, 2))
        self._heard = np.zeros((1, 2, 2, 2))
        self._less = 0.0  # dB

    def apply(self, sound, amount, option, on, tempo):
        self.option = option
        wanted = amount if on else 0.0
        if not (wanted or self.level):
            return
        self._glide(wanted, len(sound))
        high, self._state = sosfilt(self.FILTERS[option], sound, axis=0, zi=self._state)
        limit = self.HIGHEST + (self.LOWEST - self.HIGHEST) * self.level
        less = min(self.MOST, max(0.0, decibels(high) - decibels(sound) - limit)) if decibels(sound) > -60 else 0.0
        self._less = follow(self._less, less, len(sound), rising=self.ATTACK, falling=self.RELEASE)
        sound[:] = run_filters(softer_above(self.FROM[option], self._less * min(1.0, self.level / 0.1)), self._heard, sound)
        if not self.level:
            self._forget()


EFFECTS = {"filter": Filter, "echo": Echo, "reverb": Reverb, "flanger": Flanger, "compressor": Compressor, "deesser": DeEsser}


class Setting(NamedTuple):
    effect: str
    option: str
    amount: float = 0.0  # 0 to 1
    on: bool = True  # a knob that is off keeps its settings but is not heard


class Effects:
    """Three knobs, one after the other. Each has one effect at a time. Remembered between runs when there is a place for it."""

    def __init__(self, memory: Path | None = None):
        self._memory = memory
        self.settings = (Setting("filter", "low"), Setting("echo", "1/4"), Setting("compressor", "medium", 0.5, on=False))
        if memory and memory.exists():
            try:
                remembered = [Setting(**setting) for setting in json.loads(memory.read_text())]
                self.set([*remembered, *self.settings[len(remembered):]])  # an earlier version had two knobs
            except (ValueError, TypeError) as error:
                print(f"Effecten niet terug te zetten: {error}")
        self.tempo = None  # beats per minute of what is playing now
        self._playing = [EFFECTS[setting.effect]() for setting in self.settings]
        self._gain = 1.0

    def set(self, settings: list[Setting]):
        if len(settings) != len(self.settings):
            raise ValueError("one setting per knob")
        for setting in settings:
            if setting.effect not in EFFECTS or setting.option not in EFFECTS[setting.effect].OPTIONS or not math.isfinite(setting.amount):
                raise ValueError(f"not a setting: {setting}")
        self.settings = tuple(setting._replace(amount=min(1.0, max(0.0, setting.amount))) for setting in settings)
        if self._memory:
            self._memory.write_text(json.dumps([setting._asdict() for setting in self.settings]))

    def as_dict(self) -> dict:
        return {"effects": [setting._asdict() for setting in self.settings], "tempo": self.tempo}

    def apply(self, sound: np.ndarray):
        """Changes this sound in place."""
        settings, tempo = self.settings, self.tempo or USUAL_TEMPO
        for knob, setting in enumerate(settings):
            if not isinstance(self._playing[knob], EFFECTS[setting.effect]) and not self._playing[knob].is_heard:
                self._playing[knob] = EFFECTS[setting.effect]()
        if self._gain == 1 and not any(
            effect.is_heard or (setting.on and setting.amount) for effect, setting in zip(self._playing, settings)
        ):
            return
        for first in range(0, len(sound), BLOCK):
            block = sound[first : first + BLOCK]
            for effect, setting in zip(self._playing, settings):
                if isinstance(effect, EFFECTS[setting.effect]):
                    effect.apply(block, setting.amount, setting.option, setting.on, tempo)
                else:  # makes room for the effect that was chosen
                    effect.apply(block, 0.0, effect.option, False, tempo)
            self._limit(block)

    def _limit(self, sound: np.ndarray):
        """Turns the volume down for a moment at a peak. Rounding the peaks off would be heard as distortion."""
        before, peak = self._gain, float(np.abs(sound).max())
        back = min(1.0, before + len(sound) / (RECOVERY * SAMPLE_RATE))
        self._gain = min(back, LOUDEST / peak) if peak > LOUDEST else back
        sound *= before + (self._gain - before) * ramp(len(sound))
        np.clip(sound, -1, 1, out=sound)
