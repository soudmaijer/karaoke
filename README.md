# Karaoke

Zing mee met elk nummer in Spotify. De app haalt de zang er live uit en toont de songtekst in de browser, waarbij de
woorden meekleuren met de zang. Er wordt geen audio opgeslagen.

## Starten

Nodig: een Mac met Apple-chip, de Spotify-app, [uv](https://docs.astral.sh/uv/) en de Xcode Command Line Tools (`swiftc`).

    ./run.sh                 # start de app en opent http://127.0.0.1:8765
    ./run.sh --no-browser    # opent het scherm niet
    uv run pytest            # tests

De eerste keer haalt de app zijn modellen op (het grootste is 1,2 GB). macOS vraagt dan ook toestemming om systeemaudio
op te nemen en om Spotify te bedienen. Blijft de status op "stil" staan, geef je terminal dan toegang via
Systeeminstellingen > Privacy en beveiliging > Schermopname en systeemaudio.

Speel daarna een nummer in Spotify. Stop de app met Ctrl-C; Spotify is dan weer gewoon te horen.

## Zingen

1. **Klaarzetten.** Een balk loopt van 0 tot 100%. De app luistert eerst vooruit: 7 seconden bij een bekend nummer, 20 bij
   een nieuw nummer. Het geluid loopt dus achter op Spotify, en de tekst volgt het geluid dat je hoort.
2. **Aftellen.** Begint de zang na 5 seconden of later, dan verschijnt: Ben je klaar? Keel gesmeerd? Let's go!
3. **Zingen.** De volgende zin wordt een seconde van tevoren wit. De kleur loopt per woord mee met de zang.

Pauzeren in Spotify hoor je binnen een seconde. Kies je een ander nummer, dan stopt het oude en wordt het nieuwe
klaargezet. Rechtsboven staat of er een songtekst is gevonden. Zonder songtekst speelt de muziek gewoon door.

Loopt de tekst niet gelijk, stel hem dan bij met de pijltjes links en rechts.

### Mengpaneel

| Knop | Werking |
|---|---|
| Zang | Hoeveel je van de hoofdzanger hoort: 0% is weg, 100% is het origineel |
| Koortjes | Hetzelfde voor de stemmen aan de zijkanten van het geluid |
| Duet | De computer zingt de eerste regel (of twee regels) met de originele zang, jij de volgende |

In een duet zijn op jouw beurt alle stemmen weg en tellen de schuiven niet mee. Weet de app niet waar de volgende zin begint,
dan zingt de computer door. Met de chevron of de toets M verberg je het paneel, en haal je het weer terug.

### Voorbereiden

De app leert een nummer terwijl het speelt. Voor een feestje kan dat vooraf:

1. Zet een afspeellijst aan in Spotify en zet "Autoplay" uit. Anders speelt Spotify na de lijst zelf gekozen nummers.
2. Klik op Voorbereiden. De app luistert de lijst stil door en toont per nummer het resultaat.
3. Aan het einde van de lijst stopt hij. Kies een nummer om te zingen.

Dat duurt even lang als de lijst zelf. Nummers die al helemaal gehoord zijn of geen songtekst hebben, slaat hij over.
Verzoeknummers werken ook zonder voorbereiding.

## Hoe het werkt

```
Spotify --> capture --> separator --> loudness/mix --> speaker
   |        (dempt       (Demucs:         ^
   |        Spotify)     muziek + zang)   | schuiven, duet
   |                        |
   |                        v zang
   |                     words + matching --> songs/ (geleerde tijden)
   v                        ^      |
 spotify --> lyrics --------+      v
 (positie)   (LRCLIB)            screen (browser)
```

1. `capture` vangt het geluid van Spotify op en dempt de app zelf.
2. Demucs splitst elke seconde in muziek en zang.
3. LRCLIB levert de songtekst, meestal met een tijd per regel. Die tijden zitten er soms seconden naast, en ontbreken soms.
4. Een spraakmodel luistert naar de zang en zoekt wanneer elk woord klinkt. Dat stuurt de tekst voortdurend bij.
5. Speler en scherm gebruiken dezelfde klok, zodat tekst en geluid gelijk lopen.

### Bestanden

| Bestand | Taak |
|---|---|
| `karaoke.py` | Verbindt alles |
| `capture.swift` | Vangt het geluid van een app op en dempt die app |
| `audio.py` | Opvangen, buffer, afspelen en opnieuw beginnen na een onderbreking |
| `separator.py` | Haalt de zang eruit met Demucs (`htdemucs`) |
| `loudness.py` | Mengt muziek, zang en koortjes, op het volume van het origineel |
| `spotify.py` | Koppelt nummer en positie aan het opgevangen geluid |
| `transitions.py` | Merkt pauze, een ander nummer en doorspoelen |
| `lyrics.py` | Zoekt songteksten bij LRCLIB |
| `words.py`, `matching.py` | Bepalen wanneer elk woord gezongen wordt |
| `duet.py` | Bepaalt wie er aan de beurt is |
| `prepare.py` | Luistert een afspeellijst vooraf stil door |
| `songbook.py` | Bewaart wat per nummer geleerd is |
| `screen.py`, `screen.html` | Het scherm, alleen bereikbaar op deze computer |

### Wat wordt bewaard

- `songs/*.json`: songtekst, verschuiving en de tijd van elk herkend woord. Daardoor werkt een bekend nummer ook zonder
  internet.
- `songs/*.npz`: wat het spraakmodel verstond en hoe hard de zang was. Geen audio.
- `levels.json`: de stand van het mengpaneel.

Klopt een nummer niet, verwijder dan zijn bestanden in `songs/` en speel het opnieuw.

Naar buiten gaan alleen artiest, titel, album en duur, naar LRCLIB. Het geluid wordt op de Mac zelf verwerkt.

## Als er iets misgaat

De app is gemaakt om vanzelf verder te gaan als Spotify opnieuw start, het geluid naar een ander apparaat gaat, de Mac heeft
geslapen of LRCLIB onbereikbaar is. Een tweede keer starten opent alleen het scherm.

## Licentie

De code valt onder de [MIT-licentie](LICENSE). Het spraakmodel (`MahmoudAshraf/mms-300m-1130-forced-aligner`), dat de app
zelf ophaalt, mag alleen niet-commercieel worden gebruikt (CC-BY-NC).
