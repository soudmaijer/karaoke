"""Gives every word of one song its time. Reads the song from stdin and writes the times to stdout. Saves no audio.

stdin: a line of JSON {"rate", "lines"}, followed by the sound as float32 stereo.
stdout: a line of JSON with, per line of lyrics, a list of [word, start, end].
"""

import json
import sys

import numpy as np
import torch
import torchaudio
from huggingface_hub import snapshot_download

import hypersync.api
from hypersync import HyperSync

MODEL = "HyperAGI/HyperSync-420M"
REVISION = "b2e501d5fd2ca4e0987a65d12f9951dfa946e3d2"
RATE = 24000  # what the model expects


def main():
    answer, sys.stdout = sys.stdout, sys.stderr  # so nothing that a library prints ends up in the answer
    song = json.loads(sys.stdin.buffer.readline())
    sound = np.frombuffer(sys.stdin.buffer.read(), np.float32).reshape(-1, 2).T.copy()
    wave = torchaudio.functional.resample(torch.from_numpy(sound), song["rate"], RATE)

    aligner = HyperSync.from_pretrained(snapshot_download(MODEL, revision=REVISION), device="cpu", dtype=torch.float32)
    if torch.backends.mps.is_available():
        aligner.model.to("mps")
        aligner.device = torch.device("mps")
    hypersync.api.load_audio_24k = lambda *_args, **_kwargs: wave  # it can only read files, and we do not make any
    result = aligner.align("sound from memory", song["lines"], use_lrc=False)
    lines = [[[w["text"], w["start"], w["end"]] for w in line["words"] if not w["skipped"]] for line in result.lines]
    print(json.dumps(lines), file=answer, flush=True)


if __name__ == "__main__":
    main()
