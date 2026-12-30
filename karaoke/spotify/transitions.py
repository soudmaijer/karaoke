"""Follows what Spotify does: pause, another song, or a jump to another place in the song."""

from typing import NamedTuple

NATURAL_END = 4  # seconds before the end of a song from which the next one counts as its normal successor
JUMP = 1.5  # seconds
BEGINNING = 1.0  # seconds into a song that still count as its beginning


class Part(NamedTuple):
    """The part of a stretch of captured audio in which Spotify really played."""

    begin: float
    end: float
    starts: str | None = None  # track id, when a song starts here or continues at another place
    chosen: bool = False  # by a person, instead of the song before it just ending
    opening: float | None = None  # the second at which the song starts from its beginning


def is_chosen(old, old_position: float, new, new_position: float) -> bool | None:
    """None when the song just continues, False when it follows on the song before it, True when a person chose it."""
    if old.id != new.id:
        return old_position < old.duration - NATURAL_END
    return True if abs(new_position - old_position) > JUMP else None


def is_ahead(heard, playing) -> bool:
    """Spotify runs ahead of what is heard, so near the end of a song it already plays the next one."""
    return heard is not None and playing is not None and heard.id != playing.id


def up_next(heard, playing) -> dict | None:
    """The song after the one that is heard, for as long as Spotify plays it already. Before that, Spotify does not tell."""
    return {"title": playing.title, "artist": playing.artist} if is_ahead(heard, playing) else None


def commands_for_next(heard, playing) -> list[str]:
    return ["set player position to 0" if is_ahead(heard, playing) else "next track", "play"]


def commands_for_restart(heard, playing) -> list[str]:
    """Back to the start of the song that is heard. From the start of a song, "previous track" goes to the one before it."""
    return ["set player position to 0", *(["previous track"] if is_ahead(heard, playing) else []), "play"]


class Playback:
    """Remembers where the last played audio ended, to notice when the next does not connect to it."""

    def __init__(self, timeline):
        self._timeline = timeline
        self._last = None  # (track, position)
        self._last_end = 0.0  # second of captured audio that belongs to it

    def look(self, begin: float, end: float) -> Part | None:
        """None when nothing played between these two seconds of captured audio."""
        before, after = self._timeline.at(begin), self._timeline.at(end)
        if after is None or not (after[2] or (before and before[2])):
            return None
        track, position, playing = after
        if not playing:  # paused somewhere in this stretch
            old, old_position, _playing = before
            if old.id != track.id or not 0 < position - old_position <= end - begin:
                return None
            end = begin + position - old_position
        start = begin
        if before is None or before[0].id != track.id:
            start = max(begin, end - position)
        elif not before[2]:  # started again somewhere in this stretch
            start = min(end, max(begin, end - max(0.0, position - before[1])))

        last, self._last = self._last, (track, position)
        gap, self._last_end = start - self._last_end, end
        chosen = True if last is None else is_chosen(*last, track, position - (end - start))
        if chosen and last:  # unless the capture was interrupted, and Spotify simply played on
            chosen = is_chosen(last[0], last[1] + gap, track, position - (end - start))
        if chosen is None:
            return Part(start, end)
        first, opening = start if chosen else begin, end - position
        return Part(first, end, starts=track.id, chosen=chosen, opening=max(first, opening) if opening > first - BEGINNING else None)
