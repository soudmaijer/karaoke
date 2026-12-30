"""Asks before taking over the music of Spotify, because Spotify itself goes silent then."""

import subprocess
import threading

ANSWER_TIME = 5  # seconds for Spotify to say whether it plays
LOOK_EVERY = 1  # seconds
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

    def __init__(self, is_playing=is_playing, look_every: float = LOOK_EVERY):
        self._playing = False
        self._answered = threading.Event()
        self._asking = threading.Event()
        self._asking.set()
        threading.Thread(target=self._look, args=(is_playing, look_every), daemon=True).start()

    @property
    def open(self) -> bool:
        """Whether the screen has to ask it."""
        return self._playing and not self._answered.is_set()

    @property
    def answered(self) -> bool:
        return self._answered.is_set()

    def _look(self, is_playing, look_every: float):
        while True:
            self._asking.wait()
            self._playing = is_playing()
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
