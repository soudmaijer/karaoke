import json
import subprocess

import pytest

from karaoke.spotify.timeline import POLL_SCRIPT, Track
from karaoke.spotify.transitions import is_chosen

# Goes to the next song after every 17 questions, so also halfway the questions for one sample. Everything about song 3 says 3.
FAKE_SPOTIFY = """
let asked = 0;
const ask = answer => () => answer(Math.floor(asked++ / 17));
const fake = { running: () => true, playerState: () => 'playing', soundVolume: ask(n => 100), playerPosition: ask(n => n),
  currentTrack: { id: ask(n => 'song ' + n), name: ask(n => 'title ' + n), artist: ask(n => 'artist ' + n), album: ask(n => 'album ' + n),
                  duration: ask(n => n * 1000) } };
"""


@pytest.fixture
def samples():
    script = FAKE_SPOTIFY + POLL_SCRIPT.replace("Application('Spotify')", "fake").replace("delay(0.2)", "delay(0.001)")
    process = subprocess.Popen(["osascript", "-l", "JavaScript", "-e", script], stdout=subprocess.PIPE, text=True)
    try:
        return [json.loads(process.stdout.readline()) for _ in range(60)]
    finally:
        process.terminate()
        process.wait()


def test_a_sample_never_mixes_two_songs(samples):
    for sample in samples:
        track = sample["track"]
        told = {sample["position"], track["duration"], *(int(track[key].split()[1]) for key in ("id", "title", "artist", "album"))}
        assert len(told) == 1, sample
    assert len({sample["track"]["id"] for sample in samples}) > 10


def test_a_mixed_sample_would_look_like_a_choice():
    """Why it matters: Karaoke goes quiet for a choice. Measured with Spotify: the old song, with the duration of the next one."""
    old, mixed, new = (Track(id, "", "", "", duration) for id, duration in (("a", 190.667), ("a", 196.8), ("b", 196.8)))
    assert not is_chosen(old, 190.67, new, 0.05)
    assert is_chosen(mixed, 190.67, new, 0.05)
