"""Follows what Spotify plays and links it to the captured audio, so lyrics can match the delayed sound."""

import json
import subprocess
import threading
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
      const before = Date.now();
      const position = spotify.playerPosition();
      const after = Date.now();
      sample = { at: (before + after) / 2000, position, playing: spotify.playerState() === 'playing',
        track: { id: track.id(), title: track.name(), artist: track.artist(), album: track.album(),
                 duration: track.duration() / 1000 } };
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


def follow(timeline: Timeline, capture_second, on_track) -> subprocess.Popen:
    """Fills the timeline in the background. capture_second converts a clock time to a second of captured audio."""
    process = subprocess.Popen(
        ["osascript", "-l", "JavaScript", "-e", POLL_SCRIPT], stdout=subprocess.PIPE, text=True
    )

    def read():
        current = None
        for line in process.stdout:
            data = json.loads(line)
            if "error" in data:
                print(f"\nSpotify uitlezen mislukt: {data['error']}")
                continue
            second = capture_second(data["at"])
            if second is None:
                continue
            track = Track(**data["track"])
            timeline.add(Sample(second=second, position=data["position"], playing=data["playing"], track=track))
            if track.id != current:
                current = track.id
                on_track(track)

    threading.Thread(target=read, daemon=True).start()
    return process
