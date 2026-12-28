"""Plays Spotify with the vocals removed and shows the lyrics in sync. No audio is saved."""

import argparse
import signal
import time
import traceback
import webbrowser
from dataclasses import asdict
from pathlib import Path

import numpy as np

import screen
import spotify
from audio import Capture, Player
from duet import Duet, line_starts, turns
from loudness import Levels, Loudness
from lyrics import LyricsStore
from separator import HOP, LOOKAHEAD, SAMPLE_RATE, LiveSeparator
from songbook import SongBook
from words import Listener, WordTimer

FOLDER = Path(__file__).parent


def warm_up(separator: LiveSeparator):
    separator.process(np.random.default_rng(0).normal(0, 0.1, (HOP, 2)).astype(np.float32))
    separator.reset()


def play(capture: Capture, separator: LiveSeparator, player: Player, on_vocals):
    loudness = Loudness()
    expected = None
    while True:
        captured, hop = capture.hops.get()
        started = time.perf_counter()
        if expected is not None and abs(captured - expected) > 0.05:
            separator.reset()  # after an interruption: do not blend in what came before
        expected = captured + HOP / SAMPLE_RATE

        second = captured - LOOKAHEAD / SAMPLE_RATE
        music, vocals = separator.process(hop)
        player.ready.put((second, np.hstack([music, vocals, loudness.follow(music, vocals)])))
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", default="com.spotify.client", help="bundle id prefix or pid")
    parser.add_argument("--no-browser", action="store_true", help="do not open the lyrics screen")
    args = parser.parse_args()

    songs, levels = SongBook(FOLDER / "songs"), Levels(memory=FOLDER / "levels.json")
    timeline, store, player = spotify.Timeline(), LyricsStore(songs), Player(levels)
    capture = timer = None

    def starts_of(track_id: str) -> list | None:
        """Only for lyrics without times of their own: the line starts that were heard so far."""
        song = songs.get(track_id)
        return None if song.get("timed", True) else song.get("starts") or [None] * len(song["lines"])

    def heard_song() -> tuple | None:
        second = player.audible_second(time.time()) if levels.duet and timer else None
        heard = timeline.at(second) if second is not None else None
        if heard is None:
            return None
        track, position, _playing = heard
        lines = store.get(track.id)["lines"]
        starts = line_starts(lines, timer.shift(track.id), timer.words(track.id), starts_of(track.id))
        return position, turns(lines, levels.duet), starts

    def state() -> dict:
        now = time.time()
        problem = capture.problem if capture else "Modellen laden"
        second = player.audible_second(now)
        heard = timeline.at(second) if second is not None else None
        if heard is None or timer is None:
            return {"track": None, "problem": problem, "levels": levels.as_dict()}
        track, position, playing = heard
        return {"track": asdict(track), "position": position, "shift": timer.shift(track.id), "problem": problem,
                "words": timer.words(track.id), "starts": starts_of(track.id), "turns": turns(store.get(track.id)["lines"], levels.duet),
                "silences": timer.silences(track.id), "playing": playing, "at": now, "levels": levels.as_dict()}

    try:
        url = screen.serve(get_state=state, get_lyrics=store.get, set_levels=levels.set)
    except OSError:
        print(f"De karaoke draait al: {screen.URL}")
        webbrowser.open(screen.URL)
        return

    print("Modellen laden...")
    separator = LiveSeparator()
    warm_up(separator)
    timer = WordTimer(listen=Listener(), songs=songs)

    def time_words(vocals: np.ndarray, second: float):
        timer.add(vocals, rate=SAMPLE_RATE, second=second)
        timer.update(timeline, get_lines=lambda track_id: store.get(track_id)["lines"])

    # Stop as neatly for "pkill" as for Ctrl-C: keep what was learned and leave no processes behind.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    follower = duet = None
    try:
        player.open()
        capture = Capture(args.app, on_restart=player.open)
        follower = spotify.Follower(timeline, capture_second=capture.second_at, on_track=store.load)
        duet = Duet(player, heard_song)
        print(f"Songtekst: {url}. Stoppen met Ctrl-C.")
        if not args.no_browser:
            webbrowser.open(url)
        play(capture, separator, player, on_vocals=time_words)
    except KeyboardInterrupt:
        print("\nGestopt.")
    finally:
        for part in (capture, follower, duet, player, timer):
            if part:
                part.close()


if __name__ == "__main__":
    main()
