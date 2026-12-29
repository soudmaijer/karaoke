"""Works out a song once more after it was heard completely, with a model that needs the whole song.

The live model decides during the song and misses words. This one places all of them, but only looking back.
"""

import json
import queue
import statistics
import subprocess
import threading
from typing import NamedTuple

import numpy as np

from karaoke.lyrics.matching import is_guess, letters
from karaoke.lyrics.songbook import HEARD, SongBook
from karaoke.places import REFINER, refiner_environment
from karaoke.spotify.timeline import Track

COMMAND = ["nice", "-n", "10", "uv", "run", "--quiet", "--frozen", "--project", str(REFINER), "python", str(REFINER / "align.py")]
TIMEOUT = 1800  # seconds: the first time it also downloads the model
LATE_START = 3  # seconds of the song that may be missing at the start
JUMP = 0.3  # seconds: a larger difference means that someone moved to another place in the song
CLOSE = 0.5  # seconds between the two models that still counts as agreeing
AGREEMENT = 0.7  # part of the words both models heard that has to agree
ENOUGH = 10  # words both models heard, to be able to compare them

Words = dict[int, dict[int, list[float]]]  # {line: {word: [start, end]}}


class Song(NamedTuple):
    track_id: str
    begin: float  # position in the song of the first sound
    rate: int
    sound: np.ndarray  # stereo


class SongRecorder:
    """Keeps the sound of the current song in memory, and hands it over once the song was heard completely."""

    def __init__(self, rate: int, is_wanted, on_complete):
        self._rate, self._is_wanted, self._on_complete = rate, is_wanted, on_complete
        self._track: Track | None = None
        self._start_again()

    def add(self, track: Track, end: float, sound: np.ndarray):
        """end: position in the song at the end of this sound."""
        if self._track is None or self._track.id != track.id:
            self.finish()
            self._track, self._done = track, not self._is_wanted(track.id)
            self._start_again()
        if self._done:
            return
        length = len(sound) / self._rate
        if self._parts and abs(end - length - self._begin() - self._length) > JUMP:
            self._start_again()
        self._begins.append(end - length - self._length)
        self._parts.append(sound)
        self._length += length
        if end >= track.duration - 1:
            self.finish()

    def finish(self):
        """The song is over, or the music stopped."""
        if self._track is None or self._done or not self._parts:
            return
        if self._begin() <= LATE_START and self._length >= HEARD * self._track.duration:
            self._done = True
            self._on_complete(Song(self._track.id, self._begin(), self._rate, np.concatenate(self._parts)))
            self._start_again()

    def _begin(self) -> float:
        return statistics.median(self._begins)  # the position Spotify gives is not exact

    def _start_again(self):
        self._parts, self._begins, self._length = [], [], 0.0


class Refiner:
    """Works out complete songs one by one in the background, in a process of its own."""

    def __init__(self, songs: SongBook, align=None):
        self._songs = songs
        self._align = align or self._run
        self._waiting: queue.Queue[Song | None] = queue.Queue()
        self._busy: set[str] = set()
        self._process: subprocess.Popen | None = None
        self._closed = False
        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()

    def is_wanted(self, track_id: str) -> bool:
        return not self._songs.is_finished(track_id) and track_id not in self._busy

    def is_busy(self, track_id: str) -> bool:
        return track_id in self._busy

    def add(self, song: Song):
        self._busy.add(song.track_id)
        self._waiting.put(song)

    def close(self):
        self._closed = True
        self._waiting.put(None)
        if self._process and self._process.poll() is None:
            self._process.terminate()

    def _work(self):
        while (song := self._waiting.get()) and not self._closed:
            try:
                self._refine(song)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                if not self._closed:  # not remembered, so the next time the song is heard it is tried again
                    print(f"\nNummer verfijnen mislukt: {error}")
            finally:
                self._busy.discard(song.track_id)
            del song  # the sound of a song is large

    def _refine(self, song: Song):
        lines = self._songs.get(song.track_id).get("lines", [])
        numbers = [number for number, line in enumerate(lines) if letters(line["text"])]
        if not numbers:
            return
        answer = self._align(song, [lines[number]["text"] for number in numbers])
        if len(answer) != len(numbers):
            raise ValueError(f"{len(answer)} lines instead of {len(numbers)}")
        words: Words = {}
        for number, heard in zip(numbers, answer):
            if placed := place_words(lines[number]["text"], heard, song.begin):
                words[number] = placed
        known = self._songs.get(song.track_id)
        if agrees(words, known.get("words", {}), known.get("sung", []), placed=self._songs.aligned(song.track_id)):
            self._songs.refine(song.track_id, words)
        else:
            print("\nNummer verfijnen: het resultaat past niet bij wat er gehoord is")
            self._songs.reject(song.track_id, words)

    def _run(self, song: Song, lines: list[str]) -> list:
        self._process = subprocess.Popen(COMMAND, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         env=refiner_environment())
        request = json.dumps({"rate": song.rate, "lines": lines}).encode() + b"\n"
        try:
            answer, errors = self._process.communicate(request + song.sound.astype(np.float32).tobytes(), timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            self._process.kill()
            raise
        if self._process.returncode:
            raise OSError((errors.decode(errors="replace").strip().splitlines() or ["onbekende fout"])[-1])
        return json.loads(answer)


def place_words(text: str, heard: list[list], begin: float) -> dict[int, list[float]]:
    """Gives the words of a line their times. The model may split words differently, so this compares letters."""
    owner = [number for number, word in enumerate(text.split()) for _character in range(size_of(word))]
    result: dict[int, list[float]] = {}
    position = 0
    for word, start, end in heard:
        size = size_of(word)
        for number in dict.fromkeys(owner[position : position + size]):
            first = result.get(number, [start + begin])[0]
            result[number] = [round(first, 2), round(end + begin, 2)]
        position += size
    return result


def size_of(word: str) -> int:
    return sum(character.isalnum() for character in word)


def agrees(words: Words, known: Words, sung: list[list[float]], placed: set[int] = frozenset()) -> bool:
    """Whether the result fits the words that were understood live. When those are too few: whether it is sung where it says.

    placed: the lines from FuseAlign, whose words may connect without being a guess.
    """
    both = [abs(words[line][word][0] - times[0]) for line, heard in known.items() if line in placed or not is_guess(heard)
            for word, times in heard.items() if word in words.get(line, {})]
    if len(both) >= ENOUGH:
        return sum(difference <= CLOSE for difference in both) >= AGREEMENT * len(both)
    starts = [times[0] for line in words.values() for times in line.values()]
    singing = sum(any(begin - CLOSE <= start <= end + CLOSE for begin, end in sung) for start in starts)
    return bool(starts) and singing >= AGREEMENT * len(starts)
