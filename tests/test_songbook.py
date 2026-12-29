from karaoke.lyrics import lrclib
from karaoke.lyrics.lrclib import LyricsStore
from karaoke.lyrics.songbook import SongBook
from karaoke.spotify.timeline import Track

SONG = Track(id="spotify:track:a/b", title="A", artist="X", album="", duration=100)


def test_song_is_remembered_after_a_restart(tmp_path):
    SongBook(tmp_path).learn(SONG.id, found={(0, 0): (1.0, 1.5, -0.1), (1, 0): (9.0, 9.5, -0.1)}, heard_lines={0}, shift=0.4)
    song = SongBook(tmp_path).get(SONG.id)
    assert song["words"] == {0: {0: [1.0, 1.5]}}
    assert song["shift"] == 0.4


def test_a_worse_second_time_does_not_replace_what_is_known(tmp_path):
    songs = SongBook(tmp_path)
    songs.learn(SONG.id, found={(0, 0): (1, 2, 0), (0, 1): (2, 3, 0)}, heard_lines={0}, shift=0)
    songs.learn(SONG.id, found={(0, 0): (5, 6, 0)}, heard_lines={0}, shift=0)
    assert songs.get(SONG.id)["words"] == {0: {0: [1, 2], 1: [2, 3]}}


def test_a_damaged_file_is_ignored(tmp_path):
    SongBook(tmp_path).update(SONG.id, shift=1.0)
    next(tmp_path.glob("*.json")).write_text("{half")
    assert SongBook(tmp_path).get(SONG.id) == {}


def test_known_lyrics_work_offline(tmp_path, monkeypatch):
    lines = [{"time": 1.0, "text": "la"}]
    SongBook(tmp_path).update(SONG.id, lines=lines)
    monkeypatch.setattr(lrclib, "find", lambda track: 1 / 0)
    store = LyricsStore(SongBook(tmp_path))
    store.load(SONG)
    assert store.get(SONG.id) == {"status": "found", "lines": lines}


def test_lookup_is_repeated_when_the_internet_is_back(tmp_path, monkeypatch):
    answers = iter([OSError("offline"), ([{"time": 1.0, "text": "la"}], True)])

    def find(_track):
        answer = next(answers)
        if isinstance(answer, OSError):
            raise answer
        return answer

    monkeypatch.setattr(lrclib, "find", find)
    monkeypatch.setattr(lrclib.time, "sleep", lambda _seconds: None)
    store = LyricsStore(SongBook(tmp_path))
    store._load(SONG)
    assert store.get(SONG.id)["status"] == "found"


def test_lyrics_without_times_or_of_another_version_are_still_used(tmp_path, monkeypatch):
    results = [{"duration": 100, "syncedLyrics": None, "plainLyrics": "[Verse 1]\nEen regel\n\nNog een"}]
    monkeypatch.setattr(lrclib, "_get", lambda path, **_params: None if path == "get" else results)
    lines, timed = lrclib.find(SONG)
    assert [line["text"] for line in lines] == ["Een regel", "Nog een"]
    assert not timed
    results[0] |= {"duration": 140, "syncedLyrics": "[00:01.00] Een regel"}
    assert not lrclib.find(SONG)[1]
