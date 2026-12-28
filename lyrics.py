"""Finds lyrics with a time per line on LRCLIB."""

import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request

from spotify import Track

API = "https://lrclib.net/api"
MAX_DURATION_DIFFERENCE = 3  # seconds; a different version of the song would run out of sync
SECTION = r"(?:pre-?chorus|chorus|refrein|refrain|koor|couplet|verse?|strofe|bridge|brug|intro|outro|hook|solo|" \
          r"interlude|tussenspel|instrumenta\w+)\s*\d*\s*(?:\(?\s*(?:\d+\s*x|x\s*\d+)\s*\)?)?"
# A whole line such as "Refrein:", "[Chorus]" or "Couplet 2", or a label with a colon or brackets before the words.
SECTION_LABEL = re.compile(rf"^(?:\[[^\]]*\]\s*:?|\(\s*{SECTION}\s*\)\s*:?|{SECTION}\s*:|{SECTION}$)\s*", re.IGNORECASE)
TIMESTAMP = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")


def parse_lrc(text: str) -> list[dict]:
    lines = []
    for raw in text.splitlines():
        sung = TIMESTAMP.sub("", raw).strip()
        words = SECTION_LABEL.sub("", sung)
        if sung and not words:
            continue  # only a label, nothing to sing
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


def find(track: Track) -> list[dict] | None:
    exact = _get("get", artist_name=track.artist, track_name=track.title, album_name=track.album,
                 duration=round(track.duration))
    text = best_match([exact], track.duration) if exact else None
    if not text:
        plain_title = re.split(r" - | \(", track.title)[0]  # drops "- Remastered 2011" and "(Live)"
        results = _get("search", artist_name=track.artist, track_name=plain_title) or []
        text = best_match(results, track.duration)
    return parse_lrc(text) if text else None


class LyricsStore:
    """Looks up lyrics in the background and remembers them while the app runs."""

    def __init__(self):
        self._found: dict[str, dict] = {}

    def load(self, track: Track):
        if track.id in self._found and self._found[track.id]["status"] != "error":
            return
        self._found[track.id] = {"status": "loading", "lines": []}
        threading.Thread(target=self._load, args=(track,), daemon=True).start()

    def _load(self, track: Track):
        try:
            lines = find(track)
            self._found[track.id] = {"status": "found" if lines else "missing", "lines": lines or []}
        except (OSError, ValueError) as error:
            print(f"\nSongtekst ophalen mislukt: {error}")
            self._found[track.id] = {"status": "error", "lines": []}

    def get(self, track_id: str) -> dict:
        return self._found.get(track_id, {"status": "loading", "lines": []})
