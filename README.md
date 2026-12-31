<img src="docs/icon.png" width="128" alt="">

# Karaoke

Sing along with any song in Spotify. The app removes the vocals live and shows the lyrics, colouring each word as it is
sung. No audio is saved.

For Macs with an Apple chip: `brew install --cask soudmaijer/tap/karaoke`, or see [Getting started](#getting-started). Have a look at the
[website](https://soudmaijer.github.io/karaoke/).

![The House of the Rising Sun: the line is coloured word by word, with the mixer at the bottom right](docs/singing.png)

The interface is in Dutch or English. It starts in Dutch; choose English under "Taal" in the menu at the top right.

## Features

- **Any song in Spotify.** Also requests the app has never heard before.
- **No singer.** The vocals are removed live. Faders set how much you still hear of the lead and backing vocals.
- **Lyrics that follow the voice.** Every word is coloured as it is sung, and corrected while the song plays.
- **Effects.** Three knobs, each with a filter, echo, reverb, flanger, compressor or de-esser, like on the mixer of a DJ. The echo and the
  flanger follow the beat.
- **Mixer.** With a level meter and the tempo of the song. Drag it to where you want it.
- **Duets.** Take turns with the original singer, per line or per two lines.
- **Countdown.** You know exactly when to start. During a break a note ♪ fills up until you sing again, and after the last line until the song is over.
- **Your own speakers.** Also Bluetooth, and AirPlay speakers such as Sonos. Choose one and set its volume with the speaker button: the music goes on, and the lyrics wait for the sound.
- **Requests from your guests.** Start a Jam in Spotify and show its QR code on the screen: guests add songs to the queue with their own phone.
- **It learns.** Every song it has heard starts faster and follows the voice better the next time.
- **Prepare a party.** It learns a whole playlist in silence beforehand.
- **Carries on by itself.** It is built to recover when Spotify restarts, the speaker changes or the internet is gone.
- **A real Mac app.** Install it with one command or a disk image, without changes to Spotify. With buttons for pause, the next song and starting again, and keys you can choose. It updates itself.
- **The year.** Title, artist and the year the song first came out roll by at the top left.
- **Easy to follow.** You see three lines, and the one to sing is the largest. In the menu you choose how
  many lines you see, how large the text is, and how much smaller the other lines are.
- **Dutch or English.** Choose the language in the menu.
- **Private.** The sound stays on your Mac and is never saved. Only the artist, title, album and duration are sent, to look up the lyrics
  (LRCLIB) and the year (iTunes).

## How it compares

Many karaoke apps have a catalogue of their own, with songs that were recorded again. This app takes the original
recording from Spotify and removes the singer while it plays. Apple Music Sing works with the original recording too, but only in Apple Music
and not for every song.

| | Karaoke | Apple Music Sing | KaraFun |
|---|---|---|---|
| Songs | Any song you can play in Spotify | Millions of songs in Apple Music, not all | Its own catalogue |
| Music | The original recording | The original recording | Recorded again |
| Vocals | Separate faders for lead and backing vocals, down to 0% | One slider, which lowers them | Each vocal of a duet can be turned off |
| Changing the music | Filter, echo, reverb, flanger, compressor and de-esser | - | Key and tempo |
| Duet | Take turns with the original singer, in any song with lyrics | The singers on opposite sides of the screen | In duets |
| Works on | Macs with an Apple chip | iPhone, iPad and Apple TV | Mac, Windows, iPhone, iPad, Android, TV and web |
| Price | Free and open source, next to Spotify | Part of an Apple Music subscription | €8.99 a month |

**Made for a party**

- **One app, ready to sing.** No scripts to run and no changes to Spotify. It updates itself.
- **The music waits for you.** Every song with synced lyrics has a full countdown, also when the singing starts right away.
- **Wireless speakers.** The lyrics wait for the sound on Bluetooth and AirPlay speakers, and the music goes on when you choose another one. Apple Music Sing on an Apple TV does not support
  wireless speakers such as HomePod.
- **It gets better.** The app remembers when every word is sung, and can learn a whole playlist beforehand.

**What the others do better**

- They do not have to listen ahead. This app needs 7 to 20 seconds before a song starts.
- With Apple Music Sing on an Apple TV, an iPhone can be the microphone. Here you need a speaker or mixer with a microphone.
- KaraFun can change the key and works offline.
- They work on more devices than a Mac.
- Here the lyrics come from volunteers (LRCLIB), so now and then a song has none, or has mistakes.

Checked in December 2026 on the pages of [Apple](https://www.apple.com/apple-music/),
[Apple Support](https://support.apple.com/guide/tv/sing-atvbd965bc0d/tvos) and [KaraFun](https://www.karafun.com/features/).

## Using it

### Singing

1. **Getting ready.** A bar runs from 0 to 100%. The app first listens ahead: 7 seconds for a song it knows, 20 for a new one.
   The sound is therefore behind Spotify, and the lyrics follow the sound you hear. Below the bar you see what the app is doing.
2. **Countdown.** The screen shows: "Are you ready? Warmed up? Let's go!" When the singing starts within 6 seconds, the app waits a moment before
   it starts the music, so there is always time for this.
   During the whole intro a bar runs empty until the moment you start.
3. **Singing.** The next line turns white one second ahead. The colour moves along with the voice, word by word.
4. **Break.** When nobody sings for 6 seconds or more, the screen shows ♪. It dances to the beat and fills up until the next line.

The Spotify button at the bottom left opens Spotify to choose a song. The buttons at the bottom go back to the
start of the song, pause the music and go to the next song. So do the B key, the space bar and the N key. Pausing in Spotify works too, within a second.

![Getting ready: a bar at 55%, and the steps below it](docs/loading.png)

When you choose another song, the old one stops and the new one is made ready. Click the title for details,
such as whether lyrics were found. The bar at the bottom shows how long the song has played and what is left. Without lyrics the music simply plays on.
In the middle of a song the lyrics go straight to the right line.

If the lyrics are out of step, adjust them with the left and right arrow keys, or with Later and Earlier in the menu at the
top right.

![The countdown: a bar runs empty until you start singing](docs/countdown.png)

After the last line you see which song comes next. Spotify only tells the app once it has started that song itself, so this shows
in the last 7 to 20 seconds, and not when you sing until the very end.

![Up next: the artist and the title of the next song, below a dancing note](docs/next.png)

### Requests with a Jam

With a [Jam](https://support.spotify.com/article/jam/) your guests add songs to the queue of Spotify with their own phone. You need Spotify Premium to start one.

1. Start a Jam in Spotify on your Mac and copy the link of the invitation.
2. Click the button with the QR code at the bottom left of Karaoke, and paste the link.
3. In the settings of the Jam, turn off "Let others change what's playing".

Even with that setting off, a guest may be able to start a song at once and break off yours. Only share the code with people you trust.

The QR code stays on the screen while you sing. Click the button again to take it away. A new Jam has a new link, and Karaoke forgets the
link when it stops. The order of the songs is up to Spotify: Karaoke plays along with whatever comes next.

<img src="docs/jam.png" width="180" alt="The QR code of the Jam at the bottom left, with above it: Request a song?">

### Speakers and microphones

The speaker button at the bottom right opens a panel where you choose the speaker and set the volume. That changes the output and the
volume of your Mac, as in the sound menu of macOS and with the volume keys. A speaker that your Mac cannot turn up or down has no fader.
The V key opens and closes the panel too, and then the arrow keys turn the volume up and down.
AirPlay speakers are in the list once your Mac is connected to them: "Sound output..." opens the settings of your Mac where you do that.

<img src="docs/speaker.png" width="240" alt="The speaker panel: a list to choose the speaker and a fader for the volume">

Do not choose the speaker in Spotify: when Spotify plays on a Sonos by itself, the sound does not pass your Mac and the app cannot
remove the vocals. The app sees that and tells you what to choose: right away before you start, and after 8 seconds without sound in
the middle of a song.

AirPlay is about 2 seconds behind. The lyrics take that into account, but faders, effects and pause are heard 2 seconds later too.
For playing with the effects, use the speakers of the Mac, a cable or Bluetooth. Connect microphones to the speaker or a mixing desk, not
to the Mac: the app does not use them.

### Duet

The button with the two people at the bottom right opens a panel to switch the duet on or off, and to choose one or two lines per turn.
The computer sings first, with the original vocals, and then it is your turn. The button stays yellow during a duet.

<img src="docs/duet.png" width="240" alt="The duet panel: an on/off button and a list to choose how many lines per turn">

On your turn all voices are gone, and the faders of the mixer do not apply. When the app does not know where
the next line starts, the computer sings on.

### Mixer

| Control | What it does |
|---|---|
| Vocals | How much of the lead singer you hear: 0% is gone, 100% is the original |
| Backing | The same for the voices at the sides of the sound |

Close the lock between the vocal faders to move them together, so one pull takes both out.

The button with the faders at the bottom right, or the M key, hides the mixer and brings it back.
Drag the mixer by any empty spot to put it somewhere else, and double-click there to put it back.

The meter between the faders shows how loud the sound is, left and right. The display at the top shows the tempo in beats per minute
(BPM). Finding it takes about 5 seconds of music.

Above the faders are three effects, which you can fold away with FX. Choose the effect and its variant below its knob. Click the knob
or the light beside it to switch the effect on or off; it keeps its settings. Drag the knob up for more of the effect.

| Effect | What it does | Variants |
|---|---|---|
| Filter | Keeps only some of the notes | Low, Mid, Hi |
| Echo | Repeats the sound on the beat | From 2/1 (two whole notes) to 1/64 between two echoes |
| Reverb | The sound of a room | Room, Hall, Space |
| Flanger | A sweeping sound, like a jet passing by | From 4/1 to 1/4 for one sweep |
| Compressor | Makes loud parts softer and soft parts louder | Soft, Medium, Hard |
| De-esser | Softens sharp s sounds, for when you keep some of the vocals | The high notes from 5, 6 or 8 kHz |

The 1, 2 and 3 keys switch the effects on or off too.

M shows or hides the mixer, V the volume, and + and - make the text larger or smaller. You can choose other keys in the menu, also for the buttons at the bottom.
The app remembers all positions.

<img src="docs/effects.png" width="320" alt="The mixer: tempo, three effect knobs side by side, faders and the meter">

### Preparing a playlist

The app learns a song while it plays. You can do that before a party:

![Preparing a playlist: the result per song](docs/preparing.png)

1. Start a playlist in Spotify and turn off Autoplay. Otherwise Spotify continues with songs of its own choice.
2. Open the menu at the top right and click Prepare. The app plays the list in silence and shows the result per song.
3. It stops at the end of the list. Choose a song to sing.

This takes as long as the list itself. Songs that were already worked out completely, or that have no lyrics, are skipped. Requests
also work without preparation.

## Getting started

Install the app with [Homebrew](https://brew.sh):

    brew install --cask soudmaijer/tap/karaoke

Or without Homebrew:

    curl -fsSL https://raw.githubusercontent.com/soudmaijer/karaoke/main/install.sh | bash

You can also download the disk image from the [releases](https://github.com/soudmaijer/karaoke/releases). The app is not checked by
Apple, so macOS then refuses to open it the first time; allow it in System Settings > Privacy & Security.

The first start takes a few minutes: the app downloads Python, its packages and its models, a few GB in total. One model follows after the
first complete song. macOS also asks for permission to record system audio and to control Spotify. If the lyrics do not start, give Karaoke
access in System Settings > Privacy & Security > Screen & System Audio Recording.

Karaoke updates itself. It looks for a new version at the start and every 6 hours, and puts it in place when you close the app, so the
music never stops for it. A yellow button at the top right
tells you when a new version is ready, and restarts the app with it. "Look for updates" in the menu looks at once. Ctrl+Cmd+F shows the window full screen.

Then play a song in Spotify. Karaoke asks once whether to take over the music; until you say yes, Spotify plays on as usual. To give the music back, choose Stop listening in the menu at the top right. Stop the app by closing the window; Spotify can then be heard as usual again.

## System requirements

| | Needed |
|---|---|
| Mac | Apple chip (M1 or later) |
| macOS | 14.2 or later, for recording the sound of one app |
| Memory | 16 GB recommended: the app uses about 2.6 GB, 5 GB while it learns a new song, and more for a few seconds after it. A Mac with 8 GB leaves out FuseAlign, so its words are less exact |
| Disk | About 6 GB for the models and Python packages |
| Software | The Spotify desktop app |
| Internet | For Spotify, for the first start and for the lyrics of songs the app does not know yet |

Developed and tested only on an M4 Pro with macOS 27.2. There, one second of music takes about 0.4 seconds to process. A slower
Mac works as long as this stays well below one second; the log shows it as "rekentijd" (processing time).

## When something goes wrong

The app is built to carry on by itself when Spotify restarts, the sound moves to another device, the Mac has slept or LRCLIB
cannot be reached. Starting it a second time only opens the screen.

When Karaoke.app stops by itself, the window shows the last messages and Cmd+R starts it again. All messages are in
`~/Library/Logs/Karaoke.log`.

## How it works

![Diagram: the sound goes from Spotify through capture, Demucs and the mixer to the speaker. The vocals and the lyrics together give the time of every word, which the screen uses](docs/how-it-works.svg)

1. `capture` records the sound of Spotify and mutes the app itself.
2. Demucs splits every second into music and vocals.
3. LRCLIB provides the lyrics, usually with a time per line. Those times can be seconds off, and are sometimes missing.
4. A speech model (MMS) listens to the vocals and finds which line is being sung. A second one (FuseAlign) then places every word
   of the last half minute. The app hears the song ahead of you, so this is ready before you sing.
5. When a song was heard completely, a third model (HyperSync) works it out once more and adds the lines that were missed.
   The result is only used when it agrees with what was heard live.
6. The player and the screen use the same clock, so lyrics and sound stay together.

### Code

| Folder | File | Task |
|---|---|---|
| `karaoke/` | `app.py` | Connects everything |
| | `progress.py` | Says what the app is doing while someone waits |
| `karaoke/sound/` | `audio.py` | Recording, buffering, playing, and starting again after an interruption |
| | `separator.py` | Removes the vocals with Demucs (`htdemucs`) |
| | `effects.py` | The effects of the three knobs |
| | `tempo.py` | The tempo of the song, for the effects |
| | `loudness.py` | Mixes music, vocals and backing vocals at the volume of the original |
| | `outputs.py` | Lists the speakers of the Mac and chooses one |
| `karaoke/spotify/` | `timeline.py` | Links track and position to the captured sound |
| | `transitions.py` | Notices a pause, another song and seeking |
| | `jam.py` | The QR code with which guests join the Jam |
| | `question.py` | Asks before taking over music that is already playing |
| `karaoke/lyrics/` | `lrclib.py` | Finds lyrics at LRCLIB |
| | `clock.py` | Corrects the position Spotify gives, by comparing the singing with the last time |
| | `year.py` | Finds the year of a song at iTunes |
| | `words.py`, `matching.py` | Work out when each word is sung |
| | `aligner.py` | Places the words of the last lines with FuseAlign |
| | `refine.py` | Works out a complete song once more in the background |
| | `songbook.py` | Stores what was learned about each song |
| `karaoke/modes/` | `duet.py` | Decides whose turn it is |
| | `prepare.py` | Plays a playlist in silence beforehand |
| `karaoke/web/` | `server.py`, `screen.html` | The screen, only reachable from this computer |
| `refiner/` | `align.py` | Runs HyperSync, with packages of its own |
| `native/` | `capture.swift` | Records the sound of an app and mutes that app |
| | `app/` | Karaoke.app: the window, which starts and stops the karaoke, and the updater |
| `scripts/` | | Builds the app and its releases |
| `tests/` | | Tests, without Spotify, models or internet |

### What is stored

- `songs/*.json`: lyrics, offset and the time of every recognised word. A known song therefore also works offline.
- `songs/*.npz`: what the speech model understood and how loud the vocals were. No audio.
- `levels.json` and `effects.json`: the position of the mixer controls.

Karaoke.app keeps these in `~/Library/Application Support/Karaoke`, together with Python and its packages. From a terminal they are in
this folder.

The sound of the current song is kept in memory until it was worked out, and never written to disk.

If a song is wrong, delete its files in `songs/` and play it again.

Only the artist, title, album and duration are sent out, to LRCLIB. The sound is processed on the Mac itself.

## Development

Needs [uv](https://docs.astral.sh/uv/) and the Xcode Command Line Tools (`xcode-select --install`).

    ./run.sh                      # starts the karaoke and opens http://127.0.0.1:8765 in the browser
    ./run.sh --no-browser         # does not open the screen
    uv run pytest                 # tests
    ./scripts/build-app.sh dev    # makes build/Karaoke.app, which runs the code in this folder

## License

The code is available under the [MIT license](LICENSE). The app downloads FuseAlign (`Zyphra/zyphra-fusealign-v2`, Apache 2.0) and two models that may only be used non-commercially:
`MahmoudAshraf/mms-300m-1130-forced-aligner` (CC-BY-NC) and `HyperAGI/HyperSync-420M` (CC-BY-NC-SA).
