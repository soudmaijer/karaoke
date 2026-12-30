"""What the app is doing while someone waits: at the start, and before a song. The screen turns it into sentences."""

from karaoke.lyrics.words import downloaded, has_model

GB = 1e9


def step(name: str, state: str, **details) -> dict:
    """state: "waiting", "busy" or "done"."""
    return {"name": name, "state": state, **details}


class Startup:
    """The steps from opening the app until it listens to Spotify."""

    STEPS = ("separator", "listener", "sound")

    def __init__(self):
        self._busy_with = 0
        self._downloads = not has_model()

    def begin(self, name: str):
        self._busy_with = self.STEPS.index(name)

    def steps(self) -> list[dict]:
        states = ["done" if i < self._busy_with else "busy" if i == self._busy_with else "waiting" for i in range(len(self.STEPS))]
        steps = [step(name, state) for name, state in zip(self.STEPS, states)]
        if self._downloads and steps[1]["state"] == "busy":
            steps[1]["downloaded"] = round(downloaded() / GB, 1)
        return steps


def song_steps(lyrics: str, timed: bool, sound: tuple[int, int], known: bool, words: bool) -> list[dict]:
    """lyrics: status of the lyrics store. sound: seconds that are ready, and that are needed.

    known: the times of the words were learned before. words: some were found just now.
    """
    ready, needed = sound
    steps = [step("lyrics", "busy" if lyrics in ("loading", "error") else "done", status=lyrics, timed=timed),
             step("music", "done" if ready >= needed else "busy", ready=min(ready, needed), needed=needed)]
    if lyrics == "found":
        steps.append(step("words", "done" if known or words else "busy", known=known))
    return steps
