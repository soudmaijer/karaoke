"""Finds the tempo of the music, so the echo falls on the beat."""

import numpy as np

from karaoke.sound.separator import SAMPLE_RATE

STEP = SAMPLE_RATE // 100  # frames between two looks at the sound
WINDOW = 1024
MEMORY = 16  # seconds
ENOUGH = 5  # seconds needed for a first answer
SLOWEST, FASTEST = 80, 160  # beats per minute: twice or half as fast feels like the same tempo
CANDIDATES = np.arange(SLOWEST, FASTEST, 0.25)
BEATS = np.arange(1, 9)  # a real tempo still fits after this many beats
CLEAR = 0.1  # how well the beats must match before it counts as a tempo


class Tempo:
    def __init__(self):
        self.reset()

    def reset(self):
        """For a new song."""
        self.beats_per_minute = None
        self._rest = np.zeros(0, np.float32)
        self._spectrum = None
        self._hits = np.zeros(0)

    def follow(self, sound: np.ndarray) -> float | None:
        """Listens to the next piece of sound. Returns the beats per minute, None while unknown."""
        samples = np.concatenate([self._rest, sound.mean(axis=1)])
        count = (len(samples) - WINDOW) // STEP + 1
        if count <= 0:
            self._rest = samples
            return self.beats_per_minute
        frames = np.lib.stride_tricks.sliding_window_view(samples, WINDOW)[::STEP][:count]
        self._rest = samples[count * STEP :]
        spectra = np.log1p(100 * np.abs(np.fft.rfft(frames * np.hanning(WINDOW), axis=1)))
        before = spectra[:1] if self._spectrum is None else self._spectrum
        self._spectrum = spectra[-1:]
        louder = np.diff(np.concatenate([before, spectra]), axis=0)
        self._hits = np.concatenate([self._hits, np.maximum(louder, 0).sum(axis=1)])[-MEMORY * 100 :]
        if len(self._hits) >= ENOUGH * 100:
            self._measure()
        return self.beats_per_minute

    def _measure(self):
        hits = self._hits - np.convolve(self._hits, np.ones(50) / 50, mode="same")  # only what stands out
        power = (hits**2).mean()
        if power < 1e-9:
            return
        longest = len(hits) // 2
        spectrum = np.fft.rfft(hits, 2 * len(hits))
        alike = np.fft.irfft(np.abs(spectrum) ** 2)[:longest] / np.arange(len(hits), len(hits) - longest, -1) / power
        lags = 100 * 60 / CANDIDATES[:, None] * BEATS
        fits = np.where(lags < longest - 1, np.interp(lags, np.arange(longest), alike), np.nan)
        scores = np.nanmean(fits, axis=1)
        if scores.max() > CLEAR:
            self.beats_per_minute = float(CANDIDATES[scores.argmax()])
