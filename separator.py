"""Removes vocals from a live stream, one short hop at a time."""

import numpy as np
import torch
from demucs_infer.pretrained import get_model

SAMPLE_RATE = 44100
HOP = SAMPLE_RATE  # new audio per step
LOOKAHEAD = SAMPLE_RATE  # audio after the hop, so the model hears what comes next
FADE = SAMPLE_RATE // 20  # crossfade between two steps
SILENCE = 1e-4


class LiveSeparator:
    """Feed HOP frames (frames, 2) at a time; get HOP frames back, HOP + LOOKAHEAD late at most."""

    def __init__(self):
        self.device = "mps" if torch.backends.mps.is_available() else "cpu"
        bag = get_model("htdemucs")
        self.model = bag.models[0].to(self.device).eval()
        # demucs-infer leaves the inverse spectrogram on the CPU when the model runs on the GPU.
        inverse_spectrogram = self.model._ispec
        self.model._ispec = lambda *args, **kwargs: inverse_spectrogram(*args, **kwargs).to(self.device)
        self.vocals = self.model.sources.index("vocals")
        self.window = np.zeros((int(self.model.segment * SAMPLE_RATE), 2), np.float32)
        self.tail = np.zeros((FADE, 2), np.float32)
        self.fade_in = np.linspace(0, 1, FADE, dtype=np.float32)[:, None]

    def reset(self):
        self.window[:] = 0
        self.tail[:] = 0

    def process(self, hop: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Returns the music and the removed vocals of one hop."""
        self.window = np.concatenate([self.window[HOP:], hop])
        vocals = self._vocals()
        music = self.window - vocals

        end = len(music) - LOOKAHEAD
        out = music[end - HOP : end].copy()
        out[:FADE] = self.tail * (1 - self.fade_in) + out[:FADE] * self.fade_in
        self.tail = music[end : end + FADE].copy()
        return out, vocals[end - HOP : end]

    def _vocals(self) -> np.ndarray:
        std = self.window.std()
        if std < SILENCE:
            return np.zeros_like(self.window)
        mean = self.window.mean()
        mix = torch.from_numpy(((self.window - mean) / std).T[None].copy()).to(self.device)
        with torch.inference_mode():
            vocals = self.model(mix)[0, self.vocals].cpu().numpy().T
        return vocals * std + mean
