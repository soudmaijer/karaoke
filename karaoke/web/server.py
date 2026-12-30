"""Serves the lyrics screen to a browser on this computer."""

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from karaoke.sound.effects import Setting

PORT = int(os.environ.get("KARAOKE_PORT", 8765))
URL = f"http://127.0.0.1:{PORT}"
METER_PAUSE = 0.05  # seconds
PAGE = Path(__file__).parent / "screen.html"
ICON = Path(__file__).parent / "icon.svg"


def serve(get_state, get_lyrics, set_levels, set_preparing, set_effects, control_spotify, set_output, set_volume, open_sound_settings, set_listening, get_loudness, set_jam, get_jam_image) -> str:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/":
                self._send(PAGE.read_bytes(), "text/html; charset=utf-8")
            elif url.path == "/icon.svg":
                self._send(ICON.read_bytes(), "image/svg+xml")
            elif url.path == "/state":
                self._send(json.dumps(get_state()).encode(), "application/json")
            elif url.path == "/jam.svg":
                try:
                    self._send(get_jam_image(), "image/svg+xml")
                except ValueError:
                    self.send_error(404)
            elif url.path == "/meter":
                self._stream_loudness()
            elif url.path == "/lyrics":
                self._send(json.dumps(get_lyrics(parse_qs(url.query).get("id", [""])[0])).encode(), "application/json")
            else:
                self.send_error(404)

        def do_POST(self):
            # Only our own page may change something, not another site that is open in the browser.
            if self.path not in ("/levels", "/prepare", "/effects", "/spotify", "/output", "/listen", "/jam") or self.headers.get("Origin") != URL:
                self.send_error(403)
                return
            try:
                wanted = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 1000)))
                if self.path == "/prepare":
                    set_preparing(wanted["on"] is True)
                elif self.path == "/spotify":
                    control_spotify(str(wanted["do"]))
                elif self.path == "/listen":
                    set_listening(wanted["on"] is True)
                elif self.path == "/jam":
                    set_jam(str(wanted["link"]))
                elif self.path == "/output":
                    if "volume" in wanted:
                        set_volume(int(wanted["volume"]))
                    elif wanted.get("settings") is True:
                        open_sound_settings()
                    else:
                        set_output(str(wanted["id"]))
                elif self.path == "/effects":
                    set_effects([Setting(effect=str(knob["effect"]), option=str(knob["option"]), amount=float(knob["amount"]),
                                         on=knob["on"] is True) for knob in wanted["effects"]])
                else:
                    set_levels(lead=float(wanted["lead"]), backing=float(wanted["backing"]), duet=int(wanted["duet"]))
            except (ValueError, KeyError, TypeError):
                self.send_error(400)
                return
            self._send(b"{}", "application/json")

        def _stream_loudness(self):
            """Twenty times per second over one connection, until the page is closed."""
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                while True:
                    self.wfile.write(("data: {:.4f} {:.4f}\n\n".format(*get_loudness())).encode())
                    time.sleep(METER_PAUSE)
            except OSError:
                pass  # the page is gone

        def _send(self, body: bytes, content_type: str):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return URL
