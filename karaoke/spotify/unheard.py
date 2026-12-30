"""Notices that Spotify plays but its sound does not pass this Mac, so the app cannot remove the vocals.

Spotify does not tell on which device it plays. But a song that plays in complete silence is not played here.
"""

from karaoke.spotify.timeline import Sample

PATIENCE = 8  # seconds: longer than the silence between two songs


class Unheard:
    def __init__(self):
        self.reason = None  # "muted" or "elsewhere"
        self._waiting_since = None  # clock time from which sound was expected

    def follow(self, sample: Sample, last_sound: float | None, connected: bool, now: float):
        """last_sound: clock time at which the app last heard something of Spotify."""
        if not (sample.playing and connected):
            self.reason = self._waiting_since = None
            return
        self._waiting_since = max(self._waiting_since or now, last_sound or 0)
        if now - self._waiting_since < PATIENCE:
            self.reason = None
        else:
            self.reason = "muted" if sample.volume == 0 else "elsewhere"
