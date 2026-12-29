"""Plays Spotify with the vocals removed and shows the lyrics in sync. No audio is saved."""

import argparse
import gc
import os
import signal
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from dataclasses import asdict

import numpy as np

from karaoke.lyrics.aligner import Aligner, has_room
from karaoke.lyrics.lrclib import LyricsStore
from karaoke.lyrics.refine import Refiner, SongRecorder
from karaoke.lyrics.songbook import SongBook
from karaoke.lyrics.words import Listener, WordTimer, has_model
from karaoke.modes.duet import Duet, line_ends, line_starts, turns
from karaoke.modes.prepare import Preparation, tell_spotify
from karaoke.places import DATA
from karaoke.sound.audio import BUFFER, BUFFER_UNKNOWN, Capture, Hop, Player
from karaoke.sound.effects import Effects
from karaoke.sound.loudness import Levels, Loudness
from karaoke.sound.separator import HOP, LOOKAHEAD, SAMPLE_RATE, LiveSeparator
from karaoke.sound.tempo import Tempo
from karaoke.spotify.timeline import Follower, Sample, Timeline
from karaoke.spotify.transitions import Playback, commands_for_next, commands_for_restart, is_chosen
from karaoke.web import server



def warm_up(separator: LiveSeparator):
    separator.process(np.random.default_rng(0).normal(0, 0.1, (HOP, 2)).astype(np.float32))
    separator.reset()


def play(capture: Capture, separator: LiveSeparator, player: Player, on_vocals, playback: Playback, get_buffer, is_silent, on_sound):
    loudness = Loudness()
    tempo = Tempo()
    expected = None
    while True:
        captured, hop = capture.hops.get()
        started = time.perf_counter()
        if expected is not None and abs(captured - expected) > 0.05:
            separator.reset()  # after an interruption: do not blend in what came before
        expected = captured + HOP / SAMPLE_RATE

        second = captured - LOOKAHEAD / SAMPLE_RATE
        music, vocals = separator.process(hop)
        frames = np.hstack([music, vocals, loudness.follow(music, vocals)])
        # Leave out what was captured while Spotify was paused, so the music continues where it stopped.
        if part := playback.look(second, second + HOP / SAMPLE_RATE):
            first, last = (round((edge - second) * SAMPLE_RATE) for edge in (part.begin, part.end))
            if part.chosen:
                player.skip_to(part.begin)
            if part.starts or part.chosen:
                tempo.reset()
            if last > first:
                beats = tempo.follow(music[first:last])
                on_sound((music + vocals)[first:last], part.end)
                if not is_silent():
                    player.add(Hop(part.begin, frames[first:last], get_buffer(part.starts) if part.starts else 0, beats))
        else:
            on_sound(None, second)
        try:
            on_vocals(vocals, second)
        except Exception:  # without word times the song is still worth singing
            print("\nWoordtijden bepalen mislukt:")
            traceback.print_exc()

        elapsed = (time.perf_counter() - started) * 1000
        audible, now = player.audible_second(time.time()), capture.second_at(time.time())
        delay = f"{now - audible:.2f} s" if audible is not None and now is not None else "-"
        level = "stil  " if np.abs(hop).max() < 1e-4 else "geluid"
        print(f"\r{level} | volume x{loudness.gain:.2f} | rekentijd {elapsed:4.0f} ms | vertraging {delay} | "
              f"haperingen {player.dropouts} ", end="", flush=True)


def open_spotify():
    """Starts it, or brings its window to the front."""
    subprocess.run(["open", "-b", "com.spotify.client"], timeout=10)


def stop_with_window():
    """Karaoke.app keeps our input open for as long as it runs. This way we also stop when it crashes."""
    while os.read(0, 1024):
        pass
    os.kill(os.getpid(), signal.SIGTERM)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", default="com.spotify.client", help="bundle id prefix or pid")
    parser.add_argument("--no-browser", action="store_true", help="do not open the lyrics screen")
    parser.add_argument("--window", action="store_true", help="for Karaoke.app: no browser, and stop when the input closes")
    args = parser.parse_args()
    if args.window:
        threading.Thread(target=stop_with_window, daemon=True).start()

    songs, levels = SongBook(DATA / "songs"), Levels(memory=DATA / "levels.json")
    timeline, store, player = Timeline(), LyricsStore(songs), Player(levels, Effects(memory=DATA / "effects.json"))
    refiner = Refiner(songs)
    recorder = SongRecorder(SAMPLE_RATE, is_wanted=refiner.is_wanted, on_complete=refiner.add)
    preparation = Preparation(songs, store, is_refining=refiner.is_busy)
    capture = timer = last_sample = None

    def starts_of(track_id: str) -> list | None:
        """Only for lyrics without times of their own: the line starts that were heard so far."""
        song = songs.get(track_id)
        return None if song.get("timed", True) else song.get("starts") or [None] * len(song["lines"])

    def best_starts(track_id: str) -> list[float | None]:
        return line_starts(store.get(track_id)["lines"], timer.shift(track_id), timer.words(track_id), starts_of(track_id),
                           timer.silences(track_id))

    def heard_song() -> tuple | None:
        second = player.audible_second(time.time()) if levels.duet and timer else None
        heard = timeline.at(second) if second is not None else None
        if heard is None:
            return None
        track, position, _playing = heard
        lines = store.get(track.id)["lines"]
        return position, turns(lines, levels.duet), best_starts(track.id), line_ends(lines, timer.words(track.id))

    def mixer() -> dict:
        return {**levels.as_dict(), **player.effects.as_dict()}

    def state() -> dict:
        now = time.time()
        problem = capture.problem if capture else "Modellen laden" if has_model() else "Modellen ophalen, alleen de eerste keer"
        if preparation.mode != "off":
            return {"track": None, "problem": problem, "buffered": None, "levels": mixer(),
                    "preparation": preparation.as_dict()}
        if player.paused and player.audible_second(now) is None:
            problem = problem or "Druk op play in Spotify"
        second = player.audible_second(now)
        heard = timeline.at(second) if second is not None else None
        if heard is None or timer is None:
            return {"track": None, "problem": problem, "buffered": player.buffered() if timer else None, "paused": True, "levels": mixer()}
        track, position, playing = heard
        return {"track": asdict(track), "position": position, "shift": timer.shift(track.id), "problem": problem,
                "words": timer.words(track.id), "starts": best_starts(track.id), "timed": starts_of(track.id) is None,
                "turns": turns(store.get(track.id)["lines"], levels.duet),
                "silences": timer.silences(track.id), "playing": playing and player.buffered() is None and not player.silent, "paused": player.paused, "at": now, "buffered": player.buffered(), "levels": mixer()}

    def control_spotify(wish: str):
        if wish not in ("open", "play", "pause", "next", "restart"):
            raise ValueError(f"not a wish: {wish}")
        if wish == "open":
            open_spotify()
        elif preparation.running:
            pass  # it chooses the songs itself
        elif wish in ("next", "restart"):
            second = player.audible_second(time.time())
            on_its_way = player.silent and not player.paused  # to another song, so this is about that one
            heard = timeline.at(second) if second is not None and not on_its_way else None
            commands = commands_for_next if wish == "next" else commands_for_restart
            tell_spotify(*commands(heard and heard[0], last_sample and last_sample.track))
            player.hush()
        else:
            tell_spotify(wish)

    def prepare(on: bool):
        if on and capture and not preparation.running:
            preparation.start()
            player.clear(capture.second_at(time.time()) or 0.0)
        elif not on and preparation.running:
            preparation.stop()
        elif not on:
            preparation.dismiss()

    try:
        url = server.serve(get_state=state, get_lyrics=store.get, set_levels=levels.set, set_preparing=prepare,
                           set_effects=player.effects.set, control_spotify=control_spotify, get_loudness=lambda: player.loudness(time.time()))
    except OSError:
        print(f"De karaoke draait al: {server.URL}")
        webbrowser.open(server.URL)
        return

    print("Modellen laden...")
    separator = LiveSeparator()
    warm_up(separator)
    timer = WordTimer(listen=Listener(), songs=songs, aligner=Aligner() if has_room() else None)
    # The sound shares Python with all other work, and must never wait long for its turn.
    sys.setswitchinterval(0.001)
    gc.collect()
    gc.freeze()  # the models stay anyway: looking through them again and again takes 60 ms

    def time_words(vocals: np.ndarray, second: float):
        timer.add(vocals, rate=SAMPLE_RATE, second=second)
        timer.update(timeline, get_lines=lambda track_id: store.get(track_id)["lines"])

    def record(sound: np.ndarray | None, end: float):
        """In memory only, to work out the song once it is over."""
        if sound is None:
            recorder.finish()
            return
        track, position, _playing = timeline.at(end)
        recorder.add(track, position, sound[-max(1, int(position * SAMPLE_RATE)):])

    # Stop as neatly for "pkill" as for Ctrl-C: keep what was learned and leave no processes behind.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    def buffer_for(track_id: str) -> int:
        needs_time = store.get(track_id)["status"] != "missing" and not songs.is_known(track_id)
        return BUFFER_UNKNOWN if needs_time else BUFFER

    def follow_spotify(sample: Sample):
        """Pause and choosing another song must be heard at once, not after everything that is still in the buffer."""
        nonlocal last_sample
        last, last_sample = last_sample, sample
        player.paused = not sample.playing
        preparation.follow(sample)
        if last:
            moved = sample.second - last.second if last.playing and sample.playing else 0
            if is_chosen(last.track, last.position + moved, sample.track, sample.position):
                player.hush()

    follower = duet = None
    try:
        player.open()
        capture = Capture(args.app, on_restart=player.open)
        follower = Follower(timeline, capture_second=capture.second_at, on_track=store.load,
                                    on_sample=follow_spotify)
        duet = Duet(player, heard_song)
        print(f"Songtekst: {url}. Stoppen met Ctrl-C.")
        if not (args.no_browser or args.window):
            webbrowser.open(url)
        play(capture, separator, player, on_vocals=time_words, get_buffer=buffer_for,
             playback=Playback(timeline), is_silent=lambda: preparation.running, on_sound=record)
    except KeyboardInterrupt:
        print("\nGestopt.")
    finally:
        for part in (capture, follower, duet, player, timer, refiner):
            if part:
                part.close()

