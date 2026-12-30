import pytest

from karaoke.lyrics import lrclib
from karaoke.lyrics.songbook import SongBook, is_title_line
from karaoke.spotify.timeline import Track

TITLE, ARTIST = "Smells Like Teen Spirit - Remastered 2021", "Nirvana"


@pytest.mark.parametrize("text, expected", [
    ("☆Nirvana - Smells Like Teen Spirit☆", True),
    ("Smells like teen spirit (Nirvana)", True),
    ("Smells Like Teen Spirit", False),
    ("Nirvana", False),
    ("Hello", False),
])
def test_only_the_artist_with_the_title_is_a_title_line(text, expected):
    assert is_title_line(text, TITLE, ARTIST) is expected


def test_new_lyrics_come_without_the_title(monkeypatch):
    found = {"duration": 300, "syncedLyrics": "[00:00.00] Nirvana - Smells Like Teen Spirit\n[00:34.00] hello"}
    monkeypatch.setattr(lrclib, "_get", lambda _path, **_params: found)
    assert lrclib.find(Track("a", TITLE, ARTIST, "", 300)) == ([{"time": 34.0, "text": "hello"}], True)


def test_saved_lyrics_do_not_ask_to_sing_the_title(tmp_path):
    lines = [{"time": 0.0, "text": "☆Nirvana - Smells Like Teen Spirit☆"}, {"time": 34.0, "text": "hello"}]
    words = {0: {0: [0.5, 1.0]}, 1: {0: [34.0, 34.5]}}
    SongBook(tmp_path).update("a", title=TITLE, artist=ARTIST, lines=lines, words=words, aligned=[0, 1])
    song = SongBook(tmp_path).get("a")
    assert [line["text"] for line in song["lines"]] == ["", "hello"]
    assert set(song["words"]) == {1}
    assert song["aligned"] == [1]
