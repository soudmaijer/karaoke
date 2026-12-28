# Karaoke-proef

Speelt Spotify af zonder zang, met meelopende songtekst in de browser. Er wordt geen audio opgeslagen.

    ./run.sh                 # zang helemaal weg
    ./run.sh --no-browser    # tekstscherm niet openen (http://127.0.0.1:8765)
    uv run pytest            # tests

Start eerst een nummer in Spotify. Stop met Ctrl-C; Spotify is dan weer gewoon te horen.

macOS vraagt de eerste keer toestemming om systeemaudio op te nemen en om Spotify uit te lezen. Blijft de
status op "stil" staan, geef je terminal dan toegang via Systeeminstellingen > Privacy en beveiliging >
Schermopname en systeemaudio.

Het geluid loopt ruim 8 seconden achter op Spotify, en ruim 20 bij een nummer dat de app nog niet kent. Op het scherm
loopt dan een buffer vol van 0 tot 100%. De tekst volgt het geluid dat uit de speaker komt. Loopt hij
bij een nummer niet gelijk, stel hem dan bij met de pijltjes links en rechts.

Aan het begin van een nummer telt het scherm af: Ben je klaar? Keel gesmeerd? Let's go!

In een duet zingt de computer de eerste regel met de originele zang en jij de volgende. Kies dat in het mengpaneel
rechtsonder. Met de toets M verberg je dat paneel, en haal je het weer terug.
Op jouw beurt zijn alle stemmen weg, ook de koortjes. De schuiven gelden alleen zonder duet.

## Onthouden

De app leert een nummer terwijl het speelt: songtekst, verschuiving en de tijd van elk herkend woord komen in `songs/`. Daar staat ook wat het
spraakmodel hoorde en hoe hard de zang was (`.npz`, geen audio), om verbeteringen op echte nummers te testen.
De volgende keer zijn die vanaf het begin bekend, ook zonder internet. Klopt een nummer niet, verwijder dan het bestand in `songs/` en speel het opnieuw.

## Voorbereiden

Zet voor een feestje een afspeellijst aan in Spotify en klik onderin het scherm op Voorbereiden. De app luistert de lijst
stil door en leert elk nummer. Dat duurt even lang als de lijst zelf; nummers die al helemaal gehoord zijn of geen songtekst
hebben, slaat hij over. Aan het einde van de lijst stopt hij. Zet in Spotify wel "Autoplay" uit, anders speelt Spotify na de
lijst zelf gekozen nummers. Verzoeknummers werken ook zonder voorbereiding.

## Herstellen

De app gaat vanzelf verder als Spotify opnieuw start, het geluid naar een ander apparaat gaat, de Mac heeft geslapen of
LRCLIB even niet bereikbaar is. Een tweede keer starten opent alleen het scherm.

## Onderdelen

- `capture.swift`: vangt het geluid van een app op en dempt die app.
- `audio.py`: opvangen en afspelen, en opnieuw beginnen na een onderbreking.
- `separator.py`: haalt de zang eruit met Demucs (`htdemucs`), per seconde.
- `loudness.py`: mengt muziek, zang en koortjes volgens de schuiven (`levels.json`), op het volume van het origineel.
- `spotify.py`: koppelt nummer en positie in Spotify aan het opgevangen geluid.
- `lyrics.py`: zoekt songteksten met tijden bij LRCLIB (artiest, titel, album en duur worden verstuurd).
- `words.py`, `matching.py`: zoeken met een spraakmodel wanneer elk woord gezongen wordt. Het model (MMS, 1,2 GB, licentie
  alleen voor niet-commercieel gebruik) wordt de eerste keer opgehaald en draait lokaal.
- `transitions.py`: merkt dat er een ander nummer begint of dat iemand doorspoelt.
- `prepare.py`: luistert een afspeellijst vooraf stil door.
- `duet.py`: bepaalt wie er aan de beurt is.
- `songbook.py`: bewaart wat per nummer geleerd is.
- `screen.py`, `screen.html`: het tekstscherm, alleen bereikbaar op deze computer.
- `karaoke.py`: verbindt alles.
