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
LOUD_AT_LEAST = -1.8  # log10: singing is about -1, what is left of the instruments in a quiet intro below -3
BREATH = 0.35  # seconds of silence that separate two phrases
# A line that is sung but not understood is "mumbled": it takes up a stretch of singing instead of words.
MUMBLE_COST = 8.0  # so understanding the words is always better...
MUMBLE_GAIN = 0.04  # ...per frame of singing it explains
MUMBLE_SILENCE = 0.2  # cost per frame of silence, so one line does not take two phrases
MUMBLE_LATE = 0.2  # cost per frame once the next line is due, so one line does not take a whole chorus without a breath
MUMBLE_AWAY = 8.0  # per second that it starts away from its expected time: without words that is the best clue
MUMBLE_HALFWAY = 4.0  # extra cost of starting in the middle of a phrase: that is usually just a long last note...
MUMBLE_HALFWAY_UNTIMED = 10.0  # ...and more so when the lyrics have no times to go by
SILENT_LETTER = 1.0  # cost per letter that would be sung in silence
SILENT_PAUSE = 2.0  # extra cost per second of silence inside a line
UNEXPLAINED = 0.05  # cost per frame of singing that belongs to no line
LONGEST_GAP = 2.0  # seconds between two words of a line
LONGEST_WORD = (1.0, 0.25)  # seconds, plus seconds per letter: more is an instrument that sounds like singing
LONGEST_LINE = (1.5, 0.2)  # the same for a line that was not understood
LETTERS = {c: i + 4 for i, c in enumerate("aienoutsrmkldghybpwcvjzf'qx")}
LETTER_COUNT = 31
BLANK = 0
EXCLAMATION = re.compile(r"o+h*|a+h*|u+h+|h[aeo]+y*|l[aå]+|na+|ye+a+h*|m+|wh?o+a*h*|da+|doo+|eh+|hé", re.IGNORECASE)
EXCLAMATION_OFF = 1.0  # seconds an exclamation may start from where the lines around it say
NEARBY = 5  # lines


def letters(word: str) -> list[int]:
    plain = unicodedata.normalize("NFD", word.lower().replace("’", "'"))
    return [LETTERS[c] for c in re.sub(r"[^a-z']", "", plain).strip("'")]


def match(
    scores: np.ndarray, words: list[list[int]], expected: list[float] | None, slack: float = np.inf, from_start: bool = False,
    lines: list[int] | None = None, singing: np.ndarray | None = None, next_due: dict[int, float] | None = None,
) -> tuple[list[tuple | None], dict[int, tuple[int, int]]]:
    """Best path through the words, in order.

    Returns (first frame, last frame, score) per word, None if not heard, and (first frame, last frame) per line that
    was sung but not understood.

    The path may start at any word and stop anywhere, because the vocals can cut a line in two. It may also skip words:
    a choir or a mumbled line is often not recognised, and must not drag the words around it along.
    expected and slack are in frames: a word is used near its expected frame, and never further away than the slack.
    Without expected frames only the order of the words counts. from_start: the vocals begin where the words begin.
    lines: the line number of each word, to keep the words of a line together.
    singing: per frame whether there is singing, to give a line that is not understood its own stretch of singing.
    next_due: per line number the expected frame of the line after it.
    """
    tokens, owner = [BLANK], [-1]
    skip_cost = [0.0]  # what it costs to get here from the start by skipping every word
    reached = 0.0
    for number, word in enumerate(words):
        for letter in word:
            tokens += [letter, BLANK]
            owner += [number, number]
            skip_cost += [np.inf, np.inf]
        owner[-1] = -1  # the pause after a word belongs to no word
        reached += SKIP_WORD + SKIP_LETTER * len(word)
        skip_cost[-1] = reached
    tokens, owner = np.array(tokens), np.array(owner)
    pauses = np.flatnonzero(owner == -1)
    pause_cost = np.array(skip_cost)[pauses]
    size = len(tokens)
    if size < 3:
        return [None] * len(words), {}

    centre = np.array([expected[o] if o >= 0 else 0 for o in owner]) if expected else None
    starts_word = np.concatenate([[False], (owner[1:] >= 0) & (owner[:-1] == -1)])
    can_skip = np.zeros(size, bool)  # from letter to letter, over the blank in between
    can_skip[3::2] = tokens[3::2] != tokens[1:-2:2]
    letter_scores = np.maximum(scores, WORST_LETTER)

    waiting = np.zeros(size)  # cost per frame of waiting inside a word or a line
    waiting[(tokens == BLANK) & (owner >= 0)] = PAUSE_COST * FRAME
    between_lines = np.ones(len(pauses), bool)
    if lines:
        between_lines[1:-1] = [a != b for a, b in zip(lines, lines[1:])]
        waiting[pauses[~between_lines]] = PAUSE_COST * FRAME

    # One extra state per line, from the pause before the line to the pause after it.
    edges = pauses[between_lines]
    before, after = edges[:-1], edges[1:]
    can_mumble = singing is not None and lines is not None
    line_centre = np.array([centre[state + 1] for state in before]) if centre is not None else None
    mumbled = np.full(len(before), -np.inf)
    halfway_cost = MUMBLE_HALFWAY if centre is not None else MUMBLE_HALFWAY_UNTIMED
    late = np.array([(next_due or {}).get(lines[owner[state + 1]], np.inf) for state in before]) if can_mumble else None
    if can_mumble:
        # The edges of a phrase are soft, so only what lies well outside of it counts as silence.
        quiet = np.convolve(singing, np.ones(21), mode="same") == 0
        in_silence = np.where(tokens != BLANK, SILENT_LETTER, np.where(waiting > 0, SILENT_PAUSE * FRAME, 0))
        recent = round(BREATH / FRAME)
        halfway = np.convolve(singing, np.ones(recent), mode="full")[: len(singing)] >= recent

    best = np.where(owner == -1, letter_scores[0, BLANK], -np.inf)
    if from_start:
        best[pauses] -= pause_cost
    came_from = np.zeros((len(scores), size + len(before)), np.int16 if size + len(before) < 32000 else np.int32)
    itself = np.arange(size)
    for frame in range(1, len(scores)):
        step = np.concatenate([[-np.inf], best[:-1]])
        skip = np.where(can_skip, np.concatenate([[-np.inf, -np.inf], best[:-2]]), -np.inf)
        options = np.stack([best, step, skip])
        origin = itself - options.argmax(axis=0)
        previous, best = best, options.max(axis=0)

        if can_mumble:
            ends = mumbled > best[after]
            best[after] = np.where(ends, mumbled, best[after])
            origin[after] = np.where(ends, size + np.arange(len(after)), origin[after])
            begin = previous[before] - MUMBLE_COST - (halfway_cost if halfway[frame - 1] else 0)
            if line_centre is not None:
                away = np.abs(frame - line_centre)
                begin = np.where(away > slack, -np.inf, begin - MUMBLE_AWAY * FRAME * away)
            begins = begin > mumbled
            came_from[frame, size:] = np.where(begins, before, size + np.arange(len(before)))
            mumbled = np.maximum(begin, mumbled) + letter_scores[frame, BLANK]
            mumbled += np.where(frame > late, -MUMBLE_LATE, MUMBLE_GAIN) if singing[frame] else -MUMBLE_SILENCE

        at_pause = best[pauses] + pause_cost
        furthest = np.maximum.accumulate(at_pause)
        source = np.maximum.accumulate(np.where(at_pause == furthest, np.arange(len(pauses)), 0))
        best[pauses] = furthest - pause_cost
        origin[pauses] = origin[pauses[source]]
        came_from[frame, :size] = origin

        best += letter_scores[frame, tokens] - waiting
        if can_mumble and quiet[frame]:
            best -= in_silence
        if can_mumble and singing[frame]:
            best[edges] -= UNEXPLAINED
        if centre is not None:
            away = np.abs(frame - centre)
            best -= np.where(starts_word, AWAY_COST * FRAME * away, 0)
            best[(owner >= 0) & (away > slack)] = -np.inf

    state = int(best.argmax())
    if can_mumble and mumbled.max() > best[state]:
        state = size + int(mumbled.argmax())
    seen: dict[int, list] = {}
    not_understood: dict[int, tuple[int, int]] = {}
    for frame in range(len(scores) - 1, -1, -1):
        if state >= size:
            line = lines[owner[before[state - size] + 1]]
            not_understood[line] = (frame, not_understood.get(line, (0, frame))[1])
        elif tokens[state] != BLANK:
            seen.setdefault(int(owner[state]), []).append((frame, letter_scores[frame, tokens[state]]))
        state = int(came_from[frame, state])
    return [
        (seen[n][-1][0], seen[n][0][0], float(np.mean([score for _frame, score in seen[n]]))) if n in seen else None
        for n in range(len(words))
    ], not_understood


def spread(line: int, spelled: list[list[int]], begin: float, end: float) -> dict[tuple, tuple]:
    """Divides a stretch of singing over the words of a line that was not understood."""
    result, at = {}, begin
    per_letter = (end - begin) / max(1, sum(map(len, spelled)))
    for index, word in enumerate(spelled):
        if word:
            result[line, index] = (at, at + len(word) * per_letter, WORST_LETTER)
            at += len(word) * per_letter
    return result


def find_words(scores: np.ndarray, begin: float, lines: list[dict], shift: float, slack: float, singing=None) -> dict[tuple, tuple | None]:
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
    next_due = {number: (after["time"] + shift - begin) / FRAME for number, after in enumerate(lines[1:])}
    heard, mumbled = match(
        scores, words, expected, slack=slack / FRAME, lines=[number for number, _index in keys], singing=singing, next_due=next_due
    )
    result = {
        key: found and (begin + found[0] * FRAME, begin + (found[1] + 1) * FRAME, found[2]) for key, found in zip(keys, heard)
    }
    for number, (first, last) in mumbled.items():
        if first < 5 or last > len(scores) - 20:
            continue  # cut off: how long this line is sung is not known yet
        spelled = [letters(word) for word in lines[number]["text"].split()]
        result |= spread(number, spelled, begin + first * FRAME, begin + (last + 1) * FRAME)
    return result


def median_shift(found: dict[tuple, tuple], lines: list[dict], recent: int | None = None) -> float | None:
    """How much later than their own times the lines are sung, from the lines whose first word was heard."""
    begun = sorted(line for line, word in found if word == 0)
    begun = begun[-recent:] if recent else begun
    if len(begun) < 3:
        return None
    return round(statistics.median(found[line, 0][0] - lines[line]["time"] for line in begun), 2)


def match_song(scores: np.ndarray, lines: list[dict], shift: float, singing: np.ndarray | None = None) -> tuple[dict[tuple, tuple], float]:
    """Matches a whole song at once. Looks again when the lyrics turn out to be off by more than was thought."""
    scores = scores.astype(float)
    for _attempt in range(2):
        found = {k: v for k, v in find_words(scores, 0.0, lines, shift, SLACK, singing).items() if v}
        better = median_shift(found, lines)
        if better is None or abs(better - shift) < 0.3:
            break
        shift = better
    return found, shift if better is None else better


def is_guess(words: dict[int, list[float]]) -> bool:
    """Whether the words of this line were not understood, but spread over the singing: then they connect without any gap."""
    order = sorted(words)
    return all(abs(words[a][1] - words[b][0]) < 0.03 for a, b in zip(order, order[1:]))


def is_tangled(words: dict[int, list[float]]) -> bool:
    """Whether the words of a line from FuseAlign run through each other. It did not understand that line: measured on songs timed by
    people, only 24% of such words are in the right place, and 98% of the others.
    """
    order = [words[n] for n in sorted(words)]
    through = sum(end - begin > 0.5 for (_, end), (begin, _) in zip(order, order[1:]))
    return through >= max(1, len(order) / 3)


def is_exclamation(text: str) -> bool:
    """Whether a line only has sounds such as "oh, oh" or "la la la"."""
    words = re.findall(r"[^\W\d_]+", text)
    return bool(words) and all(EXCLAMATION.fullmatch(word) for word in words)


def misplaced(words: dict[int, dict[int, list[float]]], placed: set[int], lines: list[dict]) -> set[int]:
    """The lines that FuseAlign put in the wrong place, going by the times of the lyrics and the lines around them.

    Exclamations sound alike, so it takes one for another: of 46, 5 were more than 2 seconds off, and of 1208 other lines 21. For
    those others the time in the lyrics can also be what is wrong, so they only have to be in the right order.
    """
    placed = sorted(n for n in placed if words.get(n) and n < len(lines))
    starts = {n: min(words[n].values())[0] for n in placed}
    late = {n: starts[n] - lines[n]["time"] for n in placed}

    def off(n: int) -> float | None:
        around = [late[m] for m in placed if m != n and abs(m - n) <= NEARBY]
        return abs(late[n] - float(np.median(around))) if len(around) >= 3 else None

    distance = {n: off(n) for n in placed}
    wrong = {n for n in placed if is_exclamation(lines[n]["text"]) and (distance[n] or 0) > EXCLAMATION_OFF}
    left = [n for n in placed if n not in wrong]
    for a, b in zip(left, left[1:]):
        if starts[a] >= starts[b] and distance[a] is not None and distance[b] is not None:
            wrong.add(max(a, b, key=distance.get))
    return wrong


def tidy(words: dict[int, list[float]], text: str, next_line: float | None = None) -> dict[int, list[float]]:
    """The words of one line within what can really be sung, so the text never waits for a line that is long over.

    An instrument in the vocals can stretch a line over a part without singing. next_line: when the next one is due.
    """
    sizes = [len(letters(word)) for word in text.split()]
    order = sorted(words)
    if not order:
        return {}

    begin, end = words[order[0]][0], words[order[-1]][1]
    if is_guess(words):  # its words were spread evenly, so they can also be spread over less
        longest = LONGEST_LINE[0] + LONGEST_LINE[1] * sum(sizes)
        if next_line is not None and next_line - begin > 1:
            longest = min(longest, next_line - begin)
        scale = min(1.0, longest / max(end - begin, 0.01))
        return {w: [round(begin + (t - begin) * scale, 2) for t in words[w]] for w in order}

    groups: list[dict[int, list[float]]] = []
    previous = -np.inf
    for word in order:
        start, end = words[word]
        end = min(end, round(start + LONGEST_WORD[0] + LONGEST_WORD[1] * sizes[word], 2))
        if start - previous > LONGEST_GAP:  # a word far from the rest matched something else that was sung
            groups.append({})
        groups[-1][word] = [start, end]
        previous = end
    return max(groups, key=len)


def sung_frames(loudness: np.ndarray) -> np.ndarray:
    """Per frame whether there is singing. loudness: of the vocals, 0 is unknown."""
    if not (loudness > 0).any():
        return np.zeros(len(loudness), bool)
    level = np.convolve(np.pad(np.log10(loudness + 1e-5), 2, mode="edge"), np.ones(5) / 5, mode="valid")
    return level > max(np.quantile(level[loudness > 0], 0.9), LOUD_AT_LEAST) - QUIET


def phrases(loudness: np.ndarray) -> list[tuple[float, float]]:
    """Start and end of every stretch of singing, split where the singer breathes."""
    edges = np.flatnonzero(np.diff(np.concatenate([[0], sung_frames(loudness).astype(int), [0]])))
    result: list[list[float]] = []
    for start, end in zip(edges[::2] * FRAME, edges[1::2] * FRAME):
        if result and start - result[-1][1] < BREATH:
            result[-1][1] = end
        else:
            result.append([start, end])
    return [(round(float(start), 2), round(float(end), 2)) for start, end in result if end - start > 0.2]


def time_lyrics(
    scores: np.ndarray, lines: list[dict], from_start: bool, singing: np.ndarray | None = None
) -> tuple[dict[tuple, tuple], list[float | None]]:
    """Gives times to lyrics that have none. Returns the words with their times and a start for each line.

    Lines after the last one that was heard get None: guessing there would make the text run ahead of the singer.
    """
    spelled = [[letters(word) for word in line["text"].split()] for line in lines]
    keys = [(n, i) for n, line in enumerate(spelled) for i, word in enumerate(line) if word]
    result, mumbled = match(
        scores.astype(float), [spelled[n][i] for n, i in keys], expected=None, from_start=from_start,
        lines=[n for n, _i in keys], singing=singing,
    )
    found = {key: (t[0] * FRAME, (t[1] + 1) * FRAME, t[2]) for key, t in zip(keys, result) if t}
    for number, (first, last) in mumbled.items():
        found |= spread(number, spelled[number], first * FRAME, (last + 1) * FRAME)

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
            starts[number] = starts[left] + share * (starts[right] - starts[left])
    if known:
        for number in range(known[0] - 1, -1, -1):
            starts[number] = max(0.0, starts[number + 1] - 3)
    return found, [start if start is None else round(start, 2) for start in starts]
