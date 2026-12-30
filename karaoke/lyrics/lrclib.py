"""Finds lyrics with a time per line on LRCLIB."""

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from karaoke.lyrics.songbook import SongBook, is_sung, is_title_line, plain_title
from karaoke.spotify.timeline import Track

API = "https://lrclib.net/api"
MAX_DURATION_DIFFERENCE = 3  # seconds; a different version of the song would run out of sync
SECTION = r"(?:pre-?chorus|chorus|refrein|refrain|koor|couplet|verse?|strofe|bridge|brug|intro|outro|hook|solo|" \
          r"interlude|tussenspel|instrumenta\w+)\s*\d*\s*(?:\(?\s*(?:\d+\s*x|x\s*\d+)\s*\)?)?"
# A whole line such as "Refrein:", "[Chorus]" or "Couplet 2", or a label with a colon or brackets before the words.
SECTION_LABEL = re.compile(rf"^(?:\[[^\]]*\]\s*:?|\(\s*{SECTION}\s*\)\s*:?|{SECTION}\s*:|{SECTION}$)\s*", re.IGNORECASE)
NOTES = " ♩♪♫♬"
TIMESTAMP = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")


def parse_lrc(text: str) -> list[dict]:
    lines = []
    for raw in text.splitlines():
        sung = TIMESTAMP.sub("", raw).strip()
        words = SECTION_LABEL.sub("", sung)
        if sung and not words:
            continue  # only a label, nothing to sing
        words = words.strip(NOTES) if is_sung(words) else ""
        lines += [{"time": int(m) * 60 + float(s), "text": words} for m, s in TIMESTAMP.findall(raw)]
    return sorted(lines, key=lambda line: line["time"])


def best_match(results: list[dict], duration: float) -> str | None:
    synced = [r for r in results if r.get("syncedLyrics") and r.get("duration") is not None]
    if not synced:
        return None
    closest = min(synced, key=lambda r: abs(r["duration"] - duration))
    return closest["syncedLyrics"] if abs(closest["duration"] - duration) <= MAX_DURATION_DIFFERENCE else None


def _get(path: str, **params) -> list | dict | None:
    request = urllib.request.Request(
        f"{API}/{path}?{urllib.parse.urlencode(params)}", headers={"User-Agent": "karaoke-proef/0.1"}
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def plain_lines(results: list[dict]) -> list[dict] | None:
    """Lyrics without usable times: words.py finds those itself, while the song plays."""
    texts = [r["plainLyrics"] for r in results if r.get("plainLyrics")]
    lines = parse_lrc("\n".join(f"[0:00]{line}" for line in texts[0].splitlines())) if texts else []
    return [line for line in lines if line["text"]] or None


def without_title(lines: list[dict] | None, track: Track) -> list[dict] | None:
    return lines[1:] if lines and is_title_line(lines[0]["text"], track.title, track.artist) else lines


def find(track: Track) -> tuple[list[dict] | None, bool]:
    """Returns the lines and whether they have times."""
    exact = _get("get", artist_name=track.artist, track_name=track.title, album_name=track.album,
                 duration=round(track.duration))
    results = [exact] if exact else []
    text = best_match(results, track.duration)
    if not text:
        results += _get("search", artist_name=track.artist, track_name=plain_title(track.title)) or []
        text = best_match(results, track.duration)
    if text and (lines := parse_lrc(text)):
        return without_title(lines, track), True
    return without_title(plain_lines(results), track), False


RETRY_AFTER = (2, 5, 10, 30, 60, 60)  # seconds, when LRCLIB cannot be reached


class LyricsStore:
    """Looks up lyrics in the background. Lyrics that were found before come from the song book, also offline."""

    def __init__(self, songs: SongBook):
        self._songs = songs
        self._found: dict[str, dict] = {}

    def load(self, track: Track):
        if self._found.get(track.id, {"status": "error"})["status"] != "error":
            return
        if known := self._songs.get(track.id).get("lines"):
            self._found[track.id] = {"status": "found", "lines": known}
            return
        self._found[track.id] = {"status": "loading", "lines": []}
        threading.Thread(target=self._load, args=(track,), daemon=True).start()

    def _load(self, track: Track):
        for wait in (*RETRY_AFTER, None):
            try:
                lines, timed = find(track)
            except (OSError, ValueError) as error:
                print(f"\nSongtekst ophalen mislukt: {error}")
                self._found[track.id] = {"status": "error", "lines": []}
                if wait:
                    time.sleep(wait)
                continue
            if lines:
                self._songs.update(track.id, title=track.title, artist=track.artist, lines=lines, timed=timed)
            self._found[track.id] = {"status": "found" if lines else "missing", "lines": lines or []}
            return

    def get(self, track_id: str) -> dict:
        found = self._found.get(track_id, {"status": "loading", "lines": []})
        # The lines may have been given better times since they were found.
        return {**found, "lines": self._songs.get(track_id).get("lines", found["lines"])}
