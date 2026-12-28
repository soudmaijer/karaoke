"""Finds when each word is sung, by matching the known lyrics to the vocals that were filtered out."""

import json
import re
import statistics
import unicodedata
from pathlib import Path

import numpy as np
import soxr
import torch

MODEL = "MahmoudAshraf/mms-300m-1130-forced-aligner"
RATE = 16000  # what the model expects
FRAME = 0.02  # seconds per model output
WINDOW = 16  # seconds of vocals to look at
SLACK = 3.0  # seconds a word may be off from its expected time
UNSURE_SLACK = 4.0  # the same, before anything is known about this song
MARGIN = 0.4  # words this close to the end of the vocals may still change
WORST_LETTER = -7.0  # a letter that is sung differently than written costs this much, not more
SKIP_WORD, SKIP_LETTER = 1.5, 0.3  # cost of leaving out a word: cheaper than forcing it where it is not heard
SECONDS_PER_LETTER = 0.09
AWAY_COST = 1.5  # per second that a word is away from its expected time
SHIFT_LINES = 5  # recent lines that decide how far the lyrics as a whole are off
LETTERS = {c: i + 4 for i, c in enumerate("aienoutsrmkldghybpwcvjzf'qx")}
BLANK = 0


def letters(word: str) -> list[int]:
    plain = unicodedata.normalize("NFD", word.lower().replace("’", "'"))
    return [LETTERS[c] for c in re.sub(r"[^a-z']", "", plain).strip("'")]


def match(scores: np.ndarray, words: list[list[int]], expected: list[float], slack: float) -> list[tuple | None]:
    """Best path through the words, in order. Returns (first frame, last frame, score) per word, None if not heard.

    The path may start at any word and stop anywhere, because the vocals can cut a line in two. It may also skip words:
    a choir or a mumbled line is often not recognised, and must not drag the words around it along.
    expected and slack are in frames: a word is used near its expected frame, and never further away than the slack.
    """
    tokens, owner = [BLANK], [-1]
    skip_cost = [0.0]  # what it costs to get here from the start by skipping every word
    for number, word in enumerate(words):
        for letter in word:
            tokens += [letter, BLANK]
            owner += [number, number]
            skip_cost += [np.inf, np.inf]
        owner[-1] = -1  # the pause after a word belongs to no word
        skip_cost[-1] = max(cost for cost in skip_cost if np.isfinite(cost)) + SKIP_WORD + SKIP_LETTER * len(word)
    tokens, owner, skip_cost = np.array(tokens), np.array(owner), np.array(skip_cost)
    pauses = np.flatnonzero(owner == -1)
    pause_cost = skip_cost[pauses]
    size = len(tokens)
    if size < 3:
        return [None] * len(words)

    centre = np.array([expected[o] if o >= 0 else 0 for o in owner])
    starts_word = np.concatenate([[False], (owner[1:] >= 0) & (owner[:-1] == -1)])
    can_skip = np.zeros(size, bool)  # from letter to letter, over the blank in between
    can_skip[3::2] = tokens[3::2] != tokens[1:-2:2]
    letter_scores = np.maximum(scores, WORST_LETTER)

    best = np.where(owner == -1, letter_scores[0, BLANK], -np.inf)
    came_from = np.zeros((len(scores), size), np.int16)  # how many states back
    for frame in range(1, len(scores)):
        step = np.concatenate([[-np.inf], best[:-1]])
        skip = np.where(can_skip, np.concatenate([[-np.inf, -np.inf], best[:-2]]), -np.inf)
        options = np.stack([best, step, skip])
        origin = options.argmax(axis=0)
        best = options.max(axis=0)

        at_pause = best[pauses] + pause_cost
        furthest = np.maximum.accumulate(at_pause)
        source = np.maximum.accumulate(np.where(at_pause == furthest, np.arange(len(pauses)), 0))
        skipped = source < np.arange(len(pauses))
        best[pauses] = furthest - pause_cost
        # Two moves in one frame: skip words, after the normal move that led to the pause before them.
        origin[pauses] = np.where(skipped, pauses - pauses[source] + origin[pauses[source]], origin[pauses])
        came_from[frame] = origin

        away = np.abs(frame - centre)
        best += letter_scores[frame, tokens] - np.where(starts_word, AWAY_COST * FRAME * away, 0)
        best[(owner >= 0) & (away > slack)] = -np.inf

    state = int(best.argmax())
    seen: dict[int, list] = {}
    for frame in range(len(scores) - 1, -1, -1):
        if tokens[state] != BLANK:
            seen.setdefault(int(owner[state]), []).append((frame, letter_scores[frame, tokens[state]]))
        state -= int(came_from[frame, state])
    return [
        (seen[n][-1][0], seen[n][0][0], float(np.mean([score for _frame, score in seen[n]]))) if n in seen else None
        for n in range(len(words))
    ]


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
            return self.model(torch.from_numpy(audio)[None].to(self.device)).logits[0].log_softmax(-1).cpu().numpy()


class WordTimer:
    def __init__(self, listen, memory: Path):
        self._listen = listen
        self._memory = memory
        self._shifts: dict[str, float] = json.loads(memory.read_text()) if memory.exists() else {}
        self._vocals = np.zeros(0, np.float32)
        self._end = 0.0  # second of captured audio where the vocals end
        self._track = None
        self._found: dict[tuple[int, int], tuple] = {}  # (line, word): (start, end, score)

    def shift(self, track_id: str) -> float:
        """Seconds the lines are sung later than their own times say."""
        return self._shifts.get(track_id, 0.0)

    def words(self, track_id: str) -> dict[int, dict[int, list[float]]]:
        """Per line number and word number: when that word starts and ends in the song."""
        result: dict[int, dict[int, list[float]]] = {}
        if track_id == self._track:
            for (line, word), (start, end, _score) in sorted(self._found.copy().items()):
                result.setdefault(line, {})[word] = [round(start, 2), round(end, 2)]
        return result

    def add(self, vocals: np.ndarray, rate: int, second: float):
        mono = soxr.resample(vocals.mean(axis=1), rate, RATE).astype(np.float32)
        self._vocals = np.concatenate([self._vocals, mono])[-WINDOW * RATE :]
        self._end = second + len(vocals) / rate

    def update(self, timeline, get_lines):
        heard = timeline.at(self._end - FRAME)
        if heard is None or not heard[2]:
            return
        track, position, _playing = heard
        if track.id != self._track:
            self._track, self._found = track.id, {}
        lines = get_lines(track.id)
        seconds = self._unbroken(timeline, track.id, position)
        vocals = self._vocals[-int(seconds * RATE) :] if seconds else self._vocals[:0]
        if not lines or len(vocals) < 2 * RATE or vocals.std() < 1e-3:
            return
        self._match(vocals, begin=position + FRAME - len(vocals) / RATE, end=position + FRAME, lines=lines)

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
        shift = self.shift(self._track)
        slack = SLACK if self._track in self._shifts else UNSURE_SLACK
        keys, words, expected = [], [], []
        for number, line in enumerate(lines):
            spelled = [letters(word) for word in line["text"].split()]
            begins = line["time"] + shift
            gap = lines[number + 1]["time"] - line["time"] if number + 1 < len(lines) else np.inf
            per_letter = min(SECONDS_PER_LETTER, 0.9 * gap / max(sum(map(len, spelled)), 1))
            for index, word in enumerate(spelled):
                if word and begin - slack < begins < end + slack:
                    keys.append((number, index))
                    words.append(word)
                    expected.append((begins - begin) / FRAME)
                begins += len(word) * per_letter
        if not words:
            return
        for key, found in zip(keys, match(self._listen(vocals), words, expected, slack=slack / FRAME)):
            known = self._found.get(key)
            if found is None:
                # This look has the most context, so it also overrules an earlier one that did hear the word.
                if known and begin + 1 < known[0] < end - MARGIN:
                    del self._found[key]
                continue
            word = (begin + found[0] * FRAME, begin + (found[1] + 1) * FRAME, found[2])
            if word[0] > begin + 0.1 and word[1] < end - MARGIN:
                self._found[key] = word
        self._update_shift(lines)

    def _update_shift(self, lines: list[dict]):
        begun = sorted(line for line, word in self._found if word == 0)[-SHIFT_LINES:]
        if len(begun) >= 3:
            shift = statistics.median(self._found[line, 0][0] - lines[line]["time"] for line in begun)
            if abs(shift - self.shift(self._track)) >= 0.1:
                self._shifts[self._track] = round(shift, 2)
                self._memory.write_text(json.dumps(self._shifts))
