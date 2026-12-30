"""Finds the year a song first came out, in the catalogue of iTunes. Spotify does not tell that to other apps."""

import json
import re
import threading
import unicodedata
import urllib.parse
import urllib.request
from collections import Counter

from karaoke.lyrics.songbook import plain_title
from karaoke.lyrics.songbook import SongBook
from karaoke.spotify.timeline import Track

API = "https://itunes.apple.com/search"


def _bare(text: str) -> str:
    """Only letters and digits, without accents, additions between brackets and what follows a dash."""
    text = re.sub(r"\(.*?\)|\[.*?\]| - .*", "", text)
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if c.isalnum())


def first_year(results: list[dict], track: Track) -> int | None:
    """The earliest year that at least two releases agree on: a single one is now and then wrong by decades."""
    title, artist = _bare(track.title), _bare(track.artist)
    years = Counter(
        int(found["releaseDate"][:4]) for found in results
        if found.get("releaseDate") and _bare(found.get("trackName", "")) == title and artist in _bare(found.get("artistName", ""))
    )
    return min((year for year, times in years.items() if times > 1), default=min(years, default=None))


def _search(track: Track) -> list[dict]:
    words = urllib.parse.urlencode({"term": f"{plain_title(track.title)} {track.artist}", "entity": "song", "country": "NL", "limit": 50})
    request = urllib.request.Request(f"{API}?{words}", headers={"User-Agent": "karaoke-proef/0.1"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)["results"]


class Years:
    """Looks up the year in the background and remembers it. Without internet the screen simply shows no year."""

    def __init__(self, songs: SongBook, search=_search):
        self._songs, self._search = songs, search
        self._found: dict[str, int | None] = {}

    def load(self, track: Track):
        if self.get(track.id) is None:
            threading.Thread(target=self._load, args=(track,), daemon=True).start()

    def _load(self, track: Track):
        try:
            year = first_year(self._search(track), track)
        except (OSError, ValueError, KeyError) as error:
            print(f"\nJaartal ophalen mislukt: {error}")
            return
        self._found[track.id] = year
        if year:
            self._songs.update(track.id, year=year)

    def get(self, track_id: str) -> int | None:
        return self._songs.get(track_id).get("year") or self._found.get(track_id)
