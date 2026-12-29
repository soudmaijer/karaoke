"""Plays a playlist in silence before the party, so every song in it is known when it is sung."""

import subprocess
import threading
import time

from karaoke.lyrics.lrclib import LyricsStore
from karaoke.lyrics.songbook import SongBook
from karaoke.spotify.timeline import Sample, Track

SEEN_AGAIN = 3  # songs in a row that were already played: the list has started over
NEAR_END = 5  # seconds
WORKING_OUT = 20  # seconds after a song in which its last words are still being worked out


def tell_spotify(*commands: str):
    """In the background, because Spotify may take a while to answer."""
    script = "\n".join(['tell application id "com.spotify.client"', *commands, "end tell"])

    def run():
        done = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        if done.returncode:
            print(f"\nSpotify bedienen mislukt: {done.stderr.strip()}")

    threading.Thread(target=run, daemon=True).start()


class Preparation:
    """mode: "off", "running", or "done" while the result is on the screen."""

    def __init__(self, songs: SongBook, store: LyricsStore, tell=tell_spotify, clock=time.time,
                 is_refining=lambda track_id: False):
        self._songs, self._store, self._tell, self._clock = songs, store, tell, clock
        self._is_refining = is_refining
        self.mode = "off"
        self._tracks: dict[str, Track] = {}
        self._skipped: set[str] = set()  # there was nothing to learn
        self._left_at: dict[str, float] = {}
        self._last: Sample | None = None
        self._asked_next = False
        self._seen_in_a_row = 0

    @property
    def running(self) -> bool:
        return self.mode == "running"

    def start(self):
        self._tracks, self._skipped, self._left_at = {}, set(), {}
        self._last, self._asked_next, self._seen_in_a_row = None, False, 0
        self.mode = "running"
        self._tell("set player position to 0", "play")

    def stop(self):
        if self.running:
            self.mode = "done"
            self._tell("pause")
            if self._last:
                self._left_at.setdefault(self._last.track.id, self._clock())

    def dismiss(self):
        if self.mode == "done":
            self.mode = "off"

    def follow(self, sample: Sample):
        last, self._last = self._last, sample
        if self.mode == "done" and last and not last.playing and sample.playing:
            self.mode = "off"  # someone starts to sing
        if not self.running:
            return

        track = sample.track
        if last is None or last.track.id != track.id:
            self._begin(track, last)
        elif last.playing and last.position > track.duration - NEAR_END and sample.position < NEAR_END and sample.playing:
            self._next()  # Spotify repeats this one song
        elif last.playing and not sample.playing and (
            self._asked_next or last.position > track.duration - NEAR_END or sample.position < 1
        ):
            self.stop()  # the end of the list
        if self.running and not self._asked_next and sample.playing and self._nothing_to_learn(track):
            self._skipped.add(track.id)
            self._next()

    def as_dict(self) -> dict:
        current = self._last.track.id if self.running and self._last else None
        songs = [
            {"title": track.title, "artist": track.artist, "status": self._status(track, track.id == current)}
            for track in list(self._tracks.values())
        ]
        progress = min(1.0, self._last.position / max(self._last.track.duration, 1)) if current else None
        return {"mode": self.mode, "songs": songs, "progress": progress,
                "playing": bool(self._last and self._last.playing)}

    def _begin(self, track: Track, last: Sample | None):
        self._asked_next = False
        if last:
            self._left_at.setdefault(last.track.id, self._clock())
        if track.id not in self._tracks:
            self._seen_in_a_row = 0
            self._tracks[track.id] = track
            return
        self._seen_in_a_row += 1
        if self._seen_in_a_row >= min(SEEN_AGAIN, len(self._tracks)):
            self.stop()
        else:
            self._next()

    def _next(self):
        self._asked_next = True
        self._tell("next track")

    def _nothing_to_learn(self, track: Track) -> bool:
        return self._store.get(track.id)["status"] == "missing" or (
            track.id not in self._left_at and "refined" in self._songs.get(track.id)
        )

    def _status(self, track: Track, current: bool) -> str:
        if self._store.get(track.id)["status"] == "missing":
            return "missing"
        if track.id in self._skipped:
            return "known"
        if current:
            return "learning"
        if self._is_refining(track.id) or self._clock() - self._left_at.get(track.id, 0) < WORKING_OUT:
            return "working"
        if self._songs.is_refined(track.id):
            return "learned"
        if not self._songs.is_heard(track.id, track.duration):
            return "partial"
        return "learned" if self._songs.is_known(track.id) else "unclear"
