# Karaoke

Sing along with any song in Spotify. The app removes the vocals live and shows the lyrics in the browser, colouring each word
as it is sung. No audio is saved.

![A duet: your line of Drunken Sailor is coloured word by word, with the mixer at the bottom right](docs/singing.png)

The interface is in Dutch or English. It starts in Dutch; choose English under "Taal" in the menu at the top right.

## Features

- **Any song in Spotify.** Also requests the app has never heard before.
- **No singer.** The vocals are removed live. Faders set how much you still hear of the lead and backing vocals.
- **Lyrics that follow the voice.** Every word is coloured as it is sung, and corrected while the song plays.
- **Effects.** Knobs for a filter and an echo, like on the mixer of a DJ.
- **Duets.** Take turns with the original singer, per line or per two lines.
- **Countdown.** You know exactly when to start.
- **It learns.** Every song it has heard starts faster and follows the voice better the next time.
- **Prepare a party.** It learns a whole playlist in silence beforehand.
- **Carries on by itself.** It is built to recover when Spotify restarts, the speaker changes or the internet is gone.
- **Dutch or English.** Choose the language in the menu.
- **Private.** The sound stays on your Mac and is never saved.

## Using it

### Singing

1. **Getting ready.** A bar runs from 0 to 100%. The app first listens ahead: 7 seconds for a song it knows, 20 for a new one.
   The sound is therefore behind Spotify, and the lyrics follow the sound you hear.
2. **Countdown.** When the singing starts after 5 seconds or more, the screen shows: "Are you ready? Warmed up? Let's go!"
   A bar below it runs empty until the moment you start.
3. **Singing.** The next line turns white one second ahead. The colour moves along with the voice, word by word.

Pausing in Spotify is heard within a second. When you choose another song, the old one stops and the new one is made ready. A
green dot before the title means lyrics were found; click the title for details. Without lyrics the music simply plays on.

If the lyrics are out of step, adjust them with the left and right arrow keys, or with Later and Earlier in the menu at the
top right.

![The countdown to Bohemian Rhapsody: Let's go!](docs/countdown.png)

### Mixer

| Control | What it does |
|---|---|
| Vocals | How much of the lead singer you hear: 0% is gone, 100% is the original |
| Backing | The same for the voices at the sides of the sound |
| Duet | The computer sings the first line (or two lines) with the original vocals, you sing the next |

Close the lock between the vocal faders to move them together, so one pull takes both out.

In a duet all voices are gone on your turn, and the faders do not apply. When the app does not know where the next line starts,
the computer sings on. The chevron or the M key hides the mixer and brings it back.

Drag the Filter knob down to keep only the low notes, or up for only the high ones. The Echo knob adds an echo. Double-click a knob to
turn it off. The Kill switch above a knob silences that effect at once, and brings it back with a second click.
The keys are F for the filter, E for the echo and M to show or hide the mixer. Both effects are off again when the app starts.

![The mixer with the filter and echo knobs](docs/effects.png)

### Preparing a playlist

The app learns a song while it plays. You can do that before a party:

![Preparing a playlist: the result per song](docs/preparing.png)

1. Start a playlist in Spotify and turn off Autoplay. Otherwise Spotify continues with songs of its own choice.
2. Open the menu at the top right and click Prepare. The app plays the list in silence and shows the result per song.
3. It stops at the end of the list. Choose a song to sing.

This takes as long as the list itself. Songs that were already worked out completely, or that have no lyrics, are skipped. Requests
also work without preparation.

## Getting started

    ./run.sh                 # starts the app and opens http://127.0.0.1:8765
    ./run.sh --no-browser    # does not open the screen
    uv run pytest            # tests

The first time, the app downloads its models (over 2 GB in total; one of them after the first complete song). macOS also asks for permission to record system audio and
to control Spotify. If the status in the terminal stays on "stil" (silent), give your terminal access in System Settings >
Privacy & Security > Screen & System Audio Recording.

Then play a song in Spotify. Stop the app with Ctrl-C; Spotify can then be heard as usual again.

## System requirements

| | Needed |
|---|---|
| Mac | Apple chip (M1 or later) |
| macOS | 14.2 or later, for recording the sound of one app |
| Memory | 16 GB recommended: the app uses about 2.6 GB, and more for a few seconds after a new song |
| Disk | About 6 GB for the models and Python packages |
| Software | The Spotify desktop app, [uv](https://docs.astral.sh/uv/) and the Xcode Command Line Tools (`xcode-select --install`) |
| Internet | For Spotify, for the first start and for the lyrics of songs the app does not know yet |

Developed and tested only on an M4 Pro with macOS 27.2. There, one second of music takes about 0.4 seconds to process. A slower
Mac works as long as this stays well below one second; the terminal shows it as "rekentijd" (processing time).

## When something goes wrong

The app is built to carry on by itself when Spotify restarts, the sound moves to another device, the Mac has slept or LRCLIB
cannot be reached. Starting it a second time only opens the screen.

## How it works

![Diagram: the sound goes from Spotify through capture, Demucs and the mixer to the speaker. The vocals and the lyrics together give the time of every word, which the screen uses](docs/how-it-works.svg)

1. `capture` records the sound of Spotify and mutes the app itself.
2. Demucs splits every second into music and vocals.
3. LRCLIB provides the lyrics, usually with a time per line. Those times can be seconds off, and are sometimes missing.
4. A speech model listens to the vocals and finds when each word is sung. That keeps correcting the lyrics.
5. When a song was heard completely, a second model (HyperSync) works it out once more and places every word. It needs the
   whole song, so it cannot do this live. The result is only used when it agrees with what was heard live.
6. The player and the screen use the same clock, so lyrics and sound stay together.

### Code

| Folder | File | Task |
|---|---|---|
| `karaoke/` | `app.py` | Connects everything |
| `karaoke/sound/` | `audio.py` | Recording, buffering, playing, and starting again after an interruption |
| | `separator.py` | Removes the vocals with Demucs (`htdemucs`) |
| | `effects.py` | The filter and the echo |
| | `loudness.py` | Mixes music, vocals and backing vocals at the volume of the original |
| `karaoke/spotify/` | `timeline.py` | Links track and position to the captured sound |
| | `transitions.py` | Notices a pause, another song and seeking |
| `karaoke/lyrics/` | `lrclib.py` | Finds lyrics at LRCLIB |
| | `words.py`, `matching.py` | Work out when each word is sung |
| | `refine.py` | Works out a complete song once more in the background |
| | `songbook.py` | Stores what was learned about each song |
| `karaoke/modes/` | `duet.py` | Decides whose turn it is |
| | `prepare.py` | Plays a playlist in silence beforehand |
| `karaoke/web/` | `server.py`, `screen.html` | The screen, only reachable from this computer |
| `refiner/` | `align.py` | Runs HyperSync, with packages of its own |
| `native/` | `capture.swift` | Records the sound of an app and mutes that app |
| `tests/` | | Tests, without Spotify, models or internet |

### What is stored

- `songs/*.json`: lyrics, offset and the time of every recognised word. A known song therefore also works offline.
- `songs/*.npz`: what the speech model understood and how loud the vocals were. No audio.
- `levels.json`: the position of the mixer controls.

The sound of the current song is kept in memory until it was worked out, and never written to disk.

If a song is wrong, delete its files in `songs/` and play it again.

Only the artist, title, album and duration are sent out, to LRCLIB. The sound is processed on the Mac itself.

## License

The code is available under the [MIT license](LICENSE). The app downloads two models that may only be used non-commercially:
`MahmoudAshraf/mms-300m-1130-forced-aligner` (CC-BY-NC) and `HyperAGI/HyperSync-420M` (CC-BY-NC-SA).
