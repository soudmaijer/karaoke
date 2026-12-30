from karaoke.lyrics.songbook import SongBook


def test_a_note_in_lyrics_that_were_saved_before_is_a_break(tmp_path):
    lines = [{"time": 1.0, "text": "hello"}, {"time": 5.0, "text": "♪"}, {"time": 9.0, "text": "♪ again"}]
    SongBook(tmp_path).update("a", lines=lines, words={0: {0: [1.0, 1.5]}, 1: {0: [5.0, 6.0]}, 2: {1: [9.0, 9.5]}})
    song = SongBook(tmp_path).get("a")
    assert [line["text"] for line in song["lines"]] == ["hello", "", "♪ again"]  # the same words, so their numbers still fit
    assert set(song["words"]) == {0, 2}
