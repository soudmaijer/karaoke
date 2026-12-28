"""Matches known lyrics to letter probabilities. Only needs numpy, so it can run in a separate process."""

import re
import statistics
import unicodedata

import numpy as np

FRAME = 0.02  # seconds per model output
SLACK = 3.0  # seconds a word may be off from its expected time
UNSURE_SLACK = 4.0  # the same, before anything is known about this song
WORST_LETTER = -7.0  # a letter that is sung differently than written costs this much, not more
SKIP_WORD, SKIP_LETTER = 1.5, 0.3  # cost of leaving out a word: cheaper than forcing it where it is not heard
SECONDS_PER_LETTER = 0.09
AWAY_COST = 1.5  # per second that a word is away from its expected time
PAUSE_COST = 1.0  # per second of silence inside a line, so one line is not stretched over half a song
QUIET = 1.0  # log10: this much softer than the loud parts of the singing counts as silence
BREATH = 0.35  # seconds of silence that separate two phrases
GUESS_LINES = 2  # lines after the last one that was heard that may be placed on the next phrases
LETTERS = {c: i + 4 for i, c in enumerate("aienoutsrmkldghybpwcvjzf'qx")}
LETTER_COUNT = 31
BLANK = 0


def letters(word: str) -> list[int]:
    plain = unicodedata.normalize("NFD", word.lower().replace("’", "'"))
    return [LETTERS[c] for c in re.sub(r"[^a-z']", "", plain).strip("'")]


def match(
    scores: np.ndarray, words: list[list[int]], expected: list[float] | None, slack: float = np.inf, from_start: bool = False,
    lines: list[int] | None = None,
) -> list[tuple | None]:
    """Best path through the words, in order. Returns (first frame, last frame, score) per word, None if not heard.

    The path may start at any word and stop anywhere, because the vocals can cut a line in two. It may also skip words:
    a choir or a mumbled line is often not recognised, and must not drag the words around it along.
    expected and slack are in frames: a word is used near its expected frame, and never further away than the slack.
    Without expected frames only the order of the words counts. from_start: the vocals begin where the words begin.
    lines: the line number of each word, to keep the words of a line together.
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

    centre = np.array([expected[o] if o >= 0 else 0 for o in owner]) if expected else None
    starts_word = np.concatenate([[False], (owner[1:] >= 0) & (owner[:-1] == -1)])
    can_skip = np.zeros(size, bool)  # from letter to letter, over the blank in between
    can_skip[3::2] = tokens[3::2] != tokens[1:-2:2]
    letter_scores = np.maximum(scores, WORST_LETTER)

    waiting = np.zeros(size)  # cost per frame of waiting inside a word or a line
    waiting[(tokens == BLANK) & (owner >= 0)] = PAUSE_COST * FRAME
    if lines:
        same_line = [a == b for a, b in zip(lines, lines[1:])]
        waiting[pauses[1:-1][same_line]] = PAUSE_COST * FRAME

    best = np.where(owner == -1, letter_scores[0, BLANK], -np.inf)
    if from_start:
        best[pauses] -= pause_cost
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

        best += letter_scores[frame, tokens] - waiting
        if centre is not None:
            away = np.abs(frame - centre)
            best -= np.where(starts_word, AWAY_COST * FRAME * away, 0)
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


def find_words(scores: np.ndarray, begin: float, lines: list[dict], shift: float, slack: float) -> dict[tuple, tuple | None]:
    """Looks for the lines that belong to this part of the song, which starts at second begin.

    Returns (start, end, score) per (line number, word number), None for a word that was not heard.
    """
    end = begin + len(scores) * FRAME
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
        return {}
    return {
        key: found and (begin + found[0] * FRAME, begin + (found[1] + 1) * FRAME, found[2])
        for key, found in zip(keys, match(scores, words, expected, slack=slack / FRAME, lines=[number for number, _index in keys]))
    }


def median_shift(found: dict[tuple, tuple], lines: list[dict], recent: int | None = None) -> float | None:
    """How much later than their own times the lines are sung, from the lines whose first word was heard."""
    begun = sorted(line for line, word in found if word == 0)
    begun = begun[-recent:] if recent else begun
    if len(begun) < 3:
        return None
    return round(statistics.median(found[line, 0][0] - lines[line]["time"] for line in begun), 2)


def match_song(scores: np.ndarray, lines: list[dict], shift: float) -> tuple[dict[tuple, tuple], float]:
    """Matches a whole song at once. Looks again when the lyrics turn out to be off by more than was thought."""
    scores = scores.astype(float)
    for _attempt in range(2):
        found = {k: v for k, v in find_words(scores, 0.0, lines, shift, SLACK).items() if v}
        better = median_shift(found, lines)
        if better is None or abs(better - shift) < 0.3:
            break
        shift = better
    return found, shift if better is None else better


def phrases(loudness: np.ndarray) -> list[tuple[float, float]]:
    """Start and end of every stretch of singing, split where the singer breathes. loudness: per frame, 0 is unknown."""
    if not (loudness > 0).any():
        return []
    level = np.log10(loudness + 1e-5)
    level = np.convolve(level, np.ones(5) / 5, mode="same")
    singing = level > np.quantile(level[loudness > 0], 0.9) - QUIET
    edges = np.flatnonzero(np.diff(np.concatenate([[0], singing.astype(int), [0]])))
    result: list[list[float]] = []
    for start, end in zip(edges[::2] * FRAME, edges[1::2] * FRAME):
        if result and start - result[-1][1] < BREATH:
            result[-1][1] = end
        else:
            result.append([start, end])
    return [(round(float(start), 2), round(float(end), 2)) for start, end in result if end - start > 0.2]


def time_lyrics(
    scores: np.ndarray, lines: list[dict], from_start: bool, sung: list[tuple[float, float]] = ()
) -> tuple[dict[tuple, tuple], list[float | None]]:
    """Gives times to lyrics that have none. Returns the words that were heard and a start for each line.

    Lines that were not understood go to the start of a phrase in sung. Further lines get None: guessing there would
    make the text run ahead of the singer.
    """
    spelled = [[letters(word) for word in line["text"].split()] for line in lines]
    keys = [(n, i) for n, line in enumerate(spelled) for i, word in enumerate(line) if word]
    result = match(scores.astype(float), [spelled[n][i] for n, i in keys], expected=None, from_start=from_start, lines=[n for n, _i in keys])
    found = {key: (t[0] * FRAME, (t[1] + 1) * FRAME, t[2]) for key, t in zip(keys, result) if t}

    starts: list[float | None] = [None] * len(lines)
    for number, line in enumerate(spelled):
        heard = [index for index in range(len(line)) if (number, index) in found]
        if heard and len(heard) >= 0.4 * len(line):
            before = sum(map(len, line[: heard[0]])) * SECONDS_PER_LETTER
            starts[number] = max(0.0, found[number, heard[0]][0] - before)
        else:
            found = {key: t for key, t in found.items() if key[0] != number}  # a loose word is probably chance

    known = [number for number, start in enumerate(starts) if start is not None]
    for left, right in zip(known, known[1:]):
        sizes = [max(1, sum(map(len, spelled[n]))) for n in range(left, right)]
        for number in range(left + 1, right):
            share = sum(sizes[: number - left]) / sum(sizes)
            guess = starts[left] + share * (starts[right] - starts[left])
            near = [begin for begin, _end in sung if abs(begin - guess) < 4 and starts[number - 1] + 0.5 < begin < starts[right] - 0.5]
            starts[number] = min(near, key=lambda begin: abs(begin - guess)) if near else max(guess, starts[number - 1])
    if known:
        for number in range(known[0] - 1, -1, -1):
            starts[number] = max(0.0, starts[number + 1] - 3)
        last = known[-1]
        busy_until = max(t[1] for key, t in found.items() if key[0] == last)
        next_phrases = [begin for begin, _end in sung if begin > busy_until + BREATH]
        for number, begin in zip(range(last + 1, min(last + 1 + GUESS_LINES, len(lines))), next_phrases):
            starts[number] = begin
    return found, [start if start is None else round(start, 2) for start in starts]
