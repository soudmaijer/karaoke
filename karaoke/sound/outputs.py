"""The speakers and headphones of this Mac. Choosing one does the same as in the sound menu of macOS: the player and the capture
already follow that."""

import ctypes
import threading
import time
from typing import NamedTuple

LOOK_EVERY = 1  # seconds
FOLLOW_EVERY = 0.3  # seconds: until the sound moves along, it is not heard on the new speaker
SYSTEM = 1  # kAudioObjectSystemObject


class Output(NamedTuple):
    id: str  # stays the same, also after the device was away
    name: str


class CoreAudio:
    """The few calls of macOS that are needed here."""

    class _Address(ctypes.Structure):
        _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]

    def __init__(self):
        frameworks = "/System/Library/Frameworks/{0}.framework/{0}"
        self._audio = ctypes.CDLL(frameworks.format("CoreAudio"))
        self._text = ctypes.CDLL(frameworks.format("CoreFoundation"))
        self._text.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
        self._text.CFRelease.argtypes = [ctypes.c_void_p]

    def outputs(self) -> dict[int, Output]:
        devices = self._read(SYSTEM, "dev#", ctypes.c_uint32)
        # "dflt": whether macOS lets you choose it as the output.
        return {d: Output(self._string(d, "uid "), self._string(d, "lnam")) for d in devices if any(self._read(d, "dflt", ctypes.c_uint32, "outp"))}

    def current(self) -> int | None:
        return next(iter(self._read(SYSTEM, "dOut", ctypes.c_uint32)), None)

    def choose(self, device: int):
        value = ctypes.c_uint32(device)
        self._audio.AudioObjectSetPropertyData(SYSTEM, self._address("dOut"), 0, None, ctypes.sizeof(value), ctypes.byref(value))

    def _address(self, selector: str, scope: str = "glob"):
        return ctypes.byref(self._Address(int.from_bytes(selector.encode()), int.from_bytes(scope.encode()), 0))

    def _read(self, device: int, selector: str, kind, scope: str = "glob") -> list:
        """Empty when the device does not have this, or was just disconnected."""
        address, size = self._address(selector, scope), ctypes.c_uint32()
        if self._audio.AudioObjectGetPropertyDataSize(device, address, 0, None, ctypes.byref(size)):
            return []
        values = (kind * (size.value // ctypes.sizeof(kind)))()
        if self._audio.AudioObjectGetPropertyData(device, address, 0, None, ctypes.byref(size), values):
            return []
        return list(values)[: size.value // ctypes.sizeof(kind)]

    def _string(self, device: int, selector: str) -> str:
        text = next(iter(self._read(device, selector, ctypes.c_void_p)), None)
        if not text:
            return ""
        buffer = ctypes.create_string_buffer(512)
        self._text.CFStringGetCString(text, buffer, len(buffer), 0x08000100)  # UTF-8
        self._text.CFRelease(text)
        return buffer.value.decode(errors="replace")


class Outputs:
    """on_change: called when the sound goes to another speaker, whoever chose that."""

    def __init__(self, system=None, on_change=lambda: None):
        self._system = system or CoreAudio()
        self._on_change = on_change
        self._current = self._system.current()
        self._looked = 0.0
        self._known = {"chosen": None, "all": []}

    def as_dict(self) -> dict:
        """What the screen shows. Looks once per second, because the screen asks more often."""
        if time.monotonic() - self._looked > LOOK_EVERY:
            self._looked = time.monotonic()
            found, current = self._system.outputs(), self._system.current()
            self._known = {"chosen": found[current].id if current in found else None, "all": [output._asdict() for output in found.values()]}
        return self._known

    def choose(self, wanted: str):
        """wanted: the id of one of the outputs. Another one is refused."""
        device = next((device for device, output in self._system.outputs().items() if output.id == wanted), None)
        if device is None:
            raise ValueError(f"not an output: {wanted}")
        self._system.choose(device)
        self._looked = 0.0

    def follow(self):
        """Looks for a change in the background, for as long as the app runs."""
        threading.Thread(target=self._keep_looking, daemon=True).start()

    def _keep_looking(self):
        while True:
            time.sleep(FOLLOW_EVERY)
            self.look_for_change()

    def look_for_change(self):
        before, self._current = self._current, self._system.current()
        if self._current != before:
            self._on_change()
