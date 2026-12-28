"""Plays Spotify with the vocals removed and shows the lyrics in sync. No audio is saved."""

import argparse
import queue
import subprocess
import threading
import time
import webbrowser
from dataclasses import asdict
from pathlib import Path

import numpy as np
import sounddevice as sd
import soxr

import screen
import spotify
from loudness import Levels, Loudness, mix
from lyrics import LyricsStore
from separator import HOP, LOOKAHEAD, SAMPLE_RATE, LiveSeparator
from words import Listener, WordTimer

FRAME_BYTES = 8  # stereo float32
START_BUFFER = 6  # finished hops to hold before playing: words are only recognised well with some singing after them


class Capture:
    """Reads the app's audio and knows which second of it belongs to which clock time."""

    def __init__(self, app: str):
        self.process = subprocess.Popen(
            [str(Path(__file__).parent / "capture"), app], stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        first_line = self.process.stderr.readline().decode().strip()
        if not first_line.isdigit():
            raise SystemExit(first_line or "capture stopte zonder melding")
        self.rate = int(first_line)
        self.hops = queue.Queue()
        self.started_at = None  # clock time of second 0
        threading.Thread(target=self._read, daemon=True).start()

    def second_at(self, clock: float) -> float | None:
        return None if self.started_at is None else clock - self.started_at

    def _read(self):
        resampler = soxr.ResampleStream(self.rate, SAMPLE_RATE, 2, dtype="float32")
        pending = np.zeros((0, 2), np.float32)
        received = 0
        while chunk := self.process.stdout.read(self.rate // 10 * FRAME_BYTES):
            frames = np.frombuffer(chunk[: len(chunk) // FRAME_BYTES * FRAME_BYTES], np.float32).reshape(-1, 2)
            received += len(frames)
            self.started_at = time.time() - received / self.rate
            pending = np.concatenate([pending, resampler.resample_chunk(frames)])
            while len(pending) >= HOP:
                self.hops.put(pending[:HOP])
                pending = pending[HOP:]
        self.hops.put(None)


class Player:
    """Plays finished hops; waits for a small buffer at the start and after a dropout."""

    def __init__(self, levels: Levels):
        self.ready = queue.Queue()  # (second in the captured audio, frames of music + vocals + gain)
        self.current = np.zeros((0, 5), np.float32)
        self.levels = levels
        self.lead, self.backing = levels.lead, levels.backing
        self.second = 0.0
        self.buffering = True
        self.dropouts = 0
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


def warm_up(separator: LiveSeparator):
    separator.process(np.random.default_rng(0).normal(0, 0.1, (HOP, 2)).astype(np.float32))
    separator.window[:] = 0
    separator.tail[:] = 0


def play(capture: Capture, separator: LiveSeparator, player: Player, on_vocals):
    received = 0
    loudness = Loudness()
    while (hop := capture.hops.get()) is not None:
        started = time.perf_counter()
        received += HOP
        hop_second = (received - HOP - LOOKAHEAD) / SAMPLE_RATE
        music, vocals = separator.process(hop)
        player.ready.put((hop_second, np.hstack([music, vocals, loudness.follow(music, vocals)])))
        on_vocals(vocals, hop_second)
        elapsed = (time.perf_counter() - started) * 1000
        second = player.audible_second(time.time())
        delay = f"{capture.second_at(time.time()) - second:.2f} s" if second is not None else "-"
        level = "stil  " if np.abs(hop).max() < 1e-4 else "geluid"
        print(f"\r{level} | volume x{loudness.gain:.2f} | rekentijd {elapsed:4.0f} ms | vertraging {delay} | haperingen {player.dropouts} ",
              end="", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", default="com.spotify.client", help="bundle id prefix or pid")
    parser.add_argument("--no-browser", action="store_true", help="do not open the lyrics screen")
    args = parser.parse_args()

    print("Model laden...")
    separator = LiveSeparator()
    warm_up(separator)

    levels = Levels(memory=Path(__file__).parent / "levels.json")
    timeline, store, player = spotify.Timeline(), LyricsStore(), Player(levels)
    timer = WordTimer(listen=Listener(), memory=Path(__file__).parent / "shifts.json")

    def time_words(vocals: np.ndarray, second: float):
        timer.add(vocals, rate=SAMPLE_RATE, second=second)
        timer.update(timeline, get_lines=lambda track_id: store.get(track_id)["lines"])

    def state() -> dict:
        now = time.time()
        second = player.audible_second(now)
        heard = timeline.at(second) if second is not None else None
        if heard is None:
            return {"track": None, "levels": levels.as_dict()}
        track, position, playing = heard
        return {"track": asdict(track), "position": position, "shift": timer.shift(track.id),
                "words": timer.words(track.id), "playing": playing, "at": now, "levels": levels.as_dict()}

    url = screen.serve(get_state=state, get_lyrics=store.get, set_levels=levels.set)
    capture = Capture(args.app)
    follower = spotify.follow(timeline, capture_second=capture.second_at, on_track=store.load)
    print(f"Songtekst: {url}. Stoppen met Ctrl-C.")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        with sd.OutputStream(samplerate=SAMPLE_RATE, channels=2, callback=player.callback):
            play(capture, separator, player, on_vocals=time_words)
    except KeyboardInterrupt:
        print("\nGestopt.")
    finally:
        for process in (capture.process, follower):
            process.terminate()
            process.wait()


if __name__ == "__main__":
    main()
