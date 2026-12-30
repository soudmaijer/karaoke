import time
from types import SimpleNamespace

import numpy as np

from karaoke.sound.audio import BUFFER, Hop, Player
from karaoke.sound.loudness import Levels
from karaoke.sound.separator import SAMPLE_RATE
from karaoke.spotify.timeline import Sample, Timeline, Track
from karaoke.spotify.transitions import Playback

SONG = Track(id="a", title="A", artist="X", album="", duration=100)
NEXT = Track(id="b", title="B", artist="X", album="", duration=100)
NOW = SimpleNamespace(outputBufferDacTime=0, currentTime=0)


def hop(second, wait_for=0, value=0.5):
    frames = np.ones((SAMPLE_RATE, 5), np.float32)
    frames[:, :4] = value
    return Hop(second, frames, wait_for)


def play(player, seconds=1.0):
    out = np.zeros((int(seconds * SAMPLE_RATE), 2), np.float32)
    player.callback(out, len(out), NOW, None)
    return float(np.abs(out).max())


def test_unknown_song_waits_for_a_bigger_buffer(tmp_path):
    player = Player(Levels(memory=tmp_path / "levels.json"))
    for second in range(13):
        player.add(hop(second, wait_for=14 if second == 0 else 0))
        assert play(player) == 0
    assert 0.9 < player.buffered() <= 1
    player.add(hop(13))
    assert play(player) > 0
    assert player.buffered() is None


def test_song_that_was_chosen_replaces_the_old_one_at_once(tmp_path):
    player = Player(Levels(memory=tmp_path / "levels.json"))
    for second in range(BUFFER):
        player.add(hop(second))
    assert play(player, 0.5) > 0
    player.skip_to(20.0)
    player.add(hop(20.0, wait_for=BUFFER))
    assert play(player) == 0
    assert player.buffered() < 0.5
    assert 20 < player.audible_second(time.time()) <= 21


def test_a_song_after_a_normal_ending_lets_the_old_one_finish(tmp_path):
    player = Player(Levels(memory=tmp_path / "levels.json"))
    for second in range(BUFFER):
        player.add(hop(second))
    player.add(hop(BUFFER, wait_for=14))
    assert play(player, BUFFER) > 0
    assert play(player) == 0 and player.buffered() is not None


def timeline(*samples):
    result = Timeline()
    for second, position, playing, track in samples:
        result.add(Sample(second=second, position=position, playing=playing, track=track))
    return result


def test_pause_is_heard_at_once_and_continues_where_it_stopped(tmp_path):
    player = Player(Levels(memory=tmp_path / "levels.json"))
    for second in range(BUFFER):
        player.add(hop(second))
    play(player, 0.5)
    player.paused = True
    play(player, 0.05)  # fades out
    stopped_at = player.second
    assert play(player) == 0
    assert player.second == stopped_at
    player.paused = False
    assert play(player) > 0


def test_choosing_another_song_is_quiet_at_once(tmp_path):
    player = Player(Levels(memory=tmp_path / "levels.json"))
    for second in range(BUFFER):
        player.add(hop(second))
    play(player, 0.5)
    player.hush()
    play(player, 0.05)
    assert play(player) == 0
    player.skip_to(20.0)
    assert not player.silent


def test_playback_leaves_out_the_pause():
    playback = Playback(timeline((0, 10, True, SONG), (1.4, 11.3, False, SONG), (5, 11.3, False, SONG), (5.7, 11.5, True, SONG)))
    assert playback.look(0, 1).starts == "a"
    paused = playback.look(1, 2)
    assert (paused.begin, round(paused.end, 1), paused.starts) == (1, 1.3, None)
    assert playback.look(2, 3) is None
    resumed = playback.look(5, 6)
    assert (round(resumed.begin, 1), resumed.end, resumed.starts) == (5.5, 6, None)


def test_playback_tells_a_choice_from_a_normal_ending():
    def second_part(*samples):
        playback = Playback(timeline(*samples))
        playback.look(0, 1)
        return playback.look(1, 2)

    assert second_part((0, 10, True, SONG)).starts is None
    assert second_part((0, 10, True, SONG), (1.6, 0.2, True, NEXT)).chosen
    ended = second_part((0, 98.5, True, SONG), (1.6, 0.2, True, NEXT))
    assert ended.starts == "b" and not ended.chosen
    assert second_part((0, 10, True, SONG), (1.5, 60, True, SONG)).chosen
    assert second_part((0, 10, False, SONG), (1.5, 60, True, SONG)).chosen


def test_the_meter_shows_what_is_heard_now_and_falls_afterwards(tmp_path):
    player = Player(Levels(memory=tmp_path / "levels.json"))
    for second in range(BUFFER):
        player.add(hop(second))
    before = time.time()
    play(player, 0.5)
    assert player.loudness(before - 1) == (0, 0)  # made already, but not heard yet
    left, right = player.loudness(before + 0.4)
    assert left > 0 and right > 0
    assert max(player.loudness(before + 3)) < 0.01 * left


def test_sound_that_came_too_late_is_counted(tmp_path):
    player = Player(Levels(memory=tmp_path / "levels.json"))
    out = np.zeros((512, 2), np.float32)
    player.callback(out, 512, NOW, SimpleNamespace(output_underflow=True))
    assert player.dropouts == 1


def test_a_speaker_that_is_behind_without_saying_so_per_block(tmp_path):
    player = Player(Levels(memory=tmp_path / "levels.json"))
    for second in range(BUFFER):
        player.add(hop(second))
    player.device_latency = 2.0  # AirPlay: macOS knows this, but gives 0 with every block of sound
    for _block in range(8):
        play(player, seconds=0.5)
    assert 1.4 < player.audible_second(time.time()) < 1.6  # the last block starts at 3.5


def test_the_meter_waits_for_a_speaker_that_is_behind(tmp_path, monkeypatch):
    player = Player(Levels(memory=tmp_path / "levels.json"))
    for second in range(BUFFER):
        player.add(hop(second))
    player.device_latency = 2.0  # AirPlay
    begin = time.time()
    for block in range(25):
        monkeypatch.setattr(time, "time", lambda now=begin + block / 10: now)
        play(player, seconds=0.1)
    assert player.loudness(begin + 1.9) == (0, 0)
    assert min(player.loudness(begin + 2.4)) > 0.01  # what was made 2 seconds before


def test_a_song_waits_in_silence_for_the_countdown(tmp_path):
    asked = []
    player = Player(Levels(memory=tmp_path / "levels.json"), lead_in=lambda track_id: asked.append(track_id) or 1.5)
    player.add(hop(0)._replace(opens="a"))
    for second in range(1, BUFFER + 1):
        player.add(hop(second))
    assert play(player) == 0  # one second of silence
    now = time.time()
    assert asked == ["a"] and player.hold.length == 1.5
    assert 0 < player.audible_second(now) < 1  # the screen shows the song that is coming
    assert -1.6 < player.audible_second(now) - player.before_song(now) < -0.4
    assert play(player, seconds=0.4) == 0
    assert play(player, seconds=0.4) > 0  # and then the music, from its first moment
    assert abs(player.second - 0.3) < 0.01
    later = player.hold.end + 0.2
    assert abs(player.audible_second(later) - player.before_song(later) - 0.2) < 0.01


def test_choosing_another_song_ends_the_silence(tmp_path):
    player = Player(Levels(memory=tmp_path / "levels.json"), lead_in=lambda track_id: 5.0)
    player.add(hop(0)._replace(opens="a"))
    for second in range(1, 2 * BUFFER):
        player.add(hop(second))
    assert play(player) == 0
    player.skip_to(3)
    assert play(player) > 0 and not player.before_song(time.time())


def test_a_song_opens_where_it_begins_and_not_halfway():
    timeline = Timeline()
    timeline.add(Sample(second=0, position=98.0, playing=True, track=SONG))
    timeline.add(Sample(second=2.6, position=0.1, playing=True, track=NEXT))
    playback = Playback(timeline)
    playback.look(0, 1), playback.look(1, 2)
    part = playback.look(2, 3)
    assert part.starts == "b" and abs(part.opening - 2.5) < 1e-6  # the first half second is still the song before it
    halfway = Timeline()
    halfway.add(Sample(second=0, position=40.0, playing=True, track=SONG))
    assert Playback(halfway).look(0, 1).opening is None


def test_after_waiting_the_song_before_it_is_not_shown_again(tmp_path):
    player = Player(Levels(memory=tmp_path / "levels.json"), lead_in=lambda track_id: 1.0 if track_id == "a" else 0.0)
    player.device_latency = 2.0
    for second in range(10, 10 + BUFFER):
        player.add(hop(second)._replace(opens="a" if second == 10 else None))
    play(player, seconds=0.1)
    now = time.time()
    assert player.audible_second(now) >= 10  # what was before second 10 is another song
    assert -3.1 < player.audible_second(now) - player.before_song(now) - 10 < -2.9  # 1 second of silence, and 2 of AirPlay
    player.skip_to(30)
    for second in range(30, 30 + BUFFER):
        player.add(hop(second, wait_for=BUFFER if second == 30 else 0))  # halfway a song
    play(player, seconds=0.1)
    assert player.audible_second(time.time()) == 30 and player.hold is None


def test_on_airplay_the_next_song_is_shown_when_it_is_heard(tmp_path):
    player = Player(Levels(memory=tmp_path / "levels.json"))
    player.device_latency = 2.0
    for second in range(2 * BUFFER):  # the next song starts at 1, and enough is ready to go on without waiting
        player.add(hop(second, wait_for=BUFFER if second == 1 else 0)._replace(opens="b" if second == 1 else None))
    play(player, seconds=1.0)
    play(player, seconds=0.1)
    now = time.time()
    assert player.second > 1
    assert player.audible_second(now) < 1 and not player.before_song(now)  # the end of the song before it still has to sound
    assert abs(player.audible_second(now + 2) - player.before_song(now + 2) - 1) < 0.1


def test_on_airplay_a_song_that_still_has_to_get_ready_is_not_shown_too_early(tmp_path):
    player = Player(Levels(memory=tmp_path / "levels.json"))
    player.device_latency = 2.0
    for second in range(BUFFER):
        player.add(hop(second))
    player.add(hop(BUFFER, wait_for=20)._replace(opens="b"))  # an unknown song: it waits for more
    play(player, seconds=BUFFER)
    play(player, seconds=0.1)
    now = time.time()
    assert player.audible_second(now) < BUFFER and player.buffered() is None  # the last 2 seconds still have to sound
    assert player.audible_second(now + 2.2) > BUFFER  # and then the song that is coming
    player.skip_to(BUFFER)
    assert player.audible_second(now) >= BUFFER and player.buffered() is not None  # someone chose it: at once


def test_after_a_gap_in_the_capture_the_song_goes_on(tmp_path):
    """While the capture started again, Spotify played on. That is not someone moving to another place in the song."""
    timeline = Timeline()
    timeline.add(Sample(second=0, position=40.0, playing=True, track=SONG))
    playback = Playback(timeline)
    playback.look(0, 1)
    after = playback.look(5, 6)
    assert after is not None and not after.chosen and after.starts is None
    timeline.add(Sample(second=9, position=80.0, playing=True, track=SONG))
    assert playback.look(9, 10).chosen  # and this is


def test_moving_to_another_place_during_a_pause_is_still_noticed():
    timeline = Timeline()
    timeline.add(Sample(second=0, position=40.0, playing=True, track=SONG))
    timeline.add(Sample(second=1, position=41.0, playing=False, track=SONG))
    timeline.add(Sample(second=11, position=70.0, playing=True, track=SONG))
    playback = Playback(timeline)
    playback.look(0, 1)
    assert playback.look(11, 12).chosen
