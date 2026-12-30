"""Finds when each word is sung, by matching the known lyrics to the vocals that were filtered out."""

from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import soxr
import torch
from huggingface_hub.constants import HF_HUB_CACHE

from karaoke.lyrics.aligner import Aligner, find_stretch, heard_so_far, in_order
from karaoke.lyrics.clock import SongClock, load_loudness
from karaoke.lyrics.matching import (
    BLANK,
    FRAME,
    LETTER_COUNT,
    SLACK,
    UNSURE_SLACK,
    WORST_LETTER,
    find_words,
    match_song,
    median_shift,
    phrases,
    sung_frames,
    tidy,
    time_lyrics,
)
from karaoke.lyrics.songbook import SongBook

MODEL = "MahmoudAshraf/mms-300m-1130-forced-aligner"
RATE = 16000  # what the model expects
KEEP = 30  # seconds of vocals to remember
WINDOW = 16  # seconds of vocals the model listens to at once
LOOK_BACK = 45  # seconds in which the words are placed again: more context places them better, and even longer adds nothing
UNUSED = 1e9  # bytes the graphics card may keep aside before it has to give them back
MARGIN = 0.4  # words this close to the end of the vocals may still change
SHIFT_LINES = 5  # recent lines that decide how far the lyrics as a whole are off
TIME_EVERY = 2  # the same for lyrics without times: soon, because the text on the screen waits for it
ALIGN_EVERY = 4  # seconds of new singing after which FuseAlign places the last lines again
SETTLED = 15  # seconds after which a placed line no longer changes, because it is almost on the screen
LEARN_EVERY = 45  # seconds of new singing after which the song so far is worked out again


def has_model() -> bool:
    """Whether the model is on this Mac already, or still has to be downloaded."""
    return any((Path(HF_HUB_CACHE) / f"models--{MODEL.replace('/', '--')}").glob("snapshots/*/config.json"))


def downloaded() -> int:
    """Bytes of the model that are on this Mac so far."""
    files = (Path(HF_HUB_CACHE) / f"models--{MODEL.replace('/', '--')}" / "blobs").glob("*")
    return sum(file.stat().st_blocks * 512 for file in files)  # what is really written: the file may get its full length at once


class Listener:
    """Turns vocals into letter probabilities, in any language written with the Latin alphabet."""

    def __init__(self):
        from transformers import Wav2Vec2ForCTC
        from transformers.utils import logging

        logging.set_verbosity_error()
        logging.disable_progress_bar()
        self.device = "mps" if torch.backends.mps.is_available() else "cpu"
        self.model = Wav2Vec2ForCTC.from_pretrained(MODEL, use_safetensors=True).to(self.device).eval()

    def __call__(self, vocals: np.ndarray) -> np.ndarray:
        audio = (vocals - vocals.mean()) / (vocals.std() + 1e-5)
        with torch.inference_mode():
            scores = self.model(torch.from_numpy(audio)[None].to(self.device)).logits[0].log_softmax(-1).cpu().numpy()
        if self.device == "mps" and torch.mps.driver_allocated_memory() - torch.mps.current_allocated_memory() > UNUSED:
            torch.mps.empty_cache()  # it grows with every new length of sound
        return scores


class Recording:
    """The letter probabilities of one song so far, from the look that had the most singing around each moment."""

    def __init__(self):
        self.scores = np.zeros((0, LETTER_COUNT), np.float16)
        self.context = np.zeros(0, np.int32)  # frames to the nearest edge of the look it came from, 0: not heard
        self.loudness = np.zeros(0, np.float32)  # of the vocals, per frame
        self.fresh = 0  # frames that were added since the song was last worked out

    def add(self, scores: np.ndarray, begin: float, vocals: np.ndarray):
        first = round(begin / FRAME)
        size = round(RATE * FRAME)
        loudness = np.sqrt((vocals[: len(vocals) // size * size].reshape(-1, size) ** 2).mean(axis=1))
        loudness = np.pad(loudness, (0, max(0, len(scores) - len(loudness))), mode="edge")[: len(scores)] + 1e-5
        if first < 0:
            scores, loudness, first = scores[-first:], loudness[-first:], 0
        last = first + len(scores)
        if last > len(self.scores):
            extra = last - len(self.scores)
            silence = np.full((extra, LETTER_COUNT), WORST_LETTER, np.float16)
            silence[:, BLANK] = 0
            self.scores = np.concatenate([self.scores, silence])
            self.context = np.concatenate([self.context, np.zeros(extra, np.int32)])
            self.loudness = np.concatenate([self.loudness, np.zeros(extra, np.float32)])
        context = np.minimum(np.arange(len(scores)), np.arange(len(scores))[::-1]) + 1
        better = context > self.context[first:last]
        self.fresh += int((self.context[first:last] == 0).sum())
        self.scores[first:last][better] = scores[better]
        self.context[first:last][better] = context[better]
        self.loudness[first:last] = loudness

    @classmethod
    def load(cls, path: Path) -> "Recording":
        """What was heard an earlier time, to add to."""
        result = cls()
        if path.exists():
            with np.load(path) as saved:
                result.scores, result.context, result.loudness = saved["scores"], saved["context"], saved["loudness"]
            result.fresh = 1  # so the song is worked out once more when it is over
        return result

    def save(self, path: Path):
        """What the model understood and how loud the singing was, to try improvements on real songs. No audio."""
        np.savez_compressed(path, scores=self.scores, context=self.context, loudness=self.loudness)

    def heard_lines(self, lines: list[dict], shift: float) -> set[int]:
        """The lines that were heard from start to finish."""
        result = set()
        for number, line in enumerate(lines):
            begin = line["time"] + shift
            end = lines[number + 1]["time"] + shift if number + 1 < len(lines) else begin + 5
            first, last = max(0, int(begin / FRAME)), int(min(end, begin + 8) / FRAME)
            if line["text"] and last > first and (self.context[first:last] > 0).sum() > 0.95 * (last - first):
                result.add(number)
        return result


class WordTimer:
    def __init__(self, listen, songs: SongBook, aligner: Aligner | None = None):
        self._listen = listen
        self._aligner = aligner
        self._aligned_to = 0.0  # second of the current song
        self._songs = songs
        self._vocals = np.zeros(0, np.float32)
        self._end = 0.0  # second of captured audio where the vocals end
        self._track = None
        self._found: dict[tuple[int, int], tuple] = {}  # (line, word): (start, end, score)
        self._recording = Recording()
        self._clock = SongClock()
        self._heard_to = 0.0  # second of the current song
        self._sung: dict[str, list] = {}  # per song: the stretches with singing
        self._live: dict[str, dict] = {}  # words found while playing, for this song and the one before
        # In processes of their own, because this work would make the music stutter.
        self._finder = self._new_process()
        self._timing = False  # whether the worker is giving times to lyrics that have none
        self._worker = self._new_process()

    @staticmethod
    def _new_process() -> ProcessPoolExecutor:
        return ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn"))

    def _find_words(self, *args) -> dict:
        try:
            return self._finder.submit(find_words, *args).result()
        except BrokenProcessPool:
            self._finder = self._new_process()
            raise

    def offset(self, track_id: str) -> float:
        """Seconds to add to the position of Spotify, to get the clock of the words."""
        return self._clock.offset(track_id)

    def shift(self, track_id: str) -> float:
        """Seconds the lines are sung later than their own times say."""
        return self._songs.get(track_id).get("shift", 0.0)

    def has_heard_words(self, track_id: str) -> bool:
        """Whether words were recognised since the app started, so not those that are remembered from another time."""
        return bool(self._live.get(track_id))

    def words(self, track_id: str) -> dict[int, dict[int, list[float]]]:
        """Per line number and word number: when that word starts and ends in the song."""
        result: dict[int, dict[int, list[float]]] = {}
        for (line, word), (start, end, _score) in sorted(self._live.get(track_id, {}).copy().items()):
            result.setdefault(line, {})[word] = [round(start, 2), round(end, 2)]
        song, placed = self._songs.get(track_id), self._songs.aligned(track_id)
        result = song["words"] if song.get("refined") else result | song.get("words", {})
        lines, timed = song.get("lines", []), song.get("timed", True)
        starts = {n: min(words.values())[0] for n, words in result.items() if words}

        def due(line: int) -> float | None:
            return lines[line]["time"] + self.shift(track_id) if timed and line < len(lines) else None

        def checked(n: int, words: dict[int, list[float]]) -> dict[int, list[float]]:
            if n in placed:
                ahead = (start for start in (starts.get(n + 1), due(n + 1)) if start and start > starts[n])
                return in_order(words, until=next(ahead, None))
            if song.get("refined") or n >= len(lines):
                return words
            return tidy(words, lines[n]["text"], next_line=due(n + 1))

        return {n: checked(n, words) for n, words in result.items()}

    def silences(self, track_id: str) -> list[list[float]]:
        """The stretches in which nobody sings. The last one lasts until where the song was heard."""
        sung = self._sung.get(track_id) or self._songs.get(track_id).get("sung") or []
        ends = [0.0, *(end for _begin, end in sung)]
        begins = [*(begin for begin, _end in sung), self._heard_to if track_id == self._track else ends[-1]]
        return [[end, begin] for end, begin in zip(ends, begins) if begin - end >= 1]

    def add(self, vocals: np.ndarray, rate: int, second: float):
        if abs(second - self._end) > 0.05:
            self._vocals = self._vocals[:0]  # the capture was interrupted: what came before does not connect
        mono = soxr.resample(vocals.mean(axis=1), rate, RATE).astype(np.float32)
        self._vocals = np.concatenate([self._vocals, mono])[-KEEP * RATE :]
        self._end = second + len(vocals) / rate

    def update(self, timeline, get_lines):
        if self._aligner:
            self._aligner.rest()
        heard = timeline.at(self._end - FRAME)
        if heard is None:
            return
        if not heard[2]:
            self._finish(get_lines)  # paused, or the end of the list: nothing more may come
            return
        track, position, _playing = heard
        if track.id != self._track:
            self._finish(get_lines)
            self._track, self._found = track.id, {}
            # Lyrics without times are always worked out as a whole, so then a part alone would lose the rest.
            timed = self._songs.get(track.id).get("timed", True)
            self._recording = Recording() if timed else Recording.load(self._songs.recording(track.id))
            self._live = dict(list(self._live.items())[-1:]) | {track.id: self._found}
            self._heard_to = self._aligned_to = 0.0
            self._clock.start(track.id, load_loudness(self._songs.recording(track.id)))
        seconds = self._unbroken(timeline, track.id, position)
        vocals = self._vocals[-int(seconds * RATE) :] if seconds else self._vocals[:0]
        self._clock.compare(track.id, vocals, RATE, end=position + FRAME)
        if self._songs.is_placed(track.id):
            return  # everything is known already
        lines = get_lines(track.id)
        if not lines or len(vocals) < 2 * RATE or vocals.std() < 1e-3:
            return
        end = position + FRAME + self.offset(track.id)
        if self._songs.is_refined(track.id):
            self._align(vocals, end, lines, track.duration)
            return
        self._match(vocals[-WINDOW * RATE :], begin=end - min(WINDOW, len(vocals) / RATE), end=end, lines=lines)
        self._align(vocals, end, lines, track.duration)
        if self._songs.get(track.id).get("timed", True) and self._recording.fresh * FRAME >= LEARN_EVERY:
            self._learn(lines)

    def _finish(self, get_lines):
        if self._track and self._recording.fresh:
            self._learn(get_lines(self._track))
            self._keep()

    def _keep(self):
        """At the end of a song, unless an earlier time heard more of it."""
        heard = int((self._recording.context > 0).sum())
        if heard > self._songs.get(self._track).get("heard", 0):
            self._recording.save(self._songs.recording(self._track))
            self._songs.update(self._track, heard=heard, sung=self._sung.get(self._track, []))

    def close(self):
        if self._track:
            self._keep()
        if self._aligner:
            self._aligner.close()
        for process in (self._finder, self._worker):
            process.shutdown(wait=False, cancel_futures=True)

    def _unbroken(self, timeline, track_id: str, position: float) -> int:
        """How many seconds back the song played on without a pause, seek or other track."""
        seconds = 0
        while seconds + 1 <= len(self._vocals) / RATE:
            earlier = timeline.at(self._end - FRAME - seconds - 1)
            if earlier is None or earlier[0].id != track_id or abs(position - seconds - 1 - earlier[1]) > 0.2:
                break
            seconds += 1
        return seconds

    def _match(self, vocals: np.ndarray, begin: float, end: float, lines: list[dict]):
        scores = self._listen(vocals)
        self._recording.add(scores, begin, vocals)
        self._heard_to = end
        self._sung[self._track] = phrases(self._recording.loudness)
        if not self._songs.get(self._track).get("timed", True):
            if self._recording.fresh * FRAME >= TIME_EVERY and not self._timing:
                self._time_lyrics(lines)
            return
        last = round(begin / FRAME) + len(scores)
        first = max(0, last - round(LOOK_BACK / FRAME))
        begin = first * FRAME
        scores = self._recording.scores[first:last].astype(float)
        singing = sung_frames(self._recording.loudness)[first:last]
        slack = SLACK if "shift" in self._songs.get(self._track) else UNSURE_SLACK
        for key, word in self._find_words(scores, begin, lines, self.shift(self._track), slack, singing).items():
            known = self._found.get(key)
            if word and word[0] > begin + 0.1 and word[1] < end - MARGIN:
                self._found[key] = word
            elif word is None and known and begin + 1 < known[0] < end - MARGIN:
                # This look has the most context, so it also overrules an earlier one that did hear the word.
                del self._found[key]
        song = self._songs.get(self._track)
        placed = {(n, 0): song["words"][n][0] for n in self._songs.aligned(self._track) if 0 in song["words"][n]}
        shift = median_shift({key: t for key, t in (self._found | placed).items() if t[0] < end}, lines, recent=SHIFT_LINES)
        if shift is not None and abs(shift - self.shift(self._track)) >= 0.1:
            self._songs.update_live(self._track, shift=shift)

    def _align(self, vocals: np.ndarray, end: float, lines: list[dict], duration: float):
        """Lets FuseAlign place the last lines."""
        track_id = self._track
        if not self._aligner or not self._aligner.wake():
            return
        if abs(end - self._aligned_to) < ALIGN_EVERY:
            return
        song = self._songs.get(track_id)
        if not song.get("timed", True):
            lines = heard_so_far(lines, song.get("starts", []))
        shift = self.shift(track_id)
        if self._songs.is_refined(track_id):  # its words say better than its lines where they are
            lines = [
                {**line, "time": min(song["words"][n].values())[0] if song["words"].get(n) else line["time"] + shift}
                for n, line in enumerate(lines)
            ]
            shift = 0.0
        begin = end - len(vocals) / RATE
        stretch = find_stretch(lines, shift, begin, end, duration)
        if stretch is None:
            return
        self._aligned_to = end
        sound = vocals[round((stretch.begin - begin) * RATE) : round((stretch.end - begin) * RATE)]

        def remember(words):
            known = self._songs.aligned(track_id)
            self._songs.align(track_id, {n: line for n, line in words.items() if n not in known or min(line.values())[0] > end - SETTLED})

        self._aligner.align(sound, stretch, lines, on_done=remember)

    def _time_lyrics(self, lines: list[dict], finished: bool = False):
        track_id, recording = self._track, self._recording
        recording.fresh = 0
        heard = np.flatnonzero(recording.context)
        from_start = len(heard) > 0 and heard[0] * FRAME < 5
        self._timing = True
        work = self._worker.submit(time_lyrics, recording.scores.copy(), lines, from_start, sung_frames(recording.loudness))

        def remember(done):
            self._timing = False
            if done.cancelled():
                return
            if done.exception():
                print(f"\nSongtekst van tijden voorzien mislukt: {done.exception()!r}")
                return
            found, starts = done.result()
            words: dict[int, dict[int, list[float]]] = {}
            for (line, word), (start, end, _score) in sorted(found.items()):
                words.setdefault(line, {})[word] = [round(start, 2), round(end, 2)]
            words, starts = self._songs.keep_aligned(track_id, words, starts)
            changes = {"words": words, "starts": starts}
            known = [start for start in starts if start is not None]
            if finished and from_start and len(known) >= 0.85 * len(starts):
                # From now on these are ordinary lyrics with times.
                last = known[-1]
                timed = [{**line, "time": last + n * 0.01 if t is None else t} for n, (line, t) in enumerate(zip(lines, starts))]
                changes = {"words": words, "lines": timed, "timed": True, "shift": 0.0}
            self._songs.update_live(track_id, **changes)

        work.add_done_callback(remember)

    def _learn(self, lines: list[dict]):
        """Works out the song from everything heard so far, and remembers the result for next time."""
        track_id, recording = self._track, self._recording
        if not lines or not recording.fresh:
            return
        if not self._songs.get(track_id).get("timed", True):
            self._time_lyrics(lines, finished=True)
            return
        recording.fresh = 0
        work = self._worker.submit(match_song, recording.scores.copy(), lines, self.shift(track_id), sung_frames(recording.loudness))

        def remember(done):
            if done.cancelled():
                return
            if done.exception():
                print(f"\nNummer uitwerken mislukt: {done.exception()!r}")
                return
            found, shift = done.result()
            self._songs.learn(track_id, found=found, heard_lines=recording.heard_lines(lines, shift), shift=shift)

        work.add_done_callback(remember)
