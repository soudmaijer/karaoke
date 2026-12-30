import sys

import pytest

from karaoke.sound.outputs import CoreAudio, Output, Outputs


class FakeSystem:
    def __init__(self):
        self.device, self.looked, self.volumes = 7, 0, {7: 75, 9: None}

    def outputs(self):
        self.looked += 1
        return {7: Output("mac", "MacBook Pro"), 9: Output("jbl", "JBL Flip 7")}

    def current(self):
        return self.device

    def volume(self, device):
        return self.volumes[device]

    def set_volume(self, device, percent):
        self.volumes[device] = percent

    def choose(self, device):
        self.device = device


def test_an_output_is_chosen_by_its_id():
    system = FakeSystem()
    outputs = Outputs(system)
    assert outputs.as_dict() == {"chosen": "mac", "volume": 75, "all": [{"id": "mac", "name": "MacBook Pro"}, {"id": "jbl", "name": "JBL Flip 7"}]}
    outputs.choose("jbl")
    assert system.device == 9 and outputs.as_dict()["chosen"] == "jbl"


def test_an_output_that_is_not_there_is_refused():
    system = FakeSystem()
    with pytest.raises(ValueError):
        Outputs(system).choose("sonos")
    assert system.device == 7
    system.device = 12  # just disconnected
    assert Outputs(system).as_dict()["chosen"] is None


def test_macos_is_not_asked_every_time():
    system = FakeSystem()
    outputs = Outputs(system)
    for _ in range(5):
        outputs.as_dict()
    assert system.looked == 1


def test_the_volume_is_that_of_the_speaker_that_is_on():
    system = FakeSystem()
    outputs = Outputs(system)
    outputs.set_volume(40)
    assert system.volumes == {7: 40, 9: None} and outputs.as_dict()["volume"] == 40
    outputs.choose("jbl")
    assert outputs.as_dict()["volume"] is None  # not every speaker lets macOS do this
    with pytest.raises(ValueError):
        outputs.set_volume(101)


def test_macos_answers():
    system = CoreAudio()
    for output in system.outputs().values():  # a Mac without any output is possible too
        assert output.id and output.name
    assert system.current() is None or isinstance(system.current(), int)


def test_a_change_of_output_is_noticed_once():
    system, changes = FakeSystem(), []
    outputs = Outputs(system, on_change=lambda: changes.append(system.device))
    outputs.look_for_change()
    assert changes == []
    system.device = 9  # in the sound menu of macOS, or because the speaker went off
    outputs.look_for_change()
    outputs.look_for_change()
    assert changes == [9]


@pytest.mark.skipif(sys.platform != "darwin", reason="asks macOS")
def test_an_app_that_is_not_there_is_not_heard():
    assert not CoreAudio().is_heard("com.example.not-there")
