"""Asks before taking over the music of Spotify, because Spotify itself goes silent then.

When Spotify plays on another device there is nothing to take over, so then it does not ask."""

import subprocess
import threading
from functools import partial

from karaoke.sound.outputs import CoreAudio

ANSWER_TIME = 5  # seconds for Spotify to say whether it plays
LOOK_EVERY = 1  # seconds
SURE = 2  # times in a row without sound on this Mac: a song needs a moment to start
ASK_SPOTIFY = """
if application id "com.spotify.client" is not running then return "no"
tell application id "com.spotify.client" to if player state is playing then return "yes"
return "no"
"""


def is_playing() -> bool:
    """True as well when Spotify does not say so: rather one question too many than music that suddenly stops."""
    try:
        done = subprocess.run(["osascript", "-e", ASK_SPOTIFY], capture_output=True, text=True, timeout=ANSWER_TIME)
    except subprocess.TimeoutExpired:
        return True  # macOS may be asking for permission to control Spotify
    return done.stdout.strip() != "no"


class Question:
    """Asked as soon as Spotify plays, also when that only starts later. One yes counts until someone stops the karaoke."""

    def __init__(self, is_playing=is_playing, is_heard=None, look_every: float = LOOK_EVERY):
        """is_heard: whether the sound of Spotify comes out of this Mac."""
        self._playing = False
        self._unheard = 0  # times in a row
        self._answered = threading.Event()
        self._asking = threading.Event()
        self._asking.set()
        threading.Thread(target=self._look, args=(is_playing, is_heard or partial(CoreAudio().is_heard, "com.spotify.client"), look_every), daemon=True).start()

    @property
    def open(self) -> bool:
        """Whether the screen has to ask it."""
        return self._playing and not self._unheard and not self._answered.is_set()

    @property
    def elsewhere(self) -> bool:
        """Whether Spotify plays on another device."""
        return self._unheard >= SURE and not self._answered.is_set()

    @property
    def answered(self) -> bool:
        return self._answered.is_set()

    def _look(self, is_playing, is_heard, look_every: float):
        while True:
            self._asking.wait()
            playing = is_playing()
            self._unheard = self._unheard + 1 if playing and not is_heard() else 0
            self._playing = playing
            self._answered.wait(look_every)

    def answer(self):
        """Someone wants to sing."""
        self._asking.clear()
        self._answered.set()

    def ask_again(self):
        self._answered.clear()
        self._asking.set()

    def wait(self):
        """Until Spotify may be taken over."""
        self._answered.wait()
