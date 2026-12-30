from karaoke import progress
from karaoke.progress import Startup, song_steps


def states(steps):
    return {step["name"]: step["state"] for step in steps}


def test_the_start_goes_step_by_step(monkeypatch):
    monkeypatch.setattr(progress, "has_model", lambda: True)
    startup = Startup()
    assert states(startup.steps()) == {"separator": "busy", "listener": "waiting", "sound": "waiting"}
    startup.begin("listener")
    assert states(startup.steps()) == {"separator": "done", "listener": "busy", "sound": "waiting"}
    assert "downloaded" not in startup.steps()[1]


def test_the_first_time_it_tells_how_much_is_downloaded(monkeypatch):
    monkeypatch.setattr(progress, "has_model", lambda: False)
    monkeypatch.setattr(progress, "downloaded", lambda: 640_000_000)
    startup = Startup()
    assert "downloaded" not in startup.steps()[1]  # its turn has not come
    startup.begin("listener")
    assert startup.steps()[1]["downloaded"] == 0.6


def test_a_new_song_is_listened_to():
    steps = song_steps(lyrics="found", timed=True, sound=(5, 20), known=False, words=False)
    assert states(steps) == {"lyrics": "done", "music": "busy", "words": "busy"}
    assert (steps[1]["ready"], steps[1]["needed"]) == (5, 20)
    assert states(song_steps(lyrics="found", timed=True, sound=(20, 20), known=False, words=True))["words"] == "done"


def test_a_song_that_was_sung_before_has_its_words():
    assert states(song_steps(lyrics="found", timed=True, sound=(3, 7), known=True, words=False))["words"] == "done"


def test_without_lyrics_there_are_no_words_to_find():
    assert states(song_steps(lyrics="missing", timed=False, sound=(3, 7), known=False, words=False)) == {"lyrics": "done", "music": "busy"}
    assert states(song_steps(lyrics="error", timed=False, sound=(3, 7), known=False, words=False))["lyrics"] == "busy"
