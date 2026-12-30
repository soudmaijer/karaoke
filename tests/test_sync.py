from karaoke.lyrics.lrclib import best_match, parse_lrc
from karaoke.spotify.timeline import Sample, Timeline, Track
from karaoke.spotify.transitions import commands_for_next, commands_for_restart

SONG = Track(id="a", title="A", artist="X", album="", duration=100)
NEXT = Track(id="b", title="B", artist="X", album="", duration=100)


def timeline(*samples):
    result = Timeline()
    for second, position, playing, track in samples:
        result.add(Sample(second=second, position=position, playing=playing, track=track))
    return result


def test_position_follows_the_audio_that_is_heard():
    assert timeline((10, 60, True, SONG)).at(12.5) == (SONG, 62.5, True)


def test_nothing_known_before_the_first_sample():
    assert timeline((10, 60, True, SONG)).at(9) is None


def test_pause_holds_the_position():
    assert timeline((10, 60, True, SONG), (11, 61, False, SONG)).at(15) == (SONG, 61, False)


def test_seek_and_track_change_apply_only_once_heard():
    line = timeline((10, 60, True, SONG), (11, 20, True, SONG), (12, 0, True, NEXT))
    assert line.at(10.5) == (SONG, 60.5, True)
    assert line.at(11.5) == (SONG, 20.5, True)
    assert line.at(12.5) == (NEXT, 0.5, True)


def test_lrc_lines_are_parsed_and_sorted():
    assert parse_lrc("[ar:X]\n[01:02.50] twee\n[00:01.00][02:00.00] een\n[00:05.00]") == [
        {"time": 1.0, "text": "een"}, {"time": 5.0, "text": ""},
        {"time": 62.5, "text": "twee"}, {"time": 120.0, "text": "een"},
    ]


def test_another_version_of_the_song_is_rejected():
    results = [{"syncedLyrics": "live", "duration": 130}, {"syncedLyrics": None, "duration": 100}]
    assert best_match(results, 100) is None
    assert best_match([*results, {"syncedLyrics": "studio", "duration": 101}], 100) == "studio"


def test_section_labels_are_skipped():
    labels = ["Refrain:", "Refrein", "[Chorus]", "(Refrein 2x)", "Couplet 2:", "Verse 1", "[Stef]"]
    assert parse_lrc("\n".join(f"[00:0{i}.00] {label}" for i, label in enumerate(labels))) == []


def test_words_after_a_label_and_ordinary_words_stay():
    texts = [line["text"] for line in parse_lrc(
        "[00:01.00] Refrein: Op mijn woonboot\n[00:02.00] Solo dans ik door\n[00:03.00] Versier de zaal\n[00:04.00] (Oh oh)")]
    assert texts == ["Op mijn woonboot", "Solo dans ik door", "Versier de zaal", "(Oh oh)"]


def test_next_does_not_skip_a_song_that_spotify_already_started():
    assert commands_for_next(heard=SONG, playing=SONG) == ["next track", "play"]
    assert commands_for_next(heard=SONG, playing=NEXT) == ["set player position to 0", "play"]
    assert commands_for_next(heard=None, playing=NEXT) == ["next track", "play"]


def test_restart_goes_back_to_the_song_that_is_heard():
    assert commands_for_restart(heard=SONG, playing=SONG) == ["set player position to 0", "play"]
    assert commands_for_restart(heard=SONG, playing=NEXT) == ["set player position to 0", "previous track", "play"]
    assert commands_for_restart(heard=None, playing=NEXT) == ["set player position to 0", "play"]


def test_a_line_with_only_a_note_is_a_break():
    texts = [line["text"] for line in parse_lrc("[00:01.00] ♪\n[00:02.00] ♪ La la ♪\n[00:03.00] ...\n[00:04.00] 99")]
    assert texts == ["", "La la", "", "99"]
