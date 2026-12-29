from karaoke.lyrics.songbook import SongBook
from karaoke.lyrics.year import Years, first_year
from karaoke.spotify.timeline import Track


def track(title, artist="André Hazes"):
    return Track(id="a", title=title, artist=artist, album="", duration=200)


def release(year, title="Bloed, Zweet en Tranen", artist="Andre Hazes"):
    return {"trackName": title, "artistName": artist, "releaseDate": f"{year}-01-01T12:00:00Z"}


def test_the_earliest_year_counts_not_that_of_a_later_album():
    assert first_year([release(2008), release(2002), release(2002), release(2008)], track("Bloed, zweet en tranen - Remastered 2011")) == 2002


def test_one_strange_year_is_ignored():
    assert first_year([release(1966), release(2002), release(2002)], track("Bloed, zweet en tranen")) == 2002
    assert first_year([release(2002)], track("Bloed, zweet en tranen")) == 2002  # better than nothing


def test_another_song_or_singer_does_not_count():
    others = [release(1981, title="Zij gelooft in mij")] * 2 + [release(1990, artist="Someone Else")] * 2
    assert first_year(others, track("Bloed, zweet en tranen")) is None


def test_the_year_is_remembered_and_an_error_is_no_problem(tmp_path):
    def offline(_track):
        raise OSError("no internet")

    years = Years(SongBook(tmp_path), search=offline)
    years._load(track("Bloed, zweet en tranen"))
    assert years.get("a") is None
    Years(SongBook(tmp_path), search=lambda _track: [release(2002)])._load(track("Bloed, zweet en tranen"))
    assert Years(SongBook(tmp_path), search=offline).get("a") == 2002
