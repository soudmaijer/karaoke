"""Audio in and out: captures the app, plays the result, and recovers when either one is interrupted."""

import queue
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
import soxr

from loudness import Levels, mix
from separator import HOP, SAMPLE_RATE

FRAME_BYTES = 8  # stereo float32
START_BUFFER = 6  # finished hops to hold before playing: words are only recognised well with some singing after them
STALLED = 3  # seconds without audio before the capture is restarted
RETRY = 2  # seconds between attempts


class Capture:
    """Reads the app's audio and knows which second of it belongs to which clock time.

    Keeps going: when the app is closed, the output device changes or the computer has slept, the capture starts again.
    The seconds then simply continue, with a gap.
    """

    def __init__(self, app: str, on_restart=lambda: None):
        self.hops = queue.Queue()  # (second, frames)
        self.problem = "Wacht op Spotify"  # None while audio comes in
        self._app = app
        self._on_restart = on_restart
        self._process = None
        self._epoch = None  # clock time of the very first audio
        self._started_at = None  # clock time of second 0
        self._last_audio = time.time()
        self._closed = False
        threading.Thread(target=self._keep_reading, daemon=True).start()
        threading.Thread(target=self._watch, daemon=True).start()

    def second_at(self, clock: float) -> float | None:
        return None if self._started_at is None else clock - self._started_at

    def close(self):
        self._closed = True
        if self._process and self._process.poll() is None:
            self._process.terminate()
            self._process.wait()

    def _keep_reading(self):
        first = True
        while not self._closed:
            self._last_audio = time.time()
            self._process = subprocess.Popen(
                [str(Path(__file__).parent / "capture"), self._app], stdout=subprocess.PIPE, stderr=subprocess.PIPE
            )
            message = self._process.stderr.readline().decode().strip().removeprefix("ERROR ")
            if message.isdigit():
                if not first:
                    self._on_restart()
                first = False
                self._read(self._process.stdout, rate=int(message))
            elif message and message != self.problem:
                self.problem = message
            self._process.kill()
            self._process.wait()
            if not self._closed:
                time.sleep(RETRY)

    def _read(self, stream, rate: int):
        resampler = soxr.ResampleStream(rate, SAMPLE_RATE, 2, dtype="float32")
        pending = np.zeros((0, 2), np.float32)
        received, sent, begin = 0, 0, None
        while chunk := stream.read(rate // 10 * FRAME_BYTES):
            frames = np.frombuffer(chunk[: len(chunk) // FRAME_BYTES * FRAME_BYTES], np.float32).reshape(-1, 2)
            received += len(frames)
            now = time.time()
            if begin is None:
                self._epoch = self._epoch or now - received / rate
                begin = now - received / rate - self._epoch
            self._started_at = now - received / rate - begin
            self._last_audio, self.problem = now, None
            pending = np.concatenate([pending, resampler.resample_chunk(frames)])
            while len(pending) >= HOP:
                self.hops.put((begin + sent / SAMPLE_RATE, pending[:HOP]))
                pending = pending[HOP:]
                sent += HOP
        self.problem = "Wacht op Spotify"

    def _watch(self):
        """Audio normally never stops, silence is audio too. When it does, only a new capture helps."""
        while not self._closed:
            time.sleep(0.5)
            if time.time() - self._last_audio > STALLED and self._process and self._process.poll() is None:
                self._last_audio = time.time()
                self._process.kill()


class Player:
    """Plays finished hops; waits for a small buffer at the start and after a dropout."""

    def __init__(self, levels: Levels):
        self.ready = queue.Queue()  # (second in the captured audio, frames of music + vocals + gain)
        self.current = np.zeros((0, 5), np.float32)
        self.levels = levels
        self.computer_sings = False  # in a duet: keep all vocals
        self.lead, self.backing = levels.lead, levels.backing
        self.second = 0.0
        self.buffering = True
        self.dropouts = 0
        self._stream = None
        self._audible = None  # (second, clock time it reaches the speaker, moving)

    def audible_second(self, now: float) -> float | None:
        if self._audible is None:
            return None
        second, at, moving = self._audible
        return second + (now - at if moving else 0)

    def callback(self, out, frames, timing, _status):
        out.fill(0)
        if self.buffering and self.ready.qsize() <= START_BUFFER:
            return
        self.buffering = False
        speaker_time = time.time() + timing.outputBufferDacTime - timing.currentTime
        filled = 0
        while filled < frames:
            if not len(self.current):
                try:
                    self.second, self.current = self.ready.get_nowait()
                except queue.Empty:
                    self.buffering = True
                    self.dropouts += 1
                    self._audible = (self.second, speaker_time, False)
                    return
            if filled == 0:
                self._audible = (self.second, speaker_time, True)
            count = min(frames - filled, len(self.current))
            out[filled : filled + count] = self._mix(self.current[:count])
            self.current = self.current[count:]
            self.second += count / SAMPLE_RATE
            filled += count

    def _mix(self, part: np.ndarray) -> np.ndarray:
        """Glides to the wanted levels, so moving a slider does not click."""
        lead, backing = self.levels.lead, self.levels.backing
        if self.levels.duet:
            lead, backing = (1.0, 1.0) if self.computer_sings else (0.0, backing)
        glide = np.linspace(0, 1, len(part), dtype=np.float32)[:, None]
        result = mix(
            music=part[:, 0:2],
            vocals=part[:, 2:4],
            gain=part[:, 4:5],
            lead=self.lead + (lead - self.lead) * glide,
            backing=self.backing + (backing - self.backing) * glide,
        )
        self.lead, self.backing = lead, backing
        return result

    def open(self):
        """Plays on the current output device. Call again after a change: the audio system only looks once by itself."""
        self.close()
        for _attempt in range(5):
            try:
                sd._terminate()
                sd._initialize()
                self._stream = sd.OutputStream(samplerate=SAMPLE_RATE, channels=2, callback=self.callback)
                self._stream.start()
                return
            except sd.PortAudioError as error:
                print(f"\nGeluid afspelen lukt niet: {error}")
                time.sleep(RETRY)

    def close(self):
        if self._stream:
            try:
                self._stream.close()
            except sd.PortAudioError:
                pass  # the device is already gone
            self._stream = None
