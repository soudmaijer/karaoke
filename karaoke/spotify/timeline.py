"""Follows what Spotify plays and links it to the captured audio, so lyrics can match the delayed sound."""

import json
import subprocess
import threading
import time
from bisect import bisect_right
from dataclasses import dataclass

# One long-running script: starting osascript for every poll would make the timestamps inaccurate.
POLL_SCRIPT = """
ObjC.import('Foundation');
const spotify = Application('Spotify');
const out = $.NSFileHandle.fileHandleWithStandardOutput;
while (true) {
  let sample = null;
  try {
    if (spotify.running() && spotify.playerState() !== 'stopped') {
      const track = spotify.currentTrack;
      const id = track.id();
      const before = Date.now();
      const position = spotify.playerPosition();
      const after = Date.now();
      sample = { at: (before + after) / 2000, position, playing: spotify.playerState() === 'playing', volume: spotify.soundVolume(),
        track: { id, title: track.name(), artist: track.artist(), album: track.album(),
                 duration: track.duration() / 1000 } };
      if (track.id() !== id) sample = null; // the next song began halfway: this mixes the two
    }
  } catch (error) { sample = { error: String(error) }; }
  if (sample) out.writeData($(JSON.stringify(sample) + '\\n').dataUsingEncoding($.NSUTF8StringEncoding));
  delay(0.2);
}
"""


@dataclass(frozen=True)
class Track:
    id: str
    title: str
    artist: str
    album: str
    duration: float


@dataclass(frozen=True)
class Sample:
    second: float  # second in the captured audio
    position: float  # position in the track at that moment
    playing: bool
    track: Track
    volume: int = 100  # of Spotify itself, in percent


class Timeline:
    """Answers: which track and position belong to this second of captured audio?"""

    def __init__(self):
        self._samples: list[Sample] = []
        self._lock = threading.Lock()

    def add(self, sample: Sample):
        with self._lock:
            self._samples.append(sample)
            if len(self._samples) > 1000:  # minutes of history, far more than the delay
                del self._samples[:500]

    def at(self, second: float) -> tuple[Track, float, bool] | None:
        with self._lock:
            index = bisect_right(self._samples, second, key=lambda sample: sample.second) - 1
            if index < 0:
                return None
            sample = self._samples[index]
        elapsed = second - sample.second if sample.playing else 0
        return sample.track, sample.position + elapsed, sample.playing


class Follower:
    """Fills the timeline in the background. capture_second converts a clock time to a second of captured audio."""

    def __init__(self, timeline: Timeline, capture_second, on_track, on_sample=lambda sample: None):
        self._timeline = timeline
        self._capture_second = capture_second
        self._on_track = on_track
        self._on_sample = on_sample
        self._process = None
        self._closed = False
        threading.Thread(target=self._keep_reading, daemon=True).start()

    def close(self):
        self._closed = True
        if self._process:
            self._process.terminate()
            self._process.wait()

    def _keep_reading(self):
        while not self._closed:
            self._process = subprocess.Popen(
                ["osascript", "-l", "JavaScript", "-e", POLL_SCRIPT], stdout=subprocess.PIPE, text=True
            )
            self._read(self._process.stdout)
            if not self._closed:
                time.sleep(2)

    def _read(self, stream):
        current = problem = None
        for line in stream:
            data = json.loads(line)
            if data.get("error") != problem:
                problem = data.get("error")
                if problem:
                    print(f"\nSpotify uitlezen mislukt: {problem}")
            second = None if problem else self._capture_second(data["at"])
            if second is None:
                continue
            track = Track(**data["track"])
            sample = Sample(second=second, position=data["position"], playing=data["playing"], track=track, volume=data["volume"])
            self._timeline.add(sample)
            self._on_sample(sample)
            if track.id != current:
                current = track.id
                self._on_track(track)
