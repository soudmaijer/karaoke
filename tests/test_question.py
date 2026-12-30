import subprocess
import threading
import time

from karaoke.spotify import question
from karaoke.spotify.question import Question


def until(condition):
    """Waits for something that happens in the background."""
    end = time.monotonic() + 2
    while not condition() and time.monotonic() < end:
        time.sleep(0.01)
    return condition()


def taking_over(question):
    waiting = threading.Thread(target=question.wait, daemon=True)
    waiting.start()
    return waiting


def test_music_that_plays_is_only_taken_over_after_a_yes():
    asked = Question(is_playing=lambda: True, is_heard=lambda: True, look_every=0.01)
    waiting = taking_over(asked)
    assert until(lambda: asked.open) and waiting.is_alive()
    asked.answer()
    waiting.join(1)
    assert not waiting.is_alive() and not asked.open


def test_it_also_asks_when_spotify_starts_later():
    playing = []
    asked = Question(is_playing=lambda: bool(playing), is_heard=lambda: True, look_every=0.01)
    waiting = taking_over(asked)
    waiting.join(0.1)
    assert waiting.is_alive() and not asked.open  # nothing to ask yet, and nothing is taken over
    playing.append(True)
    assert until(lambda: asked.open) and waiting.is_alive()
    playing.clear()
    assert until(lambda: not asked.open) and waiting.is_alive()  # the music stopped again


def test_it_asks_when_spotify_does_not_say_whether_it_plays(monkeypatch):
    def answer(output="", error=None):
        def run(*_args, **_kwargs):
            if error:
                raise error
            return subprocess.CompletedProcess([], 0, stdout=output)
        monkeypatch.setattr(question.subprocess, "run", run)
        return question.is_playing()

    assert answer("yes\n") and not answer("no\n")
    assert answer("")  # not allowed to control Spotify
    assert answer(error=subprocess.TimeoutExpired("osascript", 5))


def test_after_stopping_it_asks_again():
    asked = Question(is_playing=lambda: True, is_heard=lambda: True, look_every=0.01)
    asked.answer()
    assert until(lambda: not asked.open)
    asked.ask_again()
    waiting = taking_over(asked)
    assert until(lambda: asked.open) and waiting.is_alive()
    asked.answer()
    waiting.join(1)
    assert not waiting.is_alive()


def test_music_on_another_device_is_not_asked_about():
    here = []
    asked = Question(is_playing=lambda: True, is_heard=lambda: bool(here), look_every=0.01)
    assert until(lambda: asked.elsewhere) and not asked.open
    here.append(True)
    assert until(lambda: asked.open) and not asked.elsewhere


def test_a_song_that_only_just_starts_is_not_on_another_device():
    looks = iter([False])
    asked = Question(is_playing=lambda: True, is_heard=lambda: next(looks, True), look_every=0.2)
    assert not asked.open and not asked.elsewhere
    assert until(lambda: asked.open or asked.elsewhere) and not asked.elsewhere


def test_spotify_that_is_paused_is_not_on_another_device():
    asked = Question(is_playing=lambda: False, is_heard=lambda: False, look_every=0.01)
    time.sleep(0.1)
    assert not asked.elsewhere and not asked.open
