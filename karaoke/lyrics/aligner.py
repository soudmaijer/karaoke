"""Places the words of known lyrics with FuseAlign, while the app listens ahead.

FuseAlign gets a stretch of about half a minute with only the lines that belong in it, and says for every word where it is and
whether it is there at all. Which lines those are follows from their own times and the shift of the song.
"""

import os
import time
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from multiprocessing import get_context
from typing import NamedTuple

import numpy as np

from karaoke.lyrics.matching import is_tangled

MODEL, REVISION = "Zyphra/zyphra-fusealign-v2", "4aec425eaa73a71c431a468bb347fee474509691"
RATE = 16000  # what the model expects
LENGTH = 28.0  # seconds: the model takes 30 at most
BEFORE = 0.8  # seconds of sound before the first line, because its time is not exact
CUT = 0.1  # seconds before the line that is left out
LAST_LINE = 10.0  # seconds the last line of a song takes at most
PRESENT = 0.1  # probability from which a word counts as sung
REST = 120  # seconds without anything to place, after which the model leaves the memory
MEMORY = 12e9  # bytes a Mac needs for this next to everything else
HEARD = 0.5  # part of the words of a line that must be there, or the line belongs somewhere else

Words = dict[int, dict[int, list[float]]]  # {line: {word: [start, end]}}


class Stretch(NamedTuple):
    """A part of the song with whole lines."""

    begin: float
    end: float
    lines: list[int]


def find_stretch(lines: list[dict], shift: float, begin: float, end: float, duration: float = np.inf) -> Stretch | None:
    """The last whole lines between these two seconds of the song."""
    due = [line["time"] + shift for line in lines] + [np.inf]
    if lines:
        due[-1] = min(due[-2] + LAST_LINE, duration - 0.5)
    begin = max(begin, end - LENGTH)
    inside = [n for n in range(len(lines)) if due[n] - BEFORE >= begin - (BEFORE if begin <= 0 else 0) and due[n + 1] - CUT <= end]
    sung = [n for n in inside if lines[n]["text"]]
    if not sung:
        return None
    return Stretch(max(0.0, begin, due[sung[0]] - BEFORE), min(end, due[sung[-1] + 1] - CUT), sung)


def heard_so_far(lines: list[dict], starts: list[float | None]) -> list[dict]:
    """Lyrics without times, with the starts that the live model found. The last one only says where the line before it ends."""
    found = [{**line, "time": start} for line, start in zip(lines, starts) if start is not None]
    return found and [*found[:-1], {**found[-1], "text": ""}]


def place(stretch: Stretch, texts: list[str], intervals: list, presence: list[float]) -> Words:
    """Gives the words back to their lines, without the lines that are mostly not there."""
    result: Words = {}
    at = 0
    for line, text in zip(stretch.lines, texts):
        size = len(text.split())
        words = {
            n: [round(stretch.begin + intervals[at + n][0], 2), round(stretch.begin + intervals[at + n][1], 2)]
            for n in range(size) if intervals[at + n] is not None and presence[at + n] >= PRESENT
        }
        at += size
        if words and len(words) >= HEARD * size and not is_tangled(words):
            result[line] = words
    return result


def in_order(words: dict[int, list[float]], until: float | None) -> dict[int, list[float]]:
    """The words of a placed line, one after the other and over before the next line starts (`until`).

    FuseAlign places every word by itself: now and then one lasts 10 seconds, or lies in another line. The screen waits for a word to
    end, so that would hold up the lyrics.
    """
    chains: list[list[int]] = []  # per word: the longest row of words that follow each other and end with it
    fitting = [n for n in sorted(words) if until is None or words[n][0] < until]
    for n in fitting:
        before = [chain for chain in chains if words[chain[-1]][0] <= words[n][0]]
        chains.append([*max(before, key=len, default=[]), n])
    kept = max(chains, key=len, default=[])
    result = {}
    for n, following in zip(kept, [*kept[1:], None]):
        limits = [words[n][1], until if following is None else words[following][0]]
        result[n] = [words[n][0], min(limit for limit in limits if limit is not None)]
    return result


_model = None  # in the process of its own


def _load():
    global _model
    if _model is None:
        import torch
        from fusealign_hub import aligner
        from fusealign_hub.model import cast_autocast_weights
        from huggingface_hub import hf_hub_download
        from huggingface_hub.utils import disable_progress_bars

        disable_progress_bars()
        checkpoint = hf_hub_download(MODEL, aligner.CHECKPOINT_FILE, revision=REVISION)
        _model = aligner.load_aligner(checkpoint, device="cpu")
        if torch.backends.mps.is_available():
            # Half precision, which the model was made for but only uses with CUDA. Made smaller first and then moved: that takes
            # much less memory than the other way around.
            cast_autocast_weights(_model.model)
            _model.model.forward = torch.autocast("mps", dtype=torch.bfloat16)(_model.model.forward)
            _model.model.to("mps")
            _model.encoder.to("mps")
    return _model


def _align(sound: np.ndarray, words: list[str]) -> tuple[list, list[float]]:
    import torch

    intervals, presence = _load().intervals_batch([torch.from_numpy(sound)], [words], asr_word_lists=[[]])[0]
    return [i and (float(i[0]), float(i[1])) for i in intervals], [float(p) for p in presence]


def has_room() -> bool:
    """Whether this Mac has enough memory for it. Without it the live model does the work."""
    return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") >= MEMORY


class Aligner:
    """Works in a process of its own, because this would make the music stutter. Does one stretch at a time.

    The model takes much memory, so that process only exists while there are songs to place.
    """

    def __init__(self, run=_align, prepare=_load):
        self._run, self._prepare = run, prepare
        self._process = None
        self._busy = False
        self._used = 0.0

    def wake(self) -> bool:
        """Loads the model when it is not there. Returns whether it can take a stretch now."""
        if self._process is None:
            self._start()
        self._used = time.monotonic()
        return not self._busy

    def rest(self):
        """Gives the memory back when there was nothing to place for a while."""
        if self._process and not self._busy and time.monotonic() - self._used > REST:
            self.close()

    def _start(self):
        self._busy = True
        self._process = ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn"))
        self._process.submit(self._warm_up, self._prepare).add_done_callback(self._ready)

    @staticmethod
    def _warm_up(prepare):
        prepare()  # the first time this downloads the model; until then the lyrics follow the live model

    def _ready(self, done):
        if not done.cancelled() and done.exception():
            print(f"\nFuseAlign laden mislukt: {done.exception()!r}")
            return  # stays busy: the song goes on without it
        self._busy = False

    def align(self, sound: np.ndarray, stretch: Stretch, lines: list[dict], on_done):
        """sound: the mono sound of the stretch. on_done gets the words, in the background."""
        texts = [lines[n]["text"] for n in stretch.lines]
        self._busy = True

        def finish(done):
            self._busy = False
            if done.cancelled():
                return
            if isinstance(done.exception(), BrokenProcessPool):
                self._start()
            elif done.exception():
                print(f"\nWoorden plaatsen mislukt: {done.exception()!r}")
            else:
                on_done(place(stretch, texts, *done.result()))

        try:
            self._process.submit(self._run, sound, [word for text in texts for word in text.split()]).add_done_callback(finish)
        except BrokenProcessPool:
            self._start()

    def close(self):
        if self._process:
            self._process.shutdown(wait=False, cancel_futures=True)
            self._process = None
