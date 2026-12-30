from karaoke.spotify.timeline import Sample, Track
from karaoke.spotify.unheard import PATIENCE, Unheard

SONG = Track("a", "Song", "Artist", "Album", 200)


def after(seconds, last_sound=None, playing=True, connected=True, volume=50, unheard=None):
    """The reason after a song played for some seconds from clock time 100."""
    unheard = unheard or Unheard()
    sample = Sample(second=0, position=0, playing=playing, track=SONG, volume=volume)
    for step in range(int(seconds * 5) + 1):
        unheard.follow(sample, last_sound, connected, now=100 + step / 5)
    return unheard.reason


def test_a_song_in_silence_plays_on_another_device():
    assert after(PATIENCE - 1, last_sound=99) is None
    assert after(PATIENCE + 1, last_sound=99) == "elsewhere"


def test_it_also_notices_when_nothing_was_ever_heard():
    assert after(PATIENCE + 1) == "elsewhere"


def test_the_volume_of_spotify_is_off():
    assert after(PATIENCE + 1, last_sound=99, volume=0) == "muted"


def test_silence_is_normal_in_a_pause_and_without_a_capture():
    assert after(60, playing=False) is None
    assert after(60, connected=False) is None


def test_after_a_pause_it_waits_again():
    unheard = Unheard()
    after(60, playing=False, unheard=unheard)
    assert after(PATIENCE - 1, last_sound=20, unheard=unheard) is None


def test_the_message_goes_as_soon_as_there_is_sound():
    unheard = Unheard()
    assert after(PATIENCE + 1, unheard=unheard) == "elsewhere"
    assert after(0, last_sound=100, unheard=unheard) is None
