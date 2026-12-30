"""The Jam of Spotify: guests scan its link from the screen and add songs to the queue with their own phone."""

import io
from urllib.parse import urlparse

import segno

SITES = ("spotify.com", "spotify.link", "spotify.app.link", "spoti.fi")


class Jam:
    """Only for as long as Karaoke runs: a Jam ends after a party, and the next one has another link."""

    def __init__(self):
        self.link: str | None = None

    def set(self, link: str):
        """An empty link takes it off the screen."""
        link = link.strip()
        if link and not is_of_spotify(link):
            raise ValueError("not a link of Spotify")
        self.link = link or None

    def image(self) -> bytes:
        """The link as a QR code (SVG), with the white edge a phone needs around it."""
        if self.link is None:
            raise ValueError("no Jam")
        image = io.BytesIO()
        segno.make(self.link, error="m", micro=False).save(image, kind="svg", border=3, light="#fff", omitsize=True)
        return image.getvalue()


def is_of_spotify(link: str) -> bool:
    """Guests scan this without seeing where it leads."""
    parts = urlparse(link)
    host = parts.hostname or ""
    return parts.scheme == "https" and any(host == site or host.endswith("." + site) for site in SITES)
