from pathlib import Path

import numpy as np

from karaoke.lyrics.matching import FRAME
from karaoke.lyrics.songbook import SongBook
from karaoke.modes.prepare import WORKING_OUT, Preparation
from karaoke.sound.audio import BUFFER, Player
from karaoke.sound.loudness import Levels
from karaoke.spotify.timeline import Sample, Track
from test_audio import hop, play


def track(name):
    return Track(id=name, title=name, artist="X", album="", duration=100)


class Party:
    """A preparation with a playlist that is played by hand."""

    def __init__(self, folder: Path):
        self.songs, self.told, self.now, self.missing = SongBook(folder / "songs"), [], 1000.0, set()
        self.preparation = Preparation(self.songs, store=self, tell=lambda *commands: self.told.append(commands[-1]),
                                       clock=lambda: self.now)
        self.preparation.start()

    def get(self, track_id):
        return {"status": "missing" if track_id in self.missing else "found", "lines": []}

    def hears(self, name, position, playing=True):
        self.preparation.follow(Sample(second=0, position=position, playing=playing, track=track(name)))

    def learns(self, name):
        self.songs.update(name, heard=int(95 / FRAME), lines=[{"time": 1, "text": "la"}], words={0: {0: [1, 2]}}, refined=True)

    def statuses(self):
        return [song["status"] for song in self.preparation.as_dict()["songs"]]


def test_songs_are_learned_one_by_one(tmp_path):
    party = Party(tmp_path)
    assert party.told == ["play"]
    party.hears("a", 0)
    party.hears("a", 99)
    assert party.statuses() == ["learning"]
    party.hears("b", 0)
    party.learns("a")
    assert party.statuses() == ["working", "learning"]
    party.now += WORKING_OUT
    assert party.statuses() == ["learned", "learning"]
    assert party.told == ["play"]


def test_known_songs_and_songs_without_lyrics_are_skipped_once(tmp_path):
    party = Party(tmp_path)
    party.learns("a")
    party.missing.add("b")
    party.hears("a", 0)
    party.hears("a", 0.2)
    party.hears("b", 0)
    party.hears("b", 0.2)
    assert party.told == ["play", "next track", "next track"]
    assert party.statuses() == ["known", "missing"]


def test_a_song_that_was_left_early_is_reported(tmp_path):
    party = Party(tmp_path)
    party.hears("a", 0)
    party.hears("b", 0)
    party.now += WORKING_OUT
    assert party.statuses() == ["partial", "learning"]


def test_it_stops_at_the_end_of_the_list(tmp_path):
    party = Party(tmp_path)
    party.hears("a", 99)
    party.hears("a", 0, playing=False)
    assert party.preparation.mode == "done" and party.told[-1] == "pause"


def test_it_stops_when_a_repeated_list_starts_over(tmp_path):
    party = Party(tmp_path)
    for name in "abcd":
        party.hears(name, 0)
    for name in "abc":
        assert party.preparation.running
        party.hears(name, 0)
    assert party.preparation.mode == "done"


def test_pausing_halfway_does_not_stop_it(tmp_path):
    party = Party(tmp_path)
    party.hears("a", 50)
    party.hears("a", 50, playing=False)
    assert party.preparation.running
    party.hears("a", 50)
    assert party.preparation.running


def test_playing_a_song_afterwards_brings_back_the_karaoke(tmp_path):
    party = Party(tmp_path)
    party.hears("a", 50)
    party.preparation.stop()
    party.hears("a", 50.2)  # the pause has not arrived yet
    assert party.preparation.mode == "done"
    party.hears("a", 50.3, playing=False)
    party.hears("b", 0)
    assert party.preparation.mode == "off"


def test_nothing_is_heard_after_clear(tmp_path):
    player = Player(Levels(memory=tmp_path / "levels.json"))
    for second in range(BUFFER):
        player.add(hop(second))
    assert play(player, 0.5) > 0
    player.clear(100.0)
    assert play(player) == 0 and player.audible_second(0) is None
    assert np.isclose(player.buffered(), 0, atol=0.2)
