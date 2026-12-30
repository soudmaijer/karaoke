import subprocess
import threading

from karaoke.spotify import question
from karaoke.spotify.question import Question


def test_music_that_plays_is_only_taken_over_after_a_yes():
    asked = Question(is_playing=lambda: True)
    waiting = threading.Thread(target=asked.wait, daemon=True)
    waiting.start()
    waiting.join(0.2)
    assert waiting.is_alive() and asked.open
    asked.answer()
    waiting.join(1)
    assert not waiting.is_alive() and not asked.open


def test_without_music_there_is_no_question():
    asked = Question(is_playing=lambda: False)
    asked.wait()
    assert not asked.open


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
