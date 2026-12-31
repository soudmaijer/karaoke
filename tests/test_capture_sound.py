"""The real capture with two small programs that play a tone you can hardly hear. Needs a speaker and permission to record sound, so only with
KARAOKE_SOUND=1 uv run pytest tests/test_capture_sound.py"""

import os
import subprocess
import threading
import time
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).parent.parent
RATE = 48000
pytestmark = pytest.mark.skipif("KARAOKE_SOUND" not in os.environ, reason="plays and records real sound")


def build(source: Path, info: Path, to: Path) -> Path:
    section = ["-Xlinker", "-sectcreate", "-Xlinker", "__TEXT", "-Xlinker", "__info_plist", "-Xlinker", str(info)]
    subprocess.run(["swiftc", "-O", str(source), "-o", str(to), *section], check=True)
    return to


def tone(path: Path, hertz: int) -> Path:
    sound = (np.sin(2 * np.pi * hertz * np.arange(RATE * 20) / RATE) * 0.003 * 32767).astype("<i2")
    with wave.open(str(path), "wb") as file:
        file.setnchannels(2)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(np.repeat(sound, 2).tobytes())
    return path


def strength(sound: np.ndarray, hertz: int) -> float:
    return abs(np.dot(sound, np.exp(-2j * np.pi * hertz * np.arange(len(sound)) / RATE))) / len(sound) * 2


def test_the_capture_goes_on_when_the_app_starts_and_ends_a_helper(tmp_path):
    program = build(ROOT / "tests/tone/tone.swift", ROOT / "tests/tone/Info.plist", tmp_path / "tone")
    capture_program = build(ROOT / "native/capture.swift", ROOT / "native/Info.plist", tmp_path / "capture")
    low, high = tone(tmp_path / "low.wav", 440), tone(tmp_path / "high.wav", 1000)
    app, received, moments = subprocess.Popen([program, low]), [], []
    time.sleep(1)
    capture = subprocess.Popen([capture_program, "test.karaoke.tone"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def read():
        while chunk := capture.stdout.read1(65536):
            received.append(chunk)

    def seconds() -> float:
        return sum(map(len, received)) / 8 / RATE

    try:
        assert capture.stderr.readline().decode().strip() == str(RATE)
        threading.Thread(target=read, daemon=True).start()
        started = time.time()
        for _ in range(2):  # the second helper also cleans up after the first
            time.sleep(1.5)
            helper = subprocess.Popen([program, high])
            time.sleep(3)
            moments.append(seconds())
            helper.kill()
        time.sleep(1.5)
        assert capture.poll() is None, capture.stderr.read().decode()
        assert seconds() == pytest.approx(time.time() - started, abs=0.3)
        app.kill()
        capture.wait(timeout=4)  # nothing left to capture
    finally:
        app.kill()
        capture.kill()

    sound = np.frombuffer(b"".join(received), np.float32)[::2]
    parts = [sound[at : at + RATE // 10] for at in range(0, int((moments[1] + 1) * RATE), RATE // 10)]
    assert min(strength(part, 440) for part in parts[1:]) > 0.001  # it was there all the time, except for at most a few hundredths of a second
    for moment in moments:
        assert strength(sound[int((moment - 0.5) * RATE) : int(moment * RATE)], 1000) > 0.002
