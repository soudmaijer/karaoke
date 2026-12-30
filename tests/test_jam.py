import json
import urllib.error
import urllib.request

import pytest

from karaoke.spotify.jam import Jam, is_of_spotify
from karaoke.web import server

LINK = "https://spotify.link/abc123"


@pytest.mark.parametrize("link", [LINK, "https://open.spotify.com/socialsession/abc?si=1", "https://spotify.app.link/abc"])
def test_a_link_of_spotify_is_shown_as_qr_code(link):
    jam = Jam()
    jam.set(f" {link}\n")
    assert jam.link == link
    assert b"<svg" in jam.image()


@pytest.mark.parametrize("link", ["hello", "http://spotify.link/a", "https://example.com/spotify.com", "https://notspotify.com/a",
                                  "https://spotify.com.example.com/a", "https://spotify.com@example.com/a", "javascript:alert(1)", "https://other.app.link/a"])
def test_other_links_are_refused_and_the_jam_stays(link):
    jam = Jam()
    jam.set(LINK)
    assert not is_of_spotify(link)
    with pytest.raises(ValueError):
        jam.set(link)
    assert jam.link == LINK


def test_an_empty_link_takes_it_off_the_screen():
    jam = Jam()
    jam.set(LINK)
    jam.set("")
    assert jam.link is None
    with pytest.raises(ValueError):
        jam.image()


def test_the_page_can_set_and_show_a_jam(monkeypatch):
    jam, port = Jam(), 8799
    monkeypatch.setattr(server, "PORT", port)
    server.serve(get_state=dict, get_lyrics=dict, set_levels=None, set_preparing=None, set_effects=None, control_spotify=None, set_output=None,
                 set_volume=None, open_sound_settings=None, set_listening=None, get_loudness=None, set_jam=jam.set, get_jam_image=jam.image)

    def ask(path: str, data: dict | None = None):
        body = None if data is None else json.dumps(data).encode()
        return urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, headers={"Origin": server.URL}), timeout=5)

    with pytest.raises(urllib.error.HTTPError, match="404"):
        ask("/jam.svg")
    with pytest.raises(urllib.error.HTTPError, match="400"):
        ask("/jam", {"link": "https://example.com"})
    ask("/jam", {"link": LINK})
    answer = ask("/jam.svg")
    assert answer.headers["Content-Type"] == "image/svg+xml" and b"<svg" in answer.read()
