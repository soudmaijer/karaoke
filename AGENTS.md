# AGENTS.md

Context voor wie (mens of agent) aan deze app werkt. Hoe je de app gebruikt en welk bestand wat doet, staat in
[README.md](README.md).

## Doel

Karaoke met elk nummer uit Spotify, ook verzoeknummers die de app nooit eerder hoorde. De zang gaat er live uit en de tekst
loopt per woord mee. Drie eisen wegen het zwaarst:

1. **Tekst en geluid lopen gelijk.** Vertraging is geen probleem, zolang de tekst bij het hoorbare geluid past.
2. **De tekst blijft rustig.** Niet heen en weer springen, niet te vroeg beginnen, niet doorlopen in een stilte en niet blijven
   hangen op muziek zonder zang.
3. **De app herstelt zelf.** Tijdens een feestje kijkt niemand naar een terminal.

## Werkafspraken

- Antwoord in het Nederlands, kort en in gewone taal. Code, commentaar, tests en commits zijn in het Engels. Schermteksten zijn
  Nederlands. Gebruik geen gedachtestreepjes (em-dashes).
- Houd code eenvoudig en leesbaar. Voeg geen webframework of bouwstap toe: het scherm is een los `screen.html`.
- Commit en push alleen als de gebruiker erom vraagt, met Conventional Commits. De repository op GitHub is openbaar.
- Reproduceer een fout voordat je hem oplost, en leg hem vast in een test. Draai `uv run pytest -q` voor elke commit.
- Sla nooit audio op. Stuur alleen artiest, titel, album en duur naar buiten, met een algemene User-Agent.
- Commit `songs/`, `levels.json` en de binary `capture` niet; ze staan in `.gitignore`.

### De app draait vaak terwijl je werkt

- `screen.html` wordt per verzoek van schijf gelezen: verversen met Cmd+R is genoeg. Wijzig je de vorm van `/state`, dan past een
  ververste pagina pas weer na een herstart van de server.
- Python-wijzigingen vragen een herstart. Dat stopt de muziek en vult de buffer opnieuw, dus wacht op een pauze of het einde van
  het nummer.
- Stop met SIGTERM of Ctrl-C, niet met SIGKILL. Dan blijft het geleerde bewaard en blijft Spotify niet gedempt.
- Bedien je Spotify voor een test, zeg dat dan vooraf en zet nummer, positie en pauze terug.

## Kernbegrippen

- **Seconde van het opgevangen geluid** is de gemeenschappelijke tijdlijn. `Timeline` koppelt die aan nummer en positie in
  Spotify, `Player.audible_second` zegt welke seconde nu uit de speaker komt. Reken altijd hierlangs, nooit met de huidige
  positie van Spotify.
- **Hop**: een seconde geluid. Demucs krijgt daarna nog een seconde vooruitblik.
- **Buffer**: `BUFFER` (7) voor bekende nummers, `BUFFER_UNKNOWN` (20) voor onbekende. Het spraakmodel verstaat woorden pas goed
  als het ook hoort wat erna komt. Een nummer is bekend als van minstens 60% van de regels woordtijden bewaard zijn.
- **Timed / niet timed**: LRCLIB geeft songteksten met of zonder regeltijden. Zonder tijden leidt `time_lyrics` ze af uit de zang.
  Is het nummer vanaf het begin (bijna) helemaal gehoord, dan wordt het daarna een gewone tekst met tijden.
- **Shift**: hoeveel later een nummer gezongen wordt dan LRCLIB zegt.
- **Gemompelde regel** (`mumbled`): er wordt gezongen, maar het model verstaat het niet. De regel krijgt een heel stuk zang
  toegewezen en de woorden worden daarover verdeeld.
- **Phrases / silences**: stukken met en zonder zang, afgeleid uit het volume van de zangtrack.
- **starts**: de beste begintijd per regel, berekend in Python (`duet.line_starts`). Scherm en duet gebruiken allebei deze waarden.

## Wat we geleerd hebben

### Songteksten

- LRCLIB is de enige bron. De tijden kunnen per regel tot 2 à 4 seconden afwijken, dus één verschuiving voor het hele nummer is
  niet genoeg.
- Het einde van een zin staat er bijna nooit in. Dat komt uit het geluid, met een maximum per woord en regel (`tidy`).
- Labels als "Refrein:" horen niet op het scherm en worden overgeslagen.
- Vooraf een nummer analyseren kan niet: Spotify geeft het geluid pas tijdens het afspelen. Daarom bestaat Voorbereiden.

### Woorden plaatsen

- Uitlijnen op alleen volume werkte niet: regels sprongen dan een hele zin verder. Het spraakmodel is nodig.
- Laat woorden overslaan toe. Een verplicht woord dat niet klinkt, trekt anders de rest van het refrein scheef.
- Zang en instrument zijn niet perfect gescheiden. Een trompet of een stil intro kan op zang lijken. `LOUD_AT_LEAST` vangt stille
  intro's, `tidy` begrenst uitgerekte regels, en los gevonden woorden ver van hun zin vervallen.
- Een regel die niet gehoord is, begint nooit in een stilte.
- De eerste seconden van een nummer zijn een gok. Het scherm loopt daarom niet mee zolang de buffer vult.
- Een heel nummer narekenen gebeurt in een apart proces. In het hoofdproces hapert het geluid.

### Geluid

- macOS verzwakt het opgevangen geluid naar gelang het aantal uitgangen (gemeten: 6 dB bij vier kanalen). `capture.swift`
  corrigeert dat. Klinkt het dun, meet dan eerst het niveau voordat je het filter verdenkt.
- `demucs-infer` laat een deel van de berekening op de CPU; `separator.py` zet het terug op de GPU.
- Pauze en een ander nummer moeten direct hoorbaar zijn, niet pas als de buffer leeg is.

### Keuzes van de gebruiker

- Aftellen gebeurt alleen aan het begin van een nummer, nooit halverwege, met drie zinnen in plaats van cijfers.
- De volgende zin wordt eerder wit dan geel.
- Alle zinnen van een nummer hebben dezelfde lettergrootte en passen op één regel. Alleen een extreem lange zin breekt af.
- De status toont alleen of er een songtekst is, zonder percentages of verschuiving.
- In een duet begint de computer. Op de beurt van de zanger zijn ook de koortjes weg. De computer klinkt kort uit rond zijn
  laatste woord: 2,2 seconden was te lang, abrupt stoppen te hard.
- Is onduidelijk waar de volgende zin begint, dan zingt de computer door. Stilte is erger dan een beurt te veel.
- Het mengpaneel staat rechtsonder, met verticale schuiven en de duetkeuze eronder, en is te verbergen.

## Testen

- De tests gebruiken nagemaakte letterkansen, tijdlijnen en geluidsblokken. Ze hebben geen Spotify, model of internet nodig.
- `songs/*.npz` bevat `scores`, `context` en `loudness` van echte nummers. Speel daarmee een probleem na door `time_lyrics` of
  `find_words` te voeren met alleen de eerste N seconden: zo zie je wat de app op dat moment wist.
- Het scherm test je in een browser door `fetch` te vervangen en `state` zelf te zetten.
- Lastige nummers om mee te controleren:

| Nummer | Waarom |
|---|---|
| Kip Moore, "High Hopes" | Geen regeltijden, slecht verstaanbaar refrein, stil intro van 11,5 s |
| Capital Cities, "Safe and Sound" | Instrumentale stukken, veel herhaling |
| Stef Ekkel, "De Woonboot" | Instrument lijkt op zang in het intro, lange stukken zonder zang |
| "Only Me" | Geen regeltijden, lange stiltes |

## Nog niet in het echt gecontroleerd

- Voorbereiden met een hele afspeellijst: overslaan, doorgaan en stoppen aan het einde.
- Wisselen van speaker of koptelefoon, en de slaapstand.
- De nieuwste begin- en eindtijden (stil intro, muziek zonder zang) op gehoor.

## Bekende beperkingen

- Alleen macOS, alleen Spotify, en alleen voor niet-commercieel gebruik door de licentie van het spraakmodel.
- Speel je een nummer zonder regeltijden opnieuw en maar gedeeltelijk, dan vervangt dat de eerder geleerde woordtijden.
