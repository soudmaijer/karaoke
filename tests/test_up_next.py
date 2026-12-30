from karaoke.spotify.timeline import Track
from karaoke.spotify.transitions import up_next

SONG = Track("a", "Song", "Artist", "Album", 200)
NEXT = Track("b", "Sweet Caroline", "Neil Diamond", "Album", 200)


def test_the_next_song_is_known_once_spotify_plays_it():
    assert up_next(SONG, NEXT) == {"title": "Sweet Caroline", "artist": "Neil Diamond"}


def test_before_that_nobody_knows():
    assert up_next(SONG, SONG) is None
    assert up_next(SONG, None) is None
