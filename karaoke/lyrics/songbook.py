"""Remembers what was learned about each song: its lyrics and when every word is sung. No audio."""

import json
import os
import re
import threading
import unicodedata
from pathlib import Path
from urllib.parse import quote

from karaoke.lyrics.matching import FRAME, is_tangled, misplaced

HEARD = 0.9  # part of a song
CHECK = 2  # raise this when `agrees` changes: songs that did not pass an earlier check then get another chance
PLACED = 0.8  # part of the lines that FuseAlign must have placed; it does not find all of them
MOVED = 3.0  # seconds a line may differ from the live model, for lyrics without times


def without_misplaced(song: dict, words: dict, aligned: set[int]) -> tuple[dict, set[int]]:
    """Without the lines that FuseAlign put in the wrong place. The screen then uses the time of the lyrics."""
    wrong = misplaced(words, aligned, song.get("lines", [])) if song.get("timed", True) else set()
    return {n: line for n, line in words.items() if n not in wrong}, aligned - wrong


def is_sung(text: str) -> bool:
    """Not when a line only has signs, such as ♪ or "...": that is a break."""
    return any(sign.isalnum() for sign in text)


def plain_title(title: str) -> str:
    """Without additions such as "- Remastered 2011" and "(Live)"."""
    return re.split(r" - | \(", title)[0]


def is_title_line(text: str, title: str, artist: str) -> bool:
    """A line such as "Nirvana - Smells Like Teen Spirit". The title alone may well be sung."""
    line, title, artist = (_signs(part) for part in (text, plain_title(title), artist))
    return bool(title and artist) and line in (artist + title, title + artist)


def _signs(text: str) -> str:
    return "".join(sign for sign in unicodedata.normalize("NFD", text.lower()) if sign.isalnum())


class SongBook:
    def __init__(self, folder: Path):
        self._folder = folder
        self._folder.mkdir(exist_ok=True)
        self._songs: dict[str, dict] = {}
        self._lock = threading.RLock()

    def get(self, track_id: str) -> dict:
        """The song's lines, shift and words, as far as known. words: {line: {word: [start, end]}}"""
        if track_id not in self._songs:
            self._songs[track_id] = self._read(track_id)
        return self._songs[track_id]

    def update(self, track_id: str, **changes):
        with self._lock:
            self._songs[track_id] = {**self.get(track_id), **changes}
            path = self._path(track_id)
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(self._songs[track_id], ensure_ascii=False))
            os.replace(temporary, path)  # all or nothing, so a crash cannot leave half a file

    def is_refined(self, track_id: str) -> bool:
        """Whether every word got its time from the whole song, which is better than what is heard live."""
        return self.get(track_id).get("refined", False)

    def is_finished(self, track_id: str) -> bool:
        """Whether the complete song was worked out, also when the result did not pass the check."""
        return self.is_refined(track_id) or self.get(track_id).get("rejected") == CHECK

    def reject(self, track_id: str, words: dict[int, dict[int, list[float]]]):
        """These times do not fit what was heard live. They are only kept to find out why."""
        self.update(track_id, rejected=CHECK, proposed=words)

    def refine(self, track_id: str, words: dict[int, dict[int, list[float]]]):
        """The final times. Lines that FuseAlign placed stay. Lyrics without times of their own get them from the words."""
        with self._lock:
            song = self.get(track_id)
            words = words | {line: song["words"][line] for line in self.aligned(track_id)}
            changes = {"words": words, "refined": True}
            if not song.get("timed", True):
                lines, time = [], 0.0
                for number, line in enumerate(song["lines"]):
                    time = max(time, min(t[0] for t in words[number].values()) if words.get(number) else time)
                    lines.append({**line, "time": time})
                changes |= {"lines": lines, "timed": True, "shift": 0.0}
            self.update(track_id, **changes)

    def is_placed(self, track_id: str) -> bool:
        """Whether FuseAlign has nothing left to do for a refined song. Those of before 0.1.6 only have times from HyperSync."""
        return self.is_refined(track_id) and len(self.aligned(track_id)) >= PLACED * len(self.get(track_id)["words"])

    def update_live(self, track_id: str, **changes):
        """What was worked out from the live model, unless there is something better by now."""
        with self._lock:
            if not self.is_refined(track_id):
                self.update(track_id, **changes)

    def learn(self, track_id: str, found: dict[tuple, tuple], heard_lines: set[int], shift: float):
        """Adds the words of the lines that were heard, unless an earlier time gave more words for that line."""
        words = dict(self.get(track_id).get("words", {}))
        for line in heard_lines:
            fresh = {word: [round(t[0], 2), round(t[1], 2)] for (number, word), t in sorted(found.items()) if number == line}
            if line not in self.aligned(track_id) and fresh and len(fresh) >= len(words.get(line, {})):
                words[line] = fresh
        self.update_live(track_id, words=words, shift=shift)

    def align(self, track_id: str, words: dict[int, dict[int, list[float]]]):
        """Adds lines that FuseAlign placed. They go before what the live model finds."""
        with self._lock:
            song = self.get(track_id)
            words, aligned = without_misplaced(song, song.get("words", {}) | words, self.aligned(track_id) | set(words))
            self.update(track_id, words=words, aligned=sorted(aligned))

    def keep_aligned(self, track_id: str, words: dict, starts: list[float | None]) -> tuple[dict, list[float | None]]:
        """For lyrics without times: puts the lines from FuseAlign in what the live model found.

        When the live model has moved a line, FuseAlign had looked in the wrong place, so that line is dropped. A line that the
        live model did not hear only has a guessed start, so that one just has to stay between the lines around it.
        """
        with self._lock:
            known = self.get(track_id).get("words", {})
            words, starts, kept = dict(words), list(starts), []
            heard = set(words)
            for line in sorted(self.aligned(track_id)):
                begin = min(known[line].values())[0]
                if line in heard:
                    fits = abs(begin - starts[line]) <= MOVED
                else:
                    before = [starts[n] for n in heard if n < line]
                    after = [starts[n] for n in heard if n > line]
                    fits = max(before, default=0) <= begin <= min(after, default=begin)
                if not fits:
                    continue
                words[line], starts[line] = known[line], begin
                kept.append(line)
            self.update_live(track_id, aligned=kept)
            return words, starts

    def aligned(self, track_id: str) -> set[int]:
        return set(self.get(track_id).get("aligned", []))

    def is_known(self, track_id: str) -> bool:
        """Whether most of the song was worked out before, so it can start without listening far ahead."""
        song = self.get(track_id)
        sung = [number for number, line in enumerate(song.get("lines", [])) if line["text"]]
        return bool(sung) and sum(number in song.get("words", {}) for number in sung) >= 0.6 * len(sung)

    def is_heard(self, track_id: str, duration: float) -> bool:
        """Whether the song was once heard from start to end, so listening again teaches nothing new."""
        return self.get(track_id).get("heard", 0) * FRAME >= HEARD * duration

    def recording(self, track_id: str) -> Path:
        return self._path(track_id).with_suffix(".npz")

    def _path(self, track_id: str) -> Path:
        return self._folder / f"{quote(track_id, safe='')[:200]}.json"

    def _read(self, track_id: str) -> dict:
        try:
            song = json.loads(self._path(track_id).read_text())
            words = {int(n): {int(w): t for w, t in line.items()} for n, line in song.get("words", {}).items()}
            # Earlier versions took a note in the lyrics for a word.
            lines = song.get("lines", [])
            breaks = {n for n, line in enumerate(lines) if not is_sung(line["text"])}
            # And they took a title above the lyrics for something to sing.
            if lines and is_title_line(lines[0]["text"], song.get("title", ""), song.get("artist", "")):
                breaks.add(0)
            for n in breaks:
                song["lines"][n]["text"] = ""
            words = {n: line for n, line in words.items() if n not in breaks}
            # Earlier versions kept lines that FuseAlign had not understood or had put in the wrong place.
            aligned = set(song.get("aligned", [])) - breaks
            tangled = {n for n in aligned if is_tangled(words.get(n, {}))}
            words = {n: line for n, line in words.items() if n not in tangled}
            if "aligned" in song:
                words, aligned = without_misplaced(song, words, aligned - tangled)
                song["aligned"] = sorted(aligned)
            return {**song, "words": words}
        except (OSError, ValueError, AttributeError):
            return {}  # not there yet, or damaged: learn it again
