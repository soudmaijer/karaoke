"""With a small program instead of the real capture: it says its sample rate and then gives silence."""

import time

import pytest

from karaoke.sound import audio
from karaoke.sound.audio import Capture

FAKE = """#!/bin/sh
echo $$ >> "{log}"
echo 48000 >&2
exec cat /dev/zero
"""


@pytest.fixture
def started(tmp_path, monkeypatch):
    """The captures that were started so far."""
    log, program = tmp_path / "started", tmp_path / "capture"
    program.write_text(FAKE.format(log=log))
    program.chmod(0o755)
    monkeypatch.setattr(audio, "CAPTURE", program)
    monkeypatch.setattr(audio, "RETRY", 0.05)
    return lambda: len(log.read_text().split()) if log.exists() else 0


def until(condition):
    end = time.monotonic() + 5
    while not condition() and time.monotonic() < end:
        time.sleep(0.01)
    return condition()


def test_it_lets_go_of_spotify_until_it_may_listen_again(started):
    capture = Capture("app")
    try:
        assert until(lambda: started() == 1 and not capture.hops.empty())
        capture.stop()
        assert until(lambda: capture._process.poll() is not None)
        time.sleep(0.3)
        assert started() == 1  # it does not come back by itself
        capture.resume()
        assert until(lambda: started() == 2)
    finally:
        capture.close()


def test_silence_is_not_sound(started):
    capture = Capture("app")
    try:
        assert until(lambda: not capture.hops.empty())
        assert capture.problem is None and capture.last_sound is None
    finally:
        capture.close()


def test_it_knows_when_it_last_heard_something(started):
    audio.CAPTURE.write_text(audio.CAPTURE.read_text().replace("cat /dev/zero", "yes '>>>>>>>'"))  # every number is 0.18
    capture = Capture("app")
    try:
        assert until(lambda: capture.last_sound is not None)
    finally:
        capture.close()
