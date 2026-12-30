"""Asks before taking over music that is already playing, because Spotify itself goes silent then."""

import subprocess
import threading

ANSWER_TIME = 5  # seconds for Spotify to say whether it plays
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
    def __init__(self, is_playing=is_playing):
        self.open = False  # whether the screen has to ask it
        self._answered = threading.Event()
        self._look = threading.Thread(target=self._find_out, args=(is_playing,), daemon=True)
        self._look.start()

    def _find_out(self, is_playing):
        self.open = is_playing() and not self._answered.is_set()

    def answer(self):
        """Someone wants to sing."""
        self._answered.set()
        self.open = False

    def wait(self):
        """Until Spotify may be taken over. At once when nothing played at the start."""
        self._look.join()
        if self.open:
            self._answered.wait()
