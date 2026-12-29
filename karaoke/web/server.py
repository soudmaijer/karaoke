"""Serves the lyrics screen to a browser on this computer."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PORT = 8765
URL = f"http://127.0.0.1:{PORT}"
METER_PAUSE = 0.05  # seconds
PAGE = Path(__file__).parent / "screen.html"


def serve(get_state, get_lyrics, set_levels, set_preparing, set_effects, get_loudness) -> str:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/":
                self._send(PAGE.read_bytes(), "text/html; charset=utf-8")
            elif url.path == "/state":
                self._send(json.dumps(get_state()).encode(), "application/json")
            elif url.path == "/meter":
                self._stream_loudness()
            elif url.path == "/lyrics":
                self._send(json.dumps(get_lyrics(parse_qs(url.query).get("id", [""])[0])).encode(), "application/json")
            else:
                self.send_error(404)

        def do_POST(self):
            # Only our own page may change something, not another site that is open in the browser.
            if self.path not in ("/levels", "/prepare", "/effects") or self.headers.get("Origin") != URL:
                self.send_error(403)
                return
            try:
                wanted = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 1000)))
                if self.path == "/prepare":
                    set_preparing(wanted["on"] is True)
                elif self.path == "/effects":
                    set_effects(filter=float(wanted["filter"]), filter_mode=str(wanted["filterMode"]), filter_on=wanted["filterOn"] is True,
                                echo=float(wanted["echo"]), echo_note=str(wanted["echoNote"]), echo_on=wanted["echoOn"] is True)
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
