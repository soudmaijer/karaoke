"""Audio in and out: captures the app, plays the result, and recovers when either one is interrupted."""

import math
import queue
import subprocess
import threading
import time
from collections import deque
from typing import NamedTuple

import numpy as np
import sounddevice as sd
import soxr

from karaoke.places import CAPTURE
from karaoke.sound.effects import Effects
from karaoke.sound.loudness import Levels, mix
from karaoke.sound.separator import HOP, SAMPLE_RATE

FRAME_BYTES = 8  # stereo float32
BUFFER = 7  # hops of a second to have ready before playing: words are only recognised well with some singing after them
BUFFER_UNKNOWN = 20  # the same for a song that is sung for the first time
SILENCE = 1e-6  # far below what can be heard, so Spotify at a low volume is still sound
STALLED = 3  # seconds without audio before the capture is restarted
RETRY = 2  # seconds between attempts


class Capture:
    """Reads the app's audio and knows which second of it belongs to which clock time.

    Keeps going: when the app is closed or the computer has slept, the capture starts again. Another output does not interrupt it.
    The seconds then simply continue, with a gap.
    """

    def __init__(self, app: str, on_restart=lambda: None):
        self.hops = queue.Queue()  # (second, frames)
        self.problem = "Wacht op Spotify"  # None while audio comes in
        self.last_sound = None  # clock time of the last audio that was not silence
        self._app = app
        self._on_restart = on_restart
        self._process = None
        self._epoch = None  # clock time of the very first audio
        self._started_at = None  # clock time of second 0
        self._last_audio = time.time()
        self._closed = False
        self._wanted = threading.Event()
        self._wanted.set()
        threading.Thread(target=self._keep_reading, daemon=True).start()
        threading.Thread(target=self._watch, daemon=True).start()

    def second_at(self, clock: float) -> float | None:
        return None if self._started_at is None else clock - self._started_at

    def stop(self):
        """Lets go of the app, so it can be heard as usual again."""
        self._wanted.clear()
        if self._process:
            self._process.terminate()

    def resume(self):
        self._wanted.set()

    def close(self):
        self._closed = True
        self._wanted.set()
        if self._process and self._process.poll() is None:
            self._process.terminate()
            self._process.wait()

    def _keep_reading(self):
        first = True
        while not self._closed:
            self._wanted.wait()
            self._last_audio = time.time()
            self._process = subprocess.Popen(
                [str(CAPTURE), self._app], stdout=subprocess.PIPE, stderr=subprocess.PIPE
            )
            if not self._wanted.is_set():
                self._process.terminate()  # stopped just before it began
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
            if not self._closed and self._wanted.is_set():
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
            if np.any(np.abs(frames) > SILENCE):
                self.last_sound = now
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


FADE = 0.05  # seconds, so moving a slider or pausing does not click
VOICE_IN, VOICE_OUT = 0.6, 0.9  # seconds in a duet: the computer lets its last note fade while the singer starts
LATENCY = 0.1  # seconds of sound handed over at a time, so other work in the app may take a moment
METER_STEP = 1024  # frames
METER_MEMORY = 512  # steps, about 10 seconds: with AirPlay it takes 2 seconds until the sound is heard
METER_FALL = 0.15  # seconds, so the lights of the meter do not flicker
KNOWN = 0.5  # seconds after the start of a song at which Spotify certainly said which one it is
HUSH = 5  # seconds the old song stays quiet while the new one is on its way


class Hop(NamedTuple):
    second: float  # in the captured audio
    frames: np.ndarray  # music + vocals + gain
    wait_for: int = 0  # hops that must be ready before this one is played: more for a song that is still unknown
    tempo: float | None = None  # beats per minute
    opens: str | None = None  # track id, when a song starts here from its beginning


class Hold(NamedTuple):
    """Silence before a song, so there is time to count down."""

    second: float  # in the captured audio, where the song starts
    length: float
    begin: float  # clock times at which it is heard
    end: float


class Player:
    """Plays finished hops. Waits for a buffer at the start of a song, and after a dropout.

    lead_in: gives the seconds of silence before a song, by its track id.
    """

    def __init__(self, levels: Levels, effects: Effects | None = None, lead_in=lambda track_id: 0.0):
        self.ready = queue.Queue()
        self.current = np.zeros((0, 5), np.float32)
        self.levels = levels
        self.effects = effects or Effects()
        self.computer_sings = False  # in a duet: keep all vocals
        self.lead, self.backing = levels.lead, levels.backing
        self.paused = False
        self._meter = deque(maxlen=METER_MEMORY)  # (clock time it is heard, left, right)
        self._volume = 1.0
        self._hushed_until = 0.0
        self.second = 0.0
        self.dropouts = 0
        self._waiting_for = BUFFER  # hops, 0 while playing
        self._last_added = 0.0
        self._skip_to = 0.0
        self._stream = None
        self._opening = threading.Lock()  # a new output and a new capture can both ask for it
        self._audible = None  # (second, clock time it reaches the speaker, moving)
        self._lead_in = lead_in
        self._ending: tuple[float, float, float] | None = None  # (second, clock time, end) of the last sound before a wait
        self._after_wait = 0.0  # second at which the sound went on after waiting: what was before it is over
        self._silence = 0.0  # seconds that are still to come before the song
        self.hold: Hold | None = None  # of the last song that started
        self.device_latency = 0.0  # seconds, what macOS says about the speaker

    def add(self, hop: Hop):
        self.ready.put(hop)
        self._last_added = time.time()

    def skip_to(self, second: float):
        """Drops what is still waiting to be played from before this second."""
        self._skip_to = second
        self._hushed_until = 0.0
        self._ending = None
        self._waiting_for = self._waiting_for or BUFFER
        if self._silence:
            self._silence, self.hold = 0.0, None

    def clear(self, second: float):
        """Forgets everything from before this second, for when nothing is to be heard for a while."""
        self.skip_to(second)
        self._waiting_for = BUFFER
        self._audible = None

    def hush(self):
        """Someone chose another song: be quiet at once, skip_to follows when its first audio is ready."""
        self._hushed_until = time.time() + HUSH

    @property
    def silent(self) -> bool:
        return self.paused or time.time() < self._hushed_until

    def buffered(self) -> float | None:
        """How full the buffer is, 0.0 to 1.0. None while playing."""
        if not self._waiting_for or self.paused or self._still_ending(time.time()):
            return None
        coming = min(1.0, time.time() - self._last_added)
        return min(1.0, (self.ready.qsize() + coming) / self._waiting_for)

    def seconds_ready(self) -> tuple[int, int]:
        """How much music is ready, and how much has to be before it starts."""
        return self.ready.qsize() * HOP // SAMPLE_RATE, self._waiting_for * HOP // SAMPLE_RATE

    def _still_ending(self, now: float) -> bool:
        """Whether the sound from before a wait still has to come out of the speaker: 2 seconds with AirPlay."""
        return self._ending is not None and now < self._ending[2]

    def _wait(self, second: float, speaker_time: float):
        """There is nothing to play yet, and this second comes next."""
        if self._audible and self._audible[2]:
            self._ending = (*self._audible[:2], speaker_time)
        self._audible = (second, speaker_time, False)

    def before_song(self, now: float) -> float:
        """How much earlier the song is than `audible_second` says, while it is held back for the countdown."""
        hold = self.hold
        return hold.end + KNOWN - now if hold and hold.begin <= now < hold.end + KNOWN else 0.0

    def audible_second(self, now: float) -> float | None:
        if self._still_ending(now):
            second, at, _end = self._ending
            return second + now - at
        if self.before_song(now):
            return self.hold.second + KNOWN
        if self._audible is None:
            return None
        second, at, moving = self._audible
        return max(self._after_wait, second + (now - at if moving else 0))

    def callback(self, out, frames, timing, status):
        if status and status.output_underflow:  # the sound came too late
            self.dropouts += 1
        # AirPlay is 2 seconds behind, but says 0 here.
        speaker_time = time.time() + max(timing.outputBufferDacTime - timing.currentTime, self.device_latency)
        self._fill(out, frames, speaker_time)
        for first in range(0, frames, METER_STEP):
            left, right = np.sqrt((out[first : first + METER_STEP] ** 2).mean(axis=0))
            self._meter.append((speaker_time + first / SAMPLE_RATE, float(left), float(right)))

    def loudness(self, now: float) -> tuple[float, float]:
        """Left and right of what is heard now, falling gently."""
        left = right = 0.0
        for at, *levels in self._meter.copy():
            if at <= now:
                fallen = math.exp((at - now) / METER_FALL)
                left, right = max(left, levels[0] * fallen), max(right, levels[1] * fallen)
        return left, right

    def _fill(self, out, frames: int, speaker_time: float):
        out.fill(0)
        if self.second < self._skip_to:
            self.current = self.current[:0]
        if self._silence:
            self.hold = self.hold._replace(end=speaker_time + self._silence)  # later after a pause
        silent = self.silent
        if silent and self._volume == 0:
            if self._audible and self._audible[2]:
                self._audible = (self.second, speaker_time, False)
            return
        self._play(out, frames, speaker_time)
        self.effects.apply(out)
        volume = 0.0 if silent else 1.0
        if volume != self._volume:
            out *= np.linspace(self._volume, volume, frames, dtype=np.float32)[:, None]
            self._volume = volume

    def _play(self, out, frames: int, speaker_time: float):
        filled = 0
        while filled < frames:
            if not len(self.current) and not self._next(speaker_time):
                return
            if self._silence:
                count = min(frames - filled, round(self._silence * SAMPLE_RATE))
                self._silence = self._silence - count / SAMPLE_RATE if count else 0.0
                filled += count
                continue
            if filled == 0:
                self._audible = (self.second, speaker_time, True)
            count = min(frames - filled, len(self.current))
            out[filled : filled + count] = self._mix(self.current[:count])
            self.current = self.current[count:]
            self.second += count / SAMPLE_RATE
            filled += count

    def _next(self, speaker_time: float) -> bool:
        """Takes the next hop, unless the buffer has to fill first."""
        waiting = self.ready.queue
        while waiting and waiting[0].second < self._skip_to:
            self.ready.get_nowait()
        if not waiting:
            if not self._waiting_for:
                self._waiting_for = BUFFER
                self.dropouts += 1
            if self._audible:
                self._wait(max(self.second, self._skip_to), speaker_time)
            return False
        waited = self._waiting_for > 0  # not when enough is ready for the next song
        self._waiting_for = max(self._waiting_for, waiting[0].wait_for)
        if len(waiting) < self._waiting_for:
            # Show the song that is coming: it may start halfway this hop.
            self._wait(waiting[0].second + len(waiting[0].frames) / SAMPLE_RATE - 0.01, speaker_time)
            return False
        self._waiting_for = 0
        hop = self.ready.get_nowait()
        if waited:
            self._after_wait, self.hold = hop.second, None
        self.second, self.current, self.effects.tempo = hop.second, hop.frames, hop.tempo
        if hop.opens:
            self._silence = self._lead_in(hop.opens)
            begin = max(time.time(), self._ending[2] if self._ending else 0) if waited else speaker_time  # otherwise the song before it is still heard
            self.hold = Hold(hop.second, self._silence, begin, speaker_time + self._silence)
        return True

    def _mix(self, part: np.ndarray) -> np.ndarray:
        lead, backing = self.levels.lead, self.levels.backing
        if self.levels.duet:
            lead = backing = 1.0 if self.computer_sings else 0.0  # a chorus is largely backing vocals
        leads, backings = self._glide(self.lead, lead, len(part)), self._glide(self.backing, backing, len(part))
        self.lead, self.backing = float(leads[-1, 0]), float(backings[-1, 0])
        if self.levels.duet:
            leads, backings = (x * x * (3 - 2 * x) for x in (leads, backings))  # starts and ends gently
        return mix(music=part[:, 0:2], vocals=part[:, 2:4], gain=part[:, 4:5], lead=leads, backing=backings)

    def _glide(self, now: float, wanted: float, frames: int) -> np.ndarray:
        """The level per frame, moving towards the wanted one."""
        seconds = (VOICE_IN if wanted > now else VOICE_OUT) if self.levels.duet else FADE
        steps = np.arange(1, frames + 1, dtype=np.float32) / (seconds * SAMPLE_RATE)
        levels = np.minimum(now + steps, wanted) if wanted > now else np.maximum(now - steps, wanted)
        return levels[:, None]

    def open(self):
        """Plays on the current output device. Call again after a change: the audio system only looks once by itself."""
        with self._opening:
            self.close()
            for _attempt in range(5):
                try:
                    sd._terminate()
                    sd._initialize()
                    self._stream = sd.OutputStream(
                        samplerate=SAMPLE_RATE, channels=2, callback=self.callback, latency=LATENCY,
                        blocksize=round(LATENCY * SAMPLE_RATE),  # AirPlay asks for 14 samples at a time by itself: too often to keep up
                    )
                    self.device_latency = sd.query_devices(self._stream.device, "output")["default_low_output_latency"]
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
