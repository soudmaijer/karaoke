import subprocess
import sys

PROGRAM = """
import signal, threading, time
from karaoke.app import stop_with_window
signal.signal(signal.SIGTERM, signal.default_int_handler)
threading.Thread(target=stop_with_window, daemon=True).start()
print("ready", flush=True)
try:
    time.sleep(30)
except KeyboardInterrupt:
    print("neatly stopped")
"""


def test_the_karaoke_stops_neatly_when_the_window_is_gone():
    process = subprocess.Popen([sys.executable, "-c", PROGRAM], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert process.stdout.readline() == "ready\n"
    assert process.poll() is None
    output, _errors = process.communicate(timeout=10)  # closes the input
    assert output == "neatly stopped\n"
