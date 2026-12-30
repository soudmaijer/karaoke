import urllib.error
import urllib.request

import pytest

from karaoke.web import server


def test_only_our_own_page_opens_spotify(monkeypatch):
    opened, port = [], 8797
    monkeypatch.setattr(server, "PORT", port)
    server.serve(get_state=dict, get_lyrics=dict, set_levels=None, set_preparing=None, set_effects=None,
                 control_spotify=opened.append, set_output=None, set_volume=None, open_sound_settings=None, set_listening=None, get_loudness=None, set_jam=None, get_jam_image=None)

    def press(origin: str) -> int:
        request = urllib.request.Request(f"http://127.0.0.1:{port}/spotify", data=b'{"do": "open"}', headers={"Origin": origin})
        return urllib.request.urlopen(request, timeout=5).status

    with pytest.raises(urllib.error.HTTPError):
        press("https://example.com")
    assert not opened
    assert press(server.URL) == 200
    assert opened == ["open"]


def test_the_logo_is_served(monkeypatch):
    port = 8795
    monkeypatch.setattr(server, "PORT", port)
    server.serve(get_state=dict, get_lyrics=dict, set_levels=None, set_preparing=None, set_effects=None, control_spotify=None, set_output=None, set_volume=None, open_sound_settings=None, set_listening=None, get_loudness=None, set_jam=None, get_jam_image=None)
    answer = urllib.request.urlopen(f"http://127.0.0.1:{port}/icon.svg", timeout=5)
    assert answer.headers["Content-Type"] == "image/svg+xml"
    assert b"<svg" in answer.read()


def test_the_speaker_panel_reaches_the_right_part(monkeypatch):
    asked, port = [], 8798
    monkeypatch.setattr(server, "PORT", port)
    server.serve(get_state=dict, get_lyrics=dict, set_levels=None, set_preparing=None, set_effects=None, control_spotify=None,
                 set_output=lambda wanted: asked.append(("output", wanted)), set_volume=lambda percent: asked.append(("volume", percent)),
                 open_sound_settings=lambda: asked.append("settings"), set_listening=None, get_loudness=None, set_jam=None, get_jam_image=None)
    for wanted in (b'{"id": "jbl"}', b'{"volume": 40}', b'{"settings": true}'):
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/output", data=wanted, headers={"Origin": server.URL}), timeout=5)
    assert asked == [("output", "jbl"), ("volume", 40), "settings"]
