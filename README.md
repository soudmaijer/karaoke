# Karaoke-proef

Speelt Spotify af zonder zang, met meelopende songtekst in de browser. Er wordt geen audio opgeslagen.

    ./run.sh                 # zang helemaal weg
    ./run.sh --no-browser    # tekstscherm niet openen (http://127.0.0.1:8765)
    uv run pytest            # tests

Start eerst een nummer in Spotify. Stop met Ctrl-C; Spotify is dan weer gewoon te horen.

macOS vraagt de eerste keer toestemming om systeemaudio op te nemen en om Spotify uit te lezen. Blijft de
status op "stil" staan, geef je terminal dan toegang via Systeeminstellingen > Privacy en beveiliging >
Schermopname en systeemaudio.

Het geluid loopt ruim 8 seconden achter op Spotify. De tekst volgt het geluid dat uit de speaker komt. Loopt hij
bij een nummer niet gelijk, stel hem dan bij met de pijltjes links en rechts.

- `capture.swift`: vangt het geluid van een app op en dempt die app.
- `separator.py`: haalt de zang eruit met Demucs (`htdemucs`), per seconde.
- `spotify.py`: koppelt nummer en positie in Spotify aan het opgevangen geluid.
- `lyrics.py`: zoekt songteksten met tijden bij LRCLIB (artiest, titel, album en duur worden verstuurd).
- `words.py`: zoekt met een spraakmodel wanneer elk woord gezongen wordt. Het model (MMS, 1,2 GB, licentie alleen voor
  niet-commercieel gebruik) wordt de eerste keer opgehaald en draait lokaal. `shifts.json` bewaart per nummer de verschuiving.
- `loudness.py`: mengt muziek, zang en koortjes volgens de schuiven op het scherm (`levels.json`), op het volume van het origineel.
- `screen.py`, `screen.html`: het tekstscherm, alleen bereikbaar op deze computer.
- `karaoke.py`: verbindt alles en speelt het geluid af.
