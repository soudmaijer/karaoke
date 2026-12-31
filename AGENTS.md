# AGENTS.md

Context for anyone, human or agent, who works on this app. How to use the app and what each file does is in
[README.md](README.md).

## Goal

Karaoke with any song in Spotify, including requests the app has never heard before. The vocals are removed live and the lyrics
move along word by word. Three requirements matter most:

1. **Lyrics and sound stay together.** Delay is fine, as long as the lyrics match the sound that is heard.
2. **The lyrics stay calm.** They do not jump back and forth, start too early, run on during a silence or hang during music
   without singing.
3. **The app recovers by itself.** Nobody watches a terminal during a party.

## Working agreements

- Reply to the user in Dutch, briefly and in plain language. Code, comments, tests, commits and documentation are in English.
  Do not use em-dashes.
- Texts on the screen are in Dutch (the default) and English. Both are in `TEXTS` in `screen.html`, with the same keys. The app
  itself reports problems in Dutch; `problems` translates them.
- Keep the code simple and readable. Do not add a web framework or a build step: the screen is a single
  `karaoke/web/screen.html`.
- The README always starts with all features and how to use them. Installation, requirements and technical details come after that.
- Commit and push only when the user asks, with Conventional Commits. The repository on GitHub is public.
- Run `uv run pytest -q` before every commit.
- After a change to `native/capture.swift`, also run `KARAOKE_SOUND=1 uv run pytest tests/test_capture_sound.py`. It plays and records
  a real tone, so the other tests skip it.
- Never save audio. Send out only artist, title, album and duration, with a generic User-Agent.
- Do not commit `songs/`, `levels.json`, `effects.json` or `build/`; they are in `.gitignore`.

### Code and bugs

- No duplicates. Keep the logic of one subject in one place. Before adding a check or a fallback, look for the place that already
  decides this and change it there: the same decision in two places is a bug waiting. Code that is needed twice becomes one function.
- Every requirement gets a test. Decisions are plain functions without sound, model or Spotify, so a test can reach them.
- Find the cause of a bug and prove it before changing code: reproduce it, or show it in the log or in a saved song. A fix for a
  symptom comes back as the next bug.
- When a bug got through, add the test that would have caught it.
- Fix everything that is open first, then release. No release with a known bug that is being worked on.

### The app is often running while you work

- `screen.html` is read from disk on every request: refreshing with Cmd+R is enough. If you change the shape of `/state`, a
  refreshed page only matches again after the server restarts.
- Python changes need a restart. That stops the music and fills the buffer again, so wait for a pause or the end of the song.
- Stop with SIGTERM or Ctrl-C, not SIGKILL. That keeps what was learned and does not leave Spotify muted.
- If a test needs to control Spotify, say so first and restore the song, position and pause afterwards.

### Where things go

- `karaoke/sound`, `spotify`, `lyrics`, `modes` and `web` each cover one subject; `app.py` connects them. The table in the README
  says what each file does. Import with the full path (`from karaoke.lyrics.matching import ...`).
- `refiner/` runs in an environment of its own. Do not import it from the app.
- `run.sh` builds `native/capture.swift` into `build/capture` and starts `python -m karaoke`.
- `native/app/` is Karaoke.app: a window around the same screen, and the updater. It keeps the input of the karaoke open; when that
  closes, the karaoke stops. When the karaoke already runs, the window only shows it.
- `scripts/build-app.sh dev` makes an app that runs the code in this folder, `scripts/build-app.sh <version>` one with its own copy.
  Nothing may change inside an app, so `karaoke/places.py` says where everything else goes.
- The window uses the engine of Safari, the browser often that of Chrome. Look at changes to `screen.html` in both.
- The icon is `karaoke/web/icon.svg`. Run `scripts/make-icon.sh` after changing it.
- `docs/` holds the images of the README and the page on GitHub Pages (`index.html`). The comparison with other apps is in the README and,
  shorter, on that page: change both, and only claim what their own pages say. Real titles are fine in screenshots, but only show lyrics without copyright, such as
  the traditional "The House of the Rising Sun".

### Releasing

- Only after the user approves that version. Approval for one version does not cover the next.
- With every release, bring the README and the website (`docs/index.html`) up to date in the same commit: what is new, what no longer
  is true, and new screenshots in `docs/` of every screen that changed. The website is online as soon as `main` is pushed.
- Write the entry in `CHANGELOG.md` for the user of the app, in English. It becomes the text of the release.
- `./scripts/make-dmg.sh <version>`, commit `chore: release <version>`, push, then
  `gh release create v<version> build/Karaoke-<version>.dmg --title <version> --notes-file <(./scripts/release-notes.sh <version>)` and
  `./scripts/update-cask.sh <version>`.
- Always sign with "Karaoke Local Signing" from the login keychain. An installed app refuses an update with another signature.
- The app looks for an update at the start and every 6 hours, and puts it in place when it closes. Do not replace the installed app
  yourself.

## Core concepts

- **Second of captured audio** is the shared timeline. `Timeline` links it to track and position in Spotify, and
  `Player.audible_second` says which second is coming out of the speaker now. Always go through these, never through the current
  position of Spotify.
- **Hop**: one second of sound. Demucs then gets one more second of lookahead.
- **Buffer**: `BUFFER` (7) for known songs, `BUFFER_UNKNOWN` (20) for unknown ones. The speech model only understands words well
  when it also hears what follows. A song is known when word times are stored for at least 60% of its lines.
- **Timed / not timed**: LRCLIB gives lyrics with or without line times. Without times, `time_lyrics` derives them from the
  singing. Once such a song was heard from the start and (almost) completely, it becomes an ordinary song with times.
- **Shift**: how much later a song is sung than LRCLIB says.
- **Mumbled line**: there is singing, but the model does not understand it. The line gets a whole stretch of singing and its
  words are spread over that.
- **Phrases / silences**: stretches with and without singing, derived from the loudness of the vocals.
- **Refined**: a complete song was worked out once more by HyperSync (`refine.py`). `refined: true` means every word has a time
  and the live model is no longer used for it. Lines in `aligned` keep the times of FuseAlign. `rejected` means the result did not agree with the words that were understood live,
  so the live times stay; its value is the `CHECK` it did not pass, and `proposed` has the times, to find out why. Raise `CHECK`
  when `agrees` changes, and those songs are tried again. Guessed words of mumbled lines do not count in that comparison.
- **starts**: the best start time per line, computed in Python (`duet.line_starts`). The screen and the duet both use these.

## What we learned

### Lyrics

- The year comes from iTunes: the earliest one that two releases agree on. That was right for 15 of 16 well-known songs. MusicBrainz refused
  most requests.
- LRCLIB is the only source. Its times can be 2 to 4 seconds off per line, so one shift for the whole song is not enough.
- It almost never says where a line ends. That comes from the sound, with a maximum per word and line (`tidy`).
- Labels such as "Refrein:" (chorus) do not belong on the screen and are skipped.
- Analysing a song beforehand is not possible: Spotify only provides the sound while playing. That is why Prepare exists.

### Placing words

- Aligning on loudness alone did not work: lines jumped a whole line ahead. The speech model is needed.
- Allow words to be skipped. Otherwise a required word that is not heard pulls the rest of the chorus out of place.
- Vocals and instruments are not separated perfectly. A trumpet or a quiet intro can look like singing. `LOUD_AT_LEAST` catches
  quiet intros, `tidy` limits stretched lines, and single words found far away from their line are dropped.
- A line that was not heard never starts in a silence.
- The first seconds of a song are a guess. The screen therefore does not follow along while the buffer fills.
- Working out a whole song happens in a separate process. In the main process it makes the sound stutter.

### Three models

- MMS works live: it gives letter probabilities for any stretch of sound, so the app can skip words and lines itself. It finds which
  line is being sung, and with that the shift.
- FuseAlign (`aligner.py`) places every word of the last 28 seconds, with only the lines that belong in that stretch. Lines it placed
  are in `aligned` and go before those of MMS. It takes 30 seconds at most and says per word whether it is there. It is made for
  speech, but does well on separated vocals; with the music still in it, it is less good. For lyrics without
  line times it uses the starts that MMS found so far. A line MMS did not hear only has a guessed start: never let that guess throw
  away a placed line (`keep_aligned`).
- HyperSync places a whole song. With part of a song and all lyrics it squeezes all of them into that part; with only the lines that
  belong there it is as good as FuseAlign, but slower and heavier.
- FuseAlign is sometimes wrong without a low probability: words of 10 seconds, or a line whose words run through each other ("No Lie",
  "Precious Little Diamond"). `in_order` limits the first and `is_tangled` rejects the second: 24% of such words are in the right place
  and 98% of the others. Full precision makes no difference.
- FuseAlign takes exclamations ("oh, oh") for one another: 5 of 46 were more than 2 s off, against 21 of 1208 other lines. `misplaced`
  drops an exclamation that is over 1 s from where the lines around it say, and lines that are not in order. The screen then uses the
  time of the lyrics. Long drawn-out sounds stay less exact than words.
- FuseAlign is only in memory while there are songs to place (`wake`, `rest`), and not at all on a Mac with little memory
  (`has_room`). It runs in half precision, which places the words just as well and takes 2.4 GB instead of 2.9.
- What FuseAlign placed stays when HyperSync works out the song; HyperSync only adds the missing lines. In "High Hopes" HyperSync
  starts "hopes" 2 seconds before it is sung, after a long "high". Refined songs of before 0.1.6 are placed while they play.
- Measured on ten songs of JamendoLyrics (8 English, 2 German, 2784 words timed by people), with only the sound the app has by then.
  Words within 0.3 s: MMS 58% (28% not found), HyperSync 94% (20 s) and 96% (40 s), FuseAlign 96% (28 s, vocals).
- HyperSync does not list Dutch, but handles it: on "Bloed, zweet en tranen" it placed all 211 words (MMS 159), 99% of them while
  there was singing, with a median difference of 0.06 s to MMS. `agrees` guards against bad results.
- It needs an older `transformers` than the app, so `refiner/` is a uv project of its own. The app sends the sound through a
  pipe. Code and model are pinned to a commit.
- Qwen3-ForcedAligner has a free license and Mac versions, but no Dutch.

### Sound

- macOS attenuates the captured sound depending on the number of outputs (measured: 6 dB with four channels). `capture.swift`
  corrects this. If the sound is thin, measure the level before suspecting the filter.
- The tempo is only measured for the effects and the display. It is always given between 80 and 160: half or twice as fast fits the same beat.
- The audio callback is Python, so it waits whenever other Python code runs. Keep long loops in a process of their own (`WordTimer`),
  hand over 0.1 s of sound at a time (`LATENCY`), and look at the dropouts in the terminal: they include sound that came too late.
- The screen draws 60 times per second. Do work that depends on the state only once per new state (`fresh` in `draw`).
- Effects run in the audio callback, so they are heard at once and must stay fast. Their settings are remembered in `effects.json`.
- The graphics memory grows with every new length of sound. `Listener` gives back what is not used.
- `demucs-infer` leaves part of the computation on the CPU; `separator.py` moves it back to the GPU.
- A pause or another song must be heard at once, not when the buffer has run out.
- Every `<select>` opens the same list of our own (`openChoices` in `screen.html`), so a new one needs nothing extra. The select keeps the choice
  and gives `onchange` as usual.
- The output on the mixer is the output of macOS (`outputs.py`), not a setting of our own: capture and player already follow that one.
- AirPlay is 2 seconds behind, but the audio callback gets a delay of 0. `device_latency` has what macOS says about the speaker.
  It also asks for only 14 samples at a time, so `open` sets the size of a block. Dropouts are not reported there: a delay in the
  log that keeps growing means that the player does not keep up.

### Choices made by the user

- A break of 6 seconds or more shows ♪ in the middle, also when the lyrics have no empty line there (`markBreaks` in `screen.html`).
- The countdown only appears at the start of a song, never halfway, with three phrases instead of numbers.
  When the singing starts within 6 seconds, the player holds the song back in silence until the countdown fits (`Hold`,
  `silence_before`). The position is then below zero.
- The next line turns white before it turns yellow.
- All lines of a song have the same text size and fit on one row. Only an extremely long line is broken.
- The status only says whether there are lyrics, without percentages or shifts.
- In a duet the computer starts. On the singer's turn the backing vocals are gone too. The computer fades out briefly around its
  last word: 2.2 seconds was too long, stopping abruptly too harsh.
- When it is unclear where the next line starts, the computer sings on. Silence is worse than one turn too many.
- The screen stays empty apart from the lyrics: timing and Prepare are in a menu at the top right.
- The mixer is at the bottom right, with vertical faders and the duet choice below them, and can be hidden.

## Testing

- The tests use made-up letter probabilities, timelines and blocks of sound. They need no Spotify, model or internet.
- `songs/*.npz` holds `scores`, `context` and `loudness` of real songs. Replay a problem by giving `time_lyrics` or `find_words`
  only the first N seconds: that shows what the app knew at that moment.
- Test the screen in a browser by replacing `fetch` and setting `state` yourself.
  Measure where the current line is, also far into a long song: near the top a wrong place hardly shows.
- Difficult songs to check with:

| Song | Why |
|---|---|
| Kip Moore, "High Hopes" | No line times, a chorus that is hard to understand, a quiet intro of 11.5 s |
| Capital Cities, "Safe and Sound" | Instrumental parts, a lot of repetition |
| Stef Ekkel, "De Woonboot" | An instrument that sounds like a voice in the intro, long parts without singing |
| "Only Me" | No line times, long silences |

## Not yet checked in real use

- Preparing a whole playlist: skipping, moving on and stopping at the end.
- Headphones, and sleep. Switching between a Bluetooth speaker and the Mac works, with a pause of at most 0.3 s.
- The latest start and end times (quiet intro, music without singing) by ear.
- The microphones of a party speaker. AirPlay to a Sonos and Bluetooth to a JBL Flip 7 work.

## Known limitations

- macOS only, Spotify only, and non-commercial use only because of the licenses of the speech models.
- The position Spotify gives differs up to 0.3 s between two plays of the same song, and can still jump in the first 20 seconds.
  `SongClock` compares the loudness of the last 6 s of vocals with the saved one, and `WordTimer.offset` puts everything on the clock of
  the saved words. Not in `Timeline`: the player works with the raw position. Measured on 41 songs: none of 1766 stretches was placed
  wrongly, and no stretch of another song was accepted. A new song has nothing to compare with.
