# LITMUS — user guide

LITMUS translates foreign-language documents, emails and chats into English,
including forensic reports from Cellebrite and AXIOM, so you can see what
needs a linguist. It also turns recordings into text you can read, search and
quote, works out who was speaking, and measures how similar a voice is to
someone you already have a reference for.

Analysis happens entirely on the machine in front of you. Nothing is uploaded,
no recording or transcript leaves the machine, and no cloud service is involved
at any point — the models are inside the bundle, so no internet connection is
needed or used for any of the work described here.

The one exception is deliberate and operator-driven: the **Live** page connects
to a stream you point it at, because that is what listening to a stream means.
Nothing is sent out; it reads what you asked it to read. Its microphone option,
and every other page, are entirely local.

This guide is for the person using the tool. It assumes no technical
background and follows the order you would actually work in.

---

## Contents

1. [Before you start](#1-before-you-start)
2. [Transcribing a recording](#2-transcribing-a-recording)
3. [Working out who is speaking](#3-working-out-who-is-speaking)
4. [Fixing the transcript](#4-fixing-the-transcript)
5. [Getting the transcript out](#5-getting-the-transcript-out)
6. [A whole folder at once](#6-a-whole-folder-at-once)
7. [Reference voices: Speaker Profiles](#7-reference-voices-speaker-profiles)
8. [Comparing a voice: Compare Speakers](#8-comparing-a-voice-compare-speakers)
9. [Comparison History](#9-comparison-history)
10. [Live](#10-live)
11. [Translating documents, emails and chats](#11-translating-documents-emails-and-chats)
12. [When something goes wrong](#12-when-something-goes-wrong)
13. [What the results do and do not mean](#13-what-the-results-do-and-do-not-mean)

---

## 1. Before you start

### Installing on Windows

LITMUS comes as **LITMUS-Setup.exe**. A build with the large models also
has files named `LITMUS-Setup-1.bin`, `LITMUS-Setup-2.bin` and so on:
keep them all in one folder with Setup, or Setup will ask for them.

1. Run **LITMUS-Setup.exe**. It needs an administrator, because it installs
   for everyone who uses the machine, in `C:\Program Files\LITMUS`.
2. Windows may show **Windows protected your PC**, because Setup is not
   signed. On a machine you administer, **More info** then **Run anyway**
   continues. On a managed machine, give Setup to whoever installs software
   there.
3. When Setup has copied the files it checks them against the list the build
   made, and says so if any is missing or changed. A copy damaged on its way
   to the machine is the usual cause: copy the Setup files again and run it
   again.

After that LITMUS is in the Start menu, and typing its name in Windows
search finds it. Setup fetches nothing: it works with no network.

**Updating.** Run the newer **LITMUS-Setup.exe**. It replaces the installed
copy: there is nothing to delete or extract first. Its last page before it
starts names the build it installs and the one it replaces. Close LITMUS
first; Setup will not replace it while it is open, so a job that is running
is never cut off.

**What an update keeps.** Your settings, speaker profiles, operation profiles
and comparison records are not in the program's folder. They are in your own
`AppData\Roaming\LITMUS` folder, and Setup never touches them, when
updating or when removing the program.

**Removing it.** **Settings → Apps → Installed apps → LITMUS → Uninstall**.
The program and its models go; what is in `AppData\Roaming\LITMUS` stays.

There is also a copy that needs no installing: a folder to extract and run
`LITMUS.exe` from, on Windows or Linux. Use that where nothing can be
installed.

### Checking the copy you have

Setup does this check for an installed copy. For a copy extracted from an
archive, do it once, on the machine that will run it, before anything else. A
bundle damaged in transit fails in confusing ways, and it is worth ruling out
first.

Open a terminal in the program's folder (`C:\Program Files\LITMUS` for an
installed copy) and run:

```
LITMUS.exe --verify
```

It should report that the copy matches the build. Then:

```
LITMUS.exe --self-test
```

This prints what this copy can actually do. Read two lines in particular:

- **READY** / **NOT READY** at the top. NOT READY names what is missing.
- **Diarization: pyannote model cache** should say `bundled and readable`.
  Anything else means speaker separation will fail, and the build needs
  redoing — nothing you can change on this machine will fix it.

You can see the same report any time from **System status** in the top-right
of the window.

### Coming from WHISPERS, Azhi or Sotto

LITMUS is the same tool under a new name: Language Intelligence Triage:
Multilingual Understanding & Screening. It was called WHISPERS until
another tool turned out to be named WHISPR, and Azhi and Sotto before that.
[`name.md`](name.md) says why each word of the name is there.

Nothing you saved is lost. The first time LITMUS starts on a machine, it moves
the WHISPERS (or Azhi, or Sotto) settings folder across, with its speaker
profiles, comparison history and operation profiles. Projects saved as
`.whispers.json`, `.azhi.json` or `.sotto.json`, and profiles exported under
the old names, still open from the usual buttons. Recordings and transcripts
are untouched, wherever you keep them; live recordings already in `WHISPERS
recordings` stay there.

If WHISPERS was installed with its Setup, run `LITMUS-Setup.exe` over it. It
replaces that copy, removes the WHISPERS shortcuts and keeps everything you
saved. The program stays in the folder it was installed in, which is still
named `Program Files\WHISPERS`; uninstall WHISPERS first if you want the
folder named LITMUS too.

### The window

Down the left is a list of pages. Which ones appear depends on what this build
includes:

| Page | What it is for |
| --- | --- |
| **Transcribe** | Turning recordings into text. The main page. |
| **Speaker Profiles** | Building a reference voice for someone you know. |
| **Compare Speakers** | Measuring a voice against one of those references. |
| **Comparison History** | Every comparison this copy has run. |
| **Live** | Transcribing a stream or a microphone as it happens. A stream is the one thing that uses the network. |
| **Translate** | Translating documents, emails and chats into English, including forensic reports, and pulling text out of images and PDFs. |

The green **Local processing** marker in the header means the analysis is done
here: the models run on this machine and nothing is sent anywhere.

---

## 2. Transcribing a recording

### Point it at a recording

Drag an audio or video file onto the window, or use **Choose file**. Audio and
video both work — video has its audio extracted first, automatically.

### Set the options

Everything most people need is in the **Options** card:

- **Language** — leave on **Auto** unless it guesses wrong, which happens on
  very short or very noisy recordings.
- **Quality** — how hard the tool works at hearing. The dropdown says what
  each choice means and names the model behind it: *Fast (base.en)*,
  *Balanced (small.en)*, *More thorough (medium.en)*, *Thorough and quick
  (turbo)*, *Most thorough, slowest (large-v3)*. Slower means better on hard
  audio, and the difference on a poor phone line is large.

  **Leave it on what it starts on** unless you have a reason. That is a
  deliberate choice: the recordings this tool is used on are mostly poor, and
  a thorough model earns its extra time on them. A copy built with *medium*
  starts on it. A copy without it starts on *Thorough and quick (turbo)*, or
  failing that the next model that takes any language, so that a recording
  that turns out not to be in English is not transcribed as if it were. Drop
  to *Fast* when the audio is clean and you want the run over quickly.

  The `.en` models are English only. Non-English audio needs one of the plain
  names (`small`, `medium`, `large-v3`, `turbo`). A note under the box says
  whether your pick is actually in this build. **Use a model folder…**
  (*Advanced options* → *Processing hardware*) loads a model kept in a folder
  on this machine, if your administrator has supplied one.
- **Identify who is speaking** — tick this to label who said what. See the
  next section.
- **Save a copy to a folder** — where to write the `.txt` (and `.srt`) output.
  Ticked with no folder chosen, the copy is saved beside the recording; the
  message at the end of the run says exactly where. Untick it to save nothing.

Then press **Transcribe recording**.

Everything else lives under **Advanced options**, which you can ignore until
you need it. What is in there:

| Card | Holds |
| --- | --- |
| **Audio and output** | Skip silence, noise reduction, the easier-to-listen-to copy, video conversion, what is saved (`.srt` subtitles, a spreadsheet, times on each line, analyst notes), blank lines between lines, low-confidence highlighting |
| **Language and vocabulary** | **Task** (*transcribe* keeps the language, *translate* produces English — with **medium** or **large-v3** only: *turbo* and the *.en* models cannot translate, and the run is refused with them), **Expected words**, and **Keep hesitations, repeats and false starts** (English) |
| **Speaker separation** | Method and grouping sensitivity — used only when *Identify who is speaking* is on |
| **Processing hardware** | Usually just says **CPU** — see below |
| **Operation profile** | Settings and learned voices kept per operation — see below |

The text appears as it is produced. **Status** next to the Transcript tab
shows progress and anything worth telling you. The window stays usable
throughout, and **Cancel** stops the run.

### About Processing hardware

In the shipped copy this card simply reads **CPU**, with no setting to change,
and that is correct rather than a limitation of your machine: graphics-card
support is deliberately left out of the build, because the libraries for it are
most of the download size and the deployed machines do not have a card to use.
Fitting one would not make a shipped copy faster. It would need a differently
built copy, which is a change to how the bundle is made, not a setting.

A copy run from source does offer *Auto*, *NVIDIA GPU (CUDA)* and *CPU*, and
there *Auto* is the right choice.

Either way the choice does not affect the words. It changes only how long the
run takes.

### Worth knowing

- **Expected words** (*Advanced options* → *Language and vocabulary*) is the
  cheapest accuracy win available. Type in the names, places, callsigns and
  jargon likely to come up. It steers the model towards them, and proper nouns
  are what it otherwise mangles most. Type them as they are normally written,
  not in capitals: the model copies the style as well as the words.
- **Keep hesitations, repeats and false starts** (*Advanced options* →
  *Language and vocabulary*, on by default) keeps the "um"s, repeated words and
  restarts as someone searches for what to say. Left to themselves, the models
  mostly write the sentence the speaker meant instead. It works by showing the
  model a short example written that way, so:
  - it is for **English** transcription only. With the language on *Auto*, the
    language is detected first; other languages and translations are
    transcribed as usual, and the status line says so.
  - over silence or noise, a model can write the example out as if someone had
    said it. A line that is nothing but the example is left out, and the status
    line and the report say how many were.
  - it applies on the Transcribe page, not on Live.
- **turbo and large-v3** sometimes write a stretch of a hard recording in
  capitals. Each 30-second stretch they transcribe starts afresh rather than
  following on from the text before it, so a lapse into capitals stays where it
  happened instead of running on to the end. (Other models do follow on, which
  keeps spellings consistent.) The report says which way a transcript was made.
- **Highlight low-confidence words** (*Advanced options* → *Audio and output*)
  colours the parts the model was unsure
  about, so you can go straight to what needs checking rather than re-reading
  the lot.
- **Click any word or speaker tag** to hear it: a word plays from there to the
  end of its line, a tag plays the whole line. Use it constantly. A transcript
  you have spot-checked against the audio is worth a great deal more than one
  you have not.
- **Open in its own window**, on the transcript card, puts the transcript on a
  second screen at full size while the settings stay where they are. **Put it
  back on this page** returns it.
- **Hide settings** gives the transcript the whole page.

### Reducing background noise

If this build includes it, *Advanced options → Audio and output* has **Reduce
steady background noise**. It is off by default.

**What it is for:** a bad phone line, mains hum, hiss, traffic, an engine, air
conditioning, machinery — noise that is steady and is not speech.

**What it is not for, and this is the important part:** it does **not** separate
one conversation from another. In a bar, a restaurant or any crowd, the
background is other people talking, and on that it does nothing useful and can
make the recording *worse*. It will not rescue speech you cannot already hear —
these models redistribute what is in the recording, they do not add anything
that was never captured.

When you use it:

- The recording itself is never changed. A cleaned copy is written beside the
  output as `<recording>.cleaned.wav`, and the transcript comes from that copy.
- The analysis report records that the audio was cleaned, and which model did
  it, so a transcript can always say what produced it.
- **Listen to both.** The tool will not tell you it improved anything, because
  without knowing what was said there is no honest way for it to know. It tells
  you how much of the recording it removed and leaves the judgement to you.
- **Do not use a cleaned copy for voice comparison or for building a reference
  profile.** Cleaning alters the fine detail a voiceprint measures, so a score
  from it is not comparable with a profile built from original audio. Speaker
  Profiles and Compare Speakers both refuse a file named `.cleaned.wav` and say
  why.

### Making a recording easier to listen to

*Advanced options → Audio and output* also has **Save a copy that is easier to
listen to**, with a **Strength** setting of Gentle, Standard or Strong. It is
off by default, and unlike noise reduction it is in every build — it needs no
model file.

This is the one to reach for when the problem is that a recording is simply
*hard work to listen to*. It does four things:

- **Takes out mains hum.** The steady buzz from bad power, a ground loop or a
  fluorescent fitting. It works out whether the recording has 50 Hz or 60 Hz
  hum, removes that and its harmonics, and leaves the speech alone. This is the
  single most effective thing in the list and it costs the speech almost
  nothing.
- **Takes out rumble.** Traffic, air conditioning, wind, the thump of the
  recorder being handled or put down on a table.
- **Lifts the consonants.** A few decibels in the band where consonants live,
  which is what makes mumbled speech easier to make out, and a small cut where
  room boom masks it.
- **Evens out the volume.** This is the big one for covert recordings. If the
  person you want is very quiet and something else in the room is very loud,
  it brings the quiet speech up and holds the loud parts down, and stops sudden
  bangs being painful when you are wearing headphones for an hour. On a test
  recording with the talker at the very bottom of the range it brought the
  quiet speech up by 16 dB and cut the gap to a loud bang from 28 dB to 10 dB.

**What it is not for.** Exactly as with noise reduction: it does **not**
separate one conversation from another. In a bar or a crowd it turns the other
voices up by precisely as much as the one you want — this is arithmetic, not a
limitation of the settings, and no strength setting changes it. It will not
rescue speech you cannot already hear.

**It cannot invent words.** This matters if a transcript may ever be
questioned. There is no model in this step guessing what a muffled word
probably was: it is a fixed filter and a volume curve, so every bit of sound
that comes out was in the recording. The report records exactly what was
applied — for example *"85 Hz high-pass; -3.0 dB at 350 Hz; +5.0 dB at 2.6 kHz;
50 Hz hum and 3 harmonics notched -40 dB; 3:1 toward -20 dBFS above 6 dB over
the noise floor"* — so it can be stated in writing rather than described
vaguely.

When you use it:

- The recording itself is never changed, and neither is the transcript. A
  separate copy is written beside the output as `<recording>.listening.wav`,
  for you to listen to. The words still come from the original audio.
- You need an output folder set, because the copy has to go somewhere. If
  there isn't one, the status log says so.
- **Do not use a listening copy for voice comparison or for building a
  reference profile.** It deliberately changes the balance of the voice, which
  is part of what a voiceprint measures. Speaker Profiles and Compare Speakers
  both refuse a file named `.listening.wav` and say why, and a whole-folder run
  skips it rather than transcribing the same hour twice.

### Replaying one line through the filters

If audio playback works on your machine, there is a second tick: **Use those
filters when playing a line back**. With it on, clicking a line in the
transcript plays that span through the same filters without writing any file.

This is usually the more useful of the two. When you are stuck on one hard
line and playing it over and over, turn it on and off and listen to the same
span both ways. If the filtered version is easier, use it; if it just sounds
different, you have learned that in ten seconds rather than after processing an
hour of audio. **Being able to hear it raw is the point** — it is the only way
to tell whether the filters are helping you or just flattering themselves.

### About Skip silence

**Skip silence** (*Advanced options → Audio and output*) passes over silent
stretches so a long recording with little talking finishes sooner.

On a quiet or surreptitious recording it can cut speech that is only slightly
above the noise. If it removes a lot, the banner at the end of the run says so
and names the recording. If speech seems to be missing, **turn Skip silence
off and run it again** — that is the first thing to try, before changing
anything else.

---

## 3. Working out who is speaking

Tick **Identify who is speaking** and the tool answers **How many people are
speaking?** before it will start. It has to be answered — it is the single
most useful thing you can tell it, and getting it wrong is expensive.

- **If you know the number, give it.** A two-person phone call transcribed as
  five speakers is the most common disappointment with this tool, and saying
  "2 people" prevents it outright.
- **Not sure (work it out)** lets the tool decide. Use it when you genuinely do
  not know, and expect to check the result.

When you give a count, **Speaker names (optional)** fields appear. Fill them in
and the transcript comes out with real names rather than `SPEAKER_00`.

### If the split comes out wrong

Use **Redo speaker separation…** under the transcript, choose the number under
**Try instead**, and press **Redo separation**. It splits the existing
transcript again with that number — **without transcribing it all over
again**, which on a long recording is the difference between a minute and an
hour.

The words stay exactly as transcribed. Speakers are numbered from scratch, so
any names you typed have to be put back afterwards.

### How well it does on your recordings

Short replies and interruptions are where speakers most often get mixed up, and
how often depends on your audio. [Measuring who-said-what](test-set.md) shows how
to label a few of your own recordings and score the tool on them, offline.

### Method and sensitivity

In *Advanced options* → *Speaker separation*, **Method** picks the engine.
Leave it on **Auto** unless you have a reason; the line under it says which
method Auto uses in your copy.

- **Nemotron** is what Auto uses wherever the copy includes it. It has been the
  best at quick back-and-forth and at people talking over each other, and
  faster than sherpa. It can tell up to eight people apart; for more, Auto uses
  one of the others. It uses the number of people you give: if it heard more
  voices than that, each moment of the extra ones goes to whichever of your
  speakers is most likely. If it heard fewer, it cannot split them, and the
  status says so. **Redo speaker separation…** with pyannote may do better
  there.
- **pyannote** is strong on noisy audio, and is what Auto uses in a copy
  without Nemotron.
- **sherpa** is the lightest, and fine on clean audio.

**Grouping sensitivity** only applies to sherpa, and only when you have not
given a count. Higher merges more (fewer speakers), lower splits more.

### Sharpen English word timings

Appears under *Speaker separation* only in a copy built with it, and is on
there. A quick reply's first word is sometimes timed a little early, inside the
end of the other person's turn, and goes to them: "Who" belongs to the next
speaker but is shown against the last. With this on, a second model finds
where each English word starts and ends before the words are given to
speakers. The words themselves never change, only their times.

- **English only**, and not when translating. For anything else the status
  says the timings were left as transcribed.
- A word it cannot spell — a number written as digits, a symbol — keeps the
  transcription's time.
- It is a **trial**: it was added to fix one kind of mistake and has not been
  measured on recordings like yours. The [test set](test-set.md) scores it
  against the words as transcribed, so you can see whether it helps.

The report names the model and how many words it re-timed.

### Operation profiles

*Advanced options* → **Operation profile** keeps your settings, and the voices
you have corrected, per operation rather than globally. Pick the profile you
are working under and the tool remembers what that work looks like — model,
options, and the voices it has learned from your corrections.

With **Recognise and learn speaker voices for this profile** on, a speaker who
sounds like a voice the profile has learned is **suggested**, not named. The
suggestion reads like this, on screen and in every saved file:

> [Viktor Marchenko (unconfirmed voice lead)] I'll be there at nine.

That is a lead from voice similarity — not an identification, and not a
finding. To deal with it, click the speaker tag and choose **Confirm or
correct '…'**:

- **Play a line** first, every time.
- **Confirm – I have listened** if it is them.
- If it is not, type the right name under **Not them? Type the right name:**
  and press **Use the name I typed**.
- **Leave as a suggestion** changes nothing.

Until you confirm or correct it, the marker stays, every saved file explains what it means, nothing is learned from
that speaker, and it cannot be saved to a subject. A turn shorter than three
seconds is never given a suggestion at all.

Names you confirm or correct are learned for next time. Samples learned this
way still wait for your approval before they count as a reference — see
[section 7](#7-reference-voices-speaker-profiles).

The buttons beside the profile are **New…**, **Save** (keeps the current
settings in it), **Export…** and **Import…** (to move a profile to another
machine) and **Delete profile…**.

Leave it alone if you only work one case at a time. It earns its place when
you are moving between several.

---

## 4. Fixing the transcript

Speaker separation on difficult audio is never perfect. The transcript is
editable, and correcting it is expected work rather than a sign something went
wrong.

| To do this | Do that |
| --- | --- |
| Rename a speaker everywhere | Right-click their `[speaker]` tag |
| Move one line to another speaker | Drag its `[speaker]` tag onto the other speaker's line, or right-click the tag and choose |
| Move a single word | Right-click that word |
| Move part of a line | Highlight the words (double-click selects one) and drag them onto the other speaker's line |

Moving part of a line is for when one person's sentence has been lumped into
the middle of another's; right-clicking the highlighted words offers the same
as a menu. A plain click plays, so it never changes anything. On a machine that
cannot play audio, a click opens the same menus as a right-click.

While you drag, the line it will land on is shaded, and holding the pointer at
the top or bottom edge scrolls the transcript. After a move the transcript
stays where it was, and the words that moved are marked for a moment.

Which voice is "Speaker 1" is arbitrary, so if two names have landed on the
wrong people it is one click to swap them.

**Find**, under the transcript, jumps through matches: Enter for the next,
Shift+Enter for the previous.

### Analyst notes

Right-click a line's `[speaker]` tag (or the line, without speakers) and
choose **Add a note…** to write down what you make of it: who you think it
is, what to check, what the background noise was. The note appears under the
line, in blue and marked ✎. Click it to change it; right-click it to delete.

- A note is yours, not the recording's. It is always labelled as an analyst
  note, so it is never read as something that was said, and the watch list
  never counts a word in it.
- It is pinned to the moment the line starts, so when a line is split or
  joined while correcting speakers, the note stays with what it was about.
- Notes are saved in the project. They go into saved transcripts, copies,
  the spreadsheet (a column of their own) and the analysis report, unless
  **Include analyst notes…** under Advanced options is turned off. Each
  records when it was written.

### Watch list

Names, places, call signs, anything you want picked out of every transcript:
under the transcript, **Watch** › **Edit list…**, one per line. Every
transcript is then searched for them as it is shown, on the Transcribe page
and in the live transcript, and each hit is highlighted in violet. The line
beside the buttons counts them ("Watch list: Ann ×2, the bridge ×1"), and
**Next hit** steps through them.

- Matched as whole words, in any case: "Ann" finds "ANN" but not "Anna" or
  "Joanne". A term of several words matches however it is spaced.
- Speaker tags are not searched, so a speaker you have named does not count
  as a hit; only what was said does.
- A hit means the transcript has those letters, and a miss means it does not.
  The model may spell a name another way, so a miss is not proof it was never
  said.
- The list is saved with your settings on this machine, and with an operation
  profile, so each operation can keep its own.

**Hard to catch a word?** The box beside **Stop audio** plays lines slower:
0.75× or 0.5× speed. The pitch stays the same, so a voice still sounds like
itself. Use it with the listening filters (Advanced options) for the worst
lines.

### Saving a passage as audio

Right-click a line's `[speaker]` tag (or the line, without speakers) and
choose **Save this line as audio…**; or highlight several lines and
right-click the highlight for **Save the selection as audio…**. It is for
briefing on a lead, or passing it on, without sending the whole recording.

- It is cut from the **original recording**, at the quality it was recorded,
  with a quarter of a second either side so the first and last words are not
  clipped. Nothing is filtered.
- It is named after the recording and the time range, for example
  `interview 00-12-34 to 00-12-50.wav`, and saved where you choose (your
  output folder, by default).
- Beside it, a `.clip.json` record says where it came from: the recording's
  name and SHA-256 fingerprint, the time range, the clip's own fingerprint and
  format, and the transcript lines it covers.

---

## 5. Getting the transcript out

Under the transcript:

- **Copy transcript** — to the clipboard.
- **Save as…** — a Word document (`.docx`), a spreadsheet (`.csv`) or plain
  text (`.txt`), picked in the dialog.
- **Analysis report…** — the transcript plus what produced it: which models,
  which settings, and a fingerprint of the source file. This is the one to
  export when the result may be questioned later.
- **Save project…** — writes everything, including your speaker names and
  corrections, to a `.litmus.json` file. **Open project…** brings it back so
  you can carry on in a later session.

Save a project whenever you have put real work into corrections. Re-doing them
is the most annoying way to lose an hour.

Three options under **Advanced options** change what is written:

- **Put the time on each line** starts every line of the text and Word
  transcripts (and a copy) with when it was said, as `[00:12:34]`, so a
  report can point at the moment in the recording.
- **Include analyst notes** puts your notes under their lines in text and
  Word transcripts, copies and the analysis report, labelled "Analyst note",
  and in their own column of the spreadsheet. Turn it off for a copy that
  holds only what was said.
- **Also save a spreadsheet (.csv)** writes one row per line beside the
  transcript: start and end (as times and in seconds), speaker, text, and
  whether the line has low-confidence words. It opens in Excel with every
  language intact. A line that begins `=`, `+`, `-` or `@` is stored with a
  leading `'`, so a spreadsheet shows it as text and never runs it as a
  formula.

---

## 6. A whole folder at once

Drop a folder onto the window, or use **Add a folder…**. Every recording in it
is queued, including those in its subfolders. **Add several files…** does the
same for a hand-picked set.

The queue tells you what it took and what it left:

> 4 recordings queued from 3 folders — carpark.m4a, handover.mp3,
> interview.mp4, phone call.wav. 3 other files ignored; 1 already-converted
> copy left out (interview.wav).

Notes, photographs and last run's transcripts are ignored. A WAV that looks
like the converted copy a previous run made from a video of the same name is
left out too, so running the same folder twice does not transcribe the same
hour again. If one of those is genuinely a separate recording, add it with
**Choose file** and it will be used.

**Transcribe recording** then works through the queue. Each file's output is
written to the output folder, or beside the source if you have not set one,
and each transcript appears as it finishes.

While recordings are queued, a file you choose or drop **joins the queue**, and
the queue is what runs. A file you had already chosen before adding a folder
joins it too. **Clear list** empties the queue and returns to single files.

**Two recordings with the same name do not overwrite each other.** A case
folder often holds `2026-09-01/interview.wav` and `2026-09-02/interview.wav`;
their transcripts are written as `2026-09-01 - interview.wav.txt` and
`2026-09-02 - interview.wav.txt`, and the Status tab says it has done this.
Recordings whose names are already unique keep them.

**A recording it cannot read does not stop the run.** The failure is recorded,
the rest are transcribed, and the banner at the end says how many of how many
succeeded and what happened to the others. The detail is in the Status tab.
This matters when you leave a folder running overnight.

**Transcribed and saved are counted separately.** If the output folder goes
away part-way through — a drive unplugged, a network share dropped — the
banner says so ("Transcribed 47 of 47 recordings and saved 46") instead of
reporting a clean finish over a folder with nothing in it.

---

## 7. Reference voices: Speaker Profiles

A **profile** is a reference voice for a person you can already identify —
built from recordings you already have and are confident about. It is what a
later comparison is measured against, so what goes into it decides what every
comparison is worth.

### Building one

1. **New profile**, and name the subject.
2. **Add a recording** — a historical recording containing them.
3. Answer **Which speech is the subject?**
   - *The whole recording is this subject* — for a recording of them alone.
   - *Several people: separate speakers and let me pick* — for a conversation.
     Say **How many people?** if you know; on a long or poor recording that
     keeps one voice from being split in two. *Not sure* lets the tool decide.
     You then pick which speaker is them. Each speaker has **▶ Play sample**
     (their longest turn); listen before choosing, because the speaker numbers
     only reflect the order they were found. Nothing is chosen for you, and
     Cancel adds nothing.

   While the recording is being added, a progress bar and **Cancel** appear
   under the page title. Cancel stops it at the next step; nothing is added
   to the profile.
   - *I'll give the time ranges* — type the spans yourself, e.g.
     `0:10-0:45, 1:20-2:00`.
4. Repeat with more recordings. More speech, from more occasions, in more
   conditions, makes a better reference.

**Reference samples** lists what the profile holds, each with its quality and
where it came from. The summary above it says how much **Reference speech**
the profile has, how many **Trusted samples**, and which **Voice model**
measured them. **Remove sample** takes out anything you are not happy with.
**Delete profile** removes the subject and all its samples, after asking.

The voice model matters. A profile made by a different model is **always
refused** for comparison rather than measured anyway — the number would be
meaningless. (The *Allow a profile whose voice model cannot be verified*
option in Compare Speakers is only for an older profile that never recorded
which model made it, not a way around that refusal.)

### Samples awaiting review

When you correct a speaker in a transcript, the tool can learn that voice — but
it never folds it into a trusted reference on its own. Those samples wait under
**Awaiting review** until you press **Approve sample**. Listen before you do.
A sample approved carelessly quietly degrades every comparison that follows,
and nothing later will point back at it as the reason.

### For a conversation, the easier route

Transcribe it first with **Identify who is speaking** on, correct the speaker
tags there, then use **Save speaker to profile…** under the transcript. Choose
**A new subject** or **An existing subject**, then **Add samples**. It is
usually less work than picking spans by hand, and the samples still wait for
your review.

### Moving profiles between machines

**Export…** writes a profile to a file; **Import…** reads one in. Both are
offline. A profile contains voice measurements and the case information you
typed — treat the file with the same care as the recordings it came from.

If the subject being imported is already on this machine, you choose:

- **Keep both**, the safe choice: nothing is lost, and you can delete
  whichever copy you decide against;
- **Replace**, which discards the copy on this machine, with any samples the
  imported file does not have;
- **Skip it**, which leaves this machine's copy as it is.

---

## 8. Comparing a voice: Compare Speakers

This measures how similar a speaker in a questioned recording is to a
reference profile. The page is three numbered steps, in order:

1. **Reference speaker** — pick the subject whose profile you are measuring
   against.
2. **Questioned recording** — choose the recording, then answer **Whose voice
   should be measured?**: the whole recording, or one speaker in it. For one
   speaker, say **How many people?** if you know, then pick the speaker after
   listening to each (**▶ Play sample**).
3. **Result** — what was found. While it is being measured, **Cancel** beside
   the progress bar stops it; nothing is compared or recorded.

### Straight from a transcript

Click a speaker's name in the transcript and choose **Compare '…' to speaker
profiles…**. This page opens with that recording, the speaker's lines filled in
as **Only these parts of the recording**, and searches every profile at once.
It uses the lines as the transcript has them now, your corrections included,
so correct the speaker tags first. The comparison record says whose lines
they were. The result reads exactly as any other search: similarity bands and
leads to look into, never an identification.

### Reading the result

The result is a **similarity band**, not a verdict:

| Band | What it means |
| --- | --- |
| **High similarity** | The questioned speech is highly similar to the reference voice. |
| **Intermediate similarity** | Moderately similar. |
| **Low similarity** | Not similar. |
| **Insufficient data** | There was not enough speech to measure. Not a result. |

**Insufficient data** is not a weak answer — it is no answer. The minimums are
3 seconds of questioned speech and 10 seconds of reference speech, and below
those the number would be noise.

A score out of 1.00 is shown alongside the band. It is a similarity
measurement. It is **not** a percentage, not a probability, and not a
likelihood that the two recordings contain the same person — see
[section 13](#13-what-the-results-do-and-do-not-mean).

### Window by window

Under the result, one bar for each 8-second window of the questioned speech,
each compared on its own with the reference, against the **High** and
**Intermediate** lines. A single window scores lower and varies more than the
whole selection, which averages them, so read the pattern, not one bar:

- **Bars at about the same height** — the speech you selected behaves like
  one voice throughout.
- **One bar well apart from the rest** — LITMUS names it under the strip
  (0.15 or more from the typical window). Click it to listen: a second voice,
  or a burst of noise, in one window moves the whole score.
- **Bars that wander** — the selection may hold more than one person; check
  the speaker separation, or select the speech by hand.

An outlined empty bar is a window that was not used (too little speech in
it); point at it to see why. Where turns were joined to make a window, the
bar plays the longest of them. Where the audio on either side is too little
to assess, the bars are not drawn and the reason is given instead: under
**Insufficient data** there is nothing to read.

After **Search all profiles**, the strip and the conditions are shown against
the first profile in the ranking, and **Windows and conditions against** picks
any other. This is worth doing whenever a search finds a lead on a recording
with more than one person in it: a lead on the whole recording can rest on the
speech of one of them, and the window that drops against the lead's profile is
often the window that rises against someone else's.

### Recording conditions

How the questioned recording and the reference samples were made, side by
side: how much speech each has, the **frequency range** (how high the sound
reaches: about 4 kHz or less through a telephone line, 7–8 kHz from a good
recording), how far the speech stands above the background, and clipping.
LITMUS points out the differences that matter: a telephone recording against a
full-band reference, much more background noise on one side, clipping, or
under 10 seconds of questioned speech.

These lower similarity **whoever is speaking**. A Low or Intermediate result
on mismatched recordings says less than it would on matched ones; they say
nothing about who it is. Reference samples enrolled before this version did
not record the frequency range and show **not measured**; samples added from
now on record it.

The window scores and the conditions are in **Full result text**, **Copy
result** and exported reports as well (for a search, against the first profile
in the ranking).

**Thresholds…** (under **Advanced options**) shows the exact values in force. They are conservative
starting points, not figures calibrated against your recordings, and they are
recorded in every exported report so a result can always be read against the
settings that produced it.

**Export this result…** writes the result on screen — a comparison or a search
of all profiles — with everything needed to check it later: the recording and
its SHA-256, the models, the thresholds, and the caveats. The open transcript
is attached only when it is of that same recording.

**Export session report…** writes every comparison and search made on this
page since LITMUS opened, in order. **Start a new session report** begins
that list again; it does not touch Comparison History, which keeps every
record.

---

## 9. Comparison History

Every comparison this copy has run, with the recordings and settings used.
Useful for two things: finding a result you ran last week, and showing how a
conclusion was arrived at. **Export as CSV…** takes the lot out. **Delete
entry** removes one record, after asking; the recording and the speaker
profile are not affected.

The caveats recorded at the time are kept with each entry — so a result cannot
later be read as cleaner than it was.

---

## 10. Live

**Live** transcribes an incoming stream, or a microphone on this PC, as it
arrives.

1. Under **Listen to**, choose **A stream** or **A microphone on this PC**.
2. For a stream, type its **Stream URL**. **Test connection** checks it
   before you start. For a microphone, see [A microphone](#a-microphone).
3. **Language** works as on the Transcribe page. Leave it on **Auto** for
   English.
4. To keep the text as it arrives, tick **Save to file** and **Choose…** where.
5. Press **Start live transcription**, and **Stop** when you are done.

How it listens is under **Advanced options**, shut until you open it:

- **Model.** A small one (`base.en` or `small.en`) keeps up with speech as
  it comes. The `.en` models take English only: with **Language** set to
  anything else, the page will not start with one, opens Advanced options
  and says so. Choose a model without `.en` in its name.
- **Chunk length (seconds)** trades delay against smoothness: shorter is more
  live but choppier.
- **Skip silence** passes over stretches where nobody speaks.
- **Wait for an incoming connection (this PC hosts the stream)**: tick it
  only if the source sends straight to this PC.
- **Speaker separation method**, in a copy that can separate speakers.

Under the transcript, **Copy** and **Clear** do what they say, and **Open in
its own window** puts the live transcript on a second screen; it keeps running
there.

**Show who is speaking** (in a copy that can separate speakers) labels the
live transcript by speaker, a little behind the words. Telling one voice from
another takes more than a few seconds of each, so:

- New lines appear at once marked **[…]**. About every 20 seconds the last ten
  minutes are gone over and those lines get a speaker.
- **An earlier line can change speaker** on a later pass, because by then more
  of each voice has been heard. The saved file is rewritten to match; what the
  file held before the session is kept at the top.
- When you press **Stop**, the end is checked once more. The status says when
  that is done.
- Give **People speaking** if you know it, as on the Transcribe page.
  **Speaker separation method**, under Advanced options, is the same choice
  as there.
- It runs beside the transcription on the same processor. On a slow machine,
  both fall further behind; use the smallest model that is good enough.
- Someone who has said nothing for more than ten minutes may come back under a
  new speaker number.

### A microphone

Under **Listen to**, choose **A microphone on this PC**, pick it from the list
(**Refresh** looks again after you plug one in), and press **Start live
transcription**.

- **Everything it hears is kept.** A microphone's audio exists nowhere else, so
  the whole recording is saved as a WAV file in **Keep recordings in** (your
  Documents folder's *LITMUS recordings*, unless you choose another), named
  after the time it started. It is saved as the microphone sent it, not
  reduced to what the live transcription uses.
- **While it records**, a red line under the buttons names the microphone and
  counts the time. If it says the recording ended, the microphone stopped
  sending (unplugged, or taken by another program): press **Stop**.
- **When you press Stop**, a small record is written beside the recording,
  ending `.capture.json`: which microphone, when it started and stopped, the
  model used live, and the file's size and SHA-256 fingerprint. The status line
  says where the recording is.
- **"The microphone is sending only silence"** means ten seconds of nothing at
  all: the microphone is muted, or Windows is not letting desktop apps use it
  (Settings, Privacy & security, Microphone). The recording carries on, but
  will be silent until that is fixed.
- The live transcript is a quick look. For the careful one, open the kept
  recording on the **Transcribe** page afterwards, with a larger model.

Recording people is governed by law and by your office's rules. The tool does
not decide whether you may; it only makes plain that it is recording.

### Streams and the network

The Live page does not keep a stream's audio. For a transcript you need to rely
on, record the stream as well, and transcribe the recording on the Transcribe
page afterwards: that hears all of it at once.

A stream is the one thing in LITMUS that uses the network, and only where you
tell it to: it reads the **Stream URL** you give it, or waits for an incoming
connection when you ask this PC to host. Nothing is sent out, and the
transcription itself still happens here. On a machine that is meant to stay
isolated, use a microphone or nothing on this page; a microphone uses no
network.

---

## 11. Translating documents, emails and chats

**Translate** turns foreign-language text into English: pasted text,
documents, exported emails and chats, and forensic reports from Cellebrite and
AXIOM. It works entirely on this machine, with the language packs inside the
bundle: nothing is uploaded, and no online translation service is involved.

It is for **triage**: finding what is in a foreign language, roughly what it
says, and what needs a qualified linguist. It is not a certified translation —
see [section 13](#13-what-the-results-do-and-do-not-mean).

### Choosing the language

**From** lists the languages this copy has a pack for. **To** is always
English.

- **Auto-detect language** is the right choice for most work, including
  documents that mix English with another language.
- Choose a language when one script is used by several languages (Farsi
  rather than Arabic, say). It decides for every paragraph in that script;
  paragraphs in other languages are still detected.
- Choose a language written in Latin letters (Spanish, French, Indonesian)
  when you know a document has it but little of it: a few short messages in a
  long English chat. That tells the tool to look for it in the short lines
  (see [What it can miss](#what-it-can-miss)).
- Choose **Chinese (traditional)** for a scan printed in Traditional
  characters (Taiwan, Hong Kong). Left on automatic, a Chinese scan is read
  as Simplified, which reads Traditional print too, with a few more
  mistakes. Typed text needs no choosing: each passage goes to the pack for
  its own characters, where this copy has both, and a short line that could
  be either goes with the rest of the document.
- **English (OCR only, no translation)** pulls the text out of an English scan
  or image without translating anything.

### One document, to read and check

1. Paste the text into **Paste the text to translate**. For an image or PDF,
   use **Extract from image/PDF…**, or drop the file on the box. The text it
   reads appears in the box. Correct anything misread before going on.
2. Press **Translate**. The English appears under **Result**.
3. **Copy** it, or **Save as Word…**.

Under **Advanced options**, tick **Keep the original under each translated
paragraph** to have each original paragraph under its translation, for
checking.

### A forensic report, or many files

1. Under **Files**, press **Add files…**, or drop the files on the card. A
   report saved as a web page (`.html`) is added the same way: see
   [A report saved as a web page](#a-report-saved-as-a-web-page). For
   conversations exported one at a time, or a folder of chat text files,
   press **Add folder…**: see
   [Conversations exported one at a time](#conversations-exported-one-at-a-time)
   and [A folder of chat text files](#a-folder-of-chat-text-files).
2. Under **Write each PDF or web page as**, choose **Side by side** (the
   default) or **Reading copy** (both are described below).
3. Press **Translate files**. If files it would write already exist, it asks
   first: **Yes** replaces them, **No** skips those files, **Cancel** stops.

That is all a report or a chat export needs. Everything else is under
**Advanced options**, below the Files card, shut until you open it. What is
set there is remembered.

| Under | Option | To start with |
| --- | --- | --- |
| What is written | Keep the original under each translated paragraph | off |
| What is written | A Word copy | off |
| What is written | A text listing of the passages | on |
| What is written | The text as it was read, before translation | off |
| Reports and chats | List the conversations of a chat export | on |
| Reports and chats | Write each conversation of a PDF on its own as well | off |
| Reports and chats | Leave the source file lines out of the copy of a web page | on |
| Reports and chats | Write a web page as a side-by-side PDF instead | off |
| Pictures | Read the text in every picture, small ones too | off |

See [Where the files go](#where-the-files-go) for the copies,
[A chat export with many conversations](#a-chat-export-with-many-conversations)
for the two boxes about conversations, and [Pictures](#pictures) for the
last.

When a side-by-side batch finishes, **Result** lists what each PDF held: how
many pages have foreign-language text, and how many passages in which
language. That is the quickest way to see which files need a linguist. Any
file that was skipped is listed there too, with the reason.

### Where the files go

Everything written for a PDF, an image or a web page goes into a folder of
its own beside the original, named after it: `report.pdf` gets the folder
`report translation`. A batch of twenty reports leaves twenty folders beside
them and nothing else, and each folder can be handed on as it is. A text file
has one translation, `<name>.en.txt`, which stays beside it.

The translation itself is always written: the side-by-side PDF, the copy of
a web page with its English in it, or the reading copy as text. Three more
copies can be written, each with a box under **Advanced options → What is
written**. Only the text listing is ticked to start with:

| Box | File | What it is for |
| --- | --- | --- |
| **A Word copy** | `<name>.en.docx` | The passages as a table for a linguist to work in; for a reading copy, the translation as a Word document. On a long report it is the slowest copy to write. |
| **A text listing of the passages** | `<name>.en.txt` | Every passage with its English as plain text, for searching. |
| **The text as it was read, before translation** | `<name>.ocr.txt` | What was read from the file, to check against when a scanned page translates oddly. |

The translation needs none of the three. They are made from what was read,
and are never read back, so a box that is clear means a file that is never
written. Two exceptions, both on the side of not losing work:

- If the side-by-side PDF cannot be written, the text listing is written
  whether its box is ticked or not, so the translation is not lost.
- With **From** on **English (OCR only, no translation)**, the text as it was
  read is the result, so it is always written.

A file with no foreign-language text gets a folder only if there is something
to put in it: the text as it was read, when that box is ticked.

Files from a version before this one, written beside the originals, are left
where they are.

### Side by side: forensic reports and chats

Side by side suits Cellebrite and AXIOM reports, chat exports and anything
else where a passage has to be found again. It does not depend on which tool
made the PDF. It finds each table cell, message and paragraph by where it sits
on the page, so a timestamp, a sender and a message body are kept apart.

Each PDF gets these files, in its folder (see
[Where the files go](#where-the-files-go)):

- `<name>.en.pdf`, which opens with a page saying:
  - what the file was (its name and SHA-256);
  - which languages were found, on which pages;
  - what could not be translated;
  - which versions of LITMUS, Argos and the language packs made the
    translation.

  Then comes each original page that has foreign-language text, unchanged on
  the left, with its foreign passages highlighted and numbered. The English
  for each number is on the right, level with it where there is room.
  Passages in red are in a language this copy has no pack for. Pages with no
  foreign-language text are left out, and listed on the first page.
- `<name>.en.docx`: the same passages as a table (page, number, language,
  original, English), for a linguist to work in.
- `<name>.en.txt`: the same as plain text, for searching.
- `<name>.ocr.txt`: all the text extracted from the PDF.

The last three are each written unless you clear their box.

The PDF draws the English in a standard font, so a word the translation left
in the original script shows as `[?]`; the Word copy shows every character.

### A chat export with many conversations

A report of a phone's chats prints one conversation after another, often over
thousands of pages. Each conversation starts with a box that names its
participants, and nothing else in the file says where one ends and the next
begins. LITMUS finds each of those boxes by its **Participants:** line, the
way Cellebrite prints it whichever app the chat is from, and takes everything
up to the next box as that conversation.

Two boxes under **Advanced options → Reports and chats** say what is made of
them.

**List the conversations of a chat export at the front, and as a
spreadsheet** is ticked unless you clear it. With it:

- `<name>.en.pdf` has a list after its first page. Each row shows a picture of
  the conversation's box, exactly as it is in the original, and beside it:
  - the pages of the original the conversation runs over;
  - how many foreign passages were found, in which languages;
  - the page of this file it starts on.

  A conversation with no foreign-language text is in the list, marked "Not in
  this file".
- The PDF opens with a **bookmark** for each conversation that has
  foreign-language text, named by its number and participants in whatever
  script they are written. Clicking a row of the list goes to its
  conversation too.
- Each translated page says which conversation it is in, beside its page
  number.
- `<name>.en.conversations.xlsx` is the same list as a workbook, one row for
  each conversation: its number, its participants, the other lines of its box
  under the names the report gives them (start time, source app), its first
  and last page, its passages and languages, and its page in the side-by-side
  PDF. Sort or filter it to find one person's conversations, or one app's.
  Everything from the report is stored as text: a telephone number keeps its
  `+`, and nothing is worked out as a formula.
- `<name>.en.txt` has the list at its top, and a heading where each
  conversation starts.

**Write each conversation of a PDF on its own as well, in a folder beside
it** is not ticked unless you tick it. With it, a folder named `conversations`,
inside the file's own folder, gets:

- for each conversation with foreign-language text, a side-by-side PDF and a
  text listing, named by its number and participants
  (`012 +15550100 Hans Brandt, ….pdf`);
- `conversations.xlsx`, the list again, with the file of each.

The page numbers and passage numbers in these are those of the whole file, so
a passage is called the same wherever it is read. Each PDF carries its own
copy of the report's fonts, so the folder is larger than the whole PDF: in a
test of 2,000 made-up conversations it came to 109 MB against 44 MB.

Worth knowing:

- A conversation's number is its place in the file, counted from 1. It is
  not a number the report gives.
- Everything up to the next box counts as part of a conversation, including
  another section of the report that follows the last chat.
- Foreign-language text before the first box (a cover page, a contents list)
  is kept together as "Before the first conversation".
- A file with fewer than two such boxes is written as usual. If you asked
  for each conversation on its own, Result says none were found.
- A report that names the participants some other way is not split. Tell
  whoever maintains LITMUS what the box looks like.
- If **System status** shows **PDF bookmarks (pypdf)** as not installed, the
  list is there without bookmarks and without rows that can be clicked.

### A report saved as a web page

Cellebrite can save the same report as a PDF or as a web page (HTML). The
web page is the copy to use when the PDF is the poorer one: one PDF export
drew every chat bubble with its sender and its time and left out what was
said, while the HTML export of the same report had the messages. It is also
the only copy from which a picture a message carried can be opened.

The HTML export is a folder: `Report.html`, and beside it the folders its
pictures and attachments are in (`attachments`, `icons`, `party_photos`,
`resources`). **Leave the page in its folder**, and add `Report.html` under
**Files** as you would a PDF. LITMUS follows the page's own links to the
files beside it; there is nothing else to add.

With **Side by side** chosen, a folder `Report translation` is written
beside the page, inside the export folder. Nothing Cellebrite wrote is
changed. It holds:

- `Report.en.html`: **the report as it was, with the English in it.** Open
  it in a browser. Every box, bubble and link is the report's own. Under
  each passage in another language is a green box with its number and its
  English. A red box is a language this copy has no pack for. The one
  thing left out is the files of the extraction each message and
  conversation was read from: see
  [Without the Source Info blocks](#without-the-source-info-blocks).
- A list of the conversations at the top of that page, when the report has
  more than one. Each row leads to its conversation. Above each
  conversation is a line that says which it is and who is in it, and leads
  to the one before, the one after, and back to the list. A button in the
  corner of the window goes back to the list from anywhere.
- `pictures`: a page for each picture a message carried that text was read
  from. See [The pictures of a web page](#the-pictures-of-a-web-page).
- `Report.en.txt`, `Report.en.docx`, `Report.ocr.txt` and
  `Report.en.conversations.xlsx`: the same extra copies a PDF gets, each
  with its tick box. The passages have the same numbers in all of them.

The top of `Report.en.html` records what the file was (its name and
SHA-256), what was found, and which versions of LITMUS, Argos, the
language packs and Tesseract made the translation.

Keep the folder where it is. The copy shows the report's pictures and
styles from the export folder around it, so moved out of that folder it
loses them. The export folder as a whole, translation inside, can be copied
or handed on.

A line that only says who a message is from is left as it is written, as in
a PDF.

#### The pictures of a web page

A message's picture is shown in the report as a thumbnail, too small to
read, with a link to the file in `attachments`. LITMUS reads the file
itself at its full size, with OCR, and translates what it says with the
rest of the report.

- Under the thumbnail, the report copy shows the English of what the picture
  says, and a link: **Open the picture with its translation**.
- That link opens a page with the picture at its full size, each passage
  that was read marked on it with its number, and beside it a table of the
  passages as read and in English. Under the table is everything OCR read
  from the picture, English included.
- **A picture that gave nothing to translate says so**, in a grey line under
  its thumbnail: no text was read from it, or the text read from it is not
  in another language (with a link to the picture beside what was read), or
  it could not be read. No picture a message carried is passed over in
  silence. "No text was read" under a picture that plainly has text means
  OCR did not find it: read that picture yourself.
- Each picture is read twice, prepared in two ways, and the two readings are
  made one. Read once, a picture of a screen loses its pale grey print and
  the print on its coloured buttons. A photograph larger than any screen is
  read once.
- A picture is known by what the file holds, not by its name: Cellebrite
  names the pictures of some apps `21.pic`.
- Thumbnails, icons and contact photos are not read. Tick **Read the text in
  every picture, small ones too (slower)** to read every picture the page
  shows.
- A report with thousands of pictures takes a long time: each one takes a
  few seconds. The status line counts them, and **Cancel** stops.
- Only files inside the export folder are opened, whatever the page links
  to.

OCR misreads, more so on photographs than on screenshots. The page for a
picture shows it beside what was read so that the two can be compared.

#### Without the Source Info blocks

Under every message Cellebrite writes **Source Info:** and the files of the
extraction the message was read from, with the place in each: several long
lines under a message that may be two words. In a conversation of any
length they are most of the page. The box a conversation starts with names
its files the same way, after **Source file:**.

**Leave the source file lines out of the copy of a web page (Source Info,
Source file)**, under **Advanced options → Reports and chats**, is ticked to
start with. The copy is then written without them:

- The messages follow one another as they do in the app, and the box of a
  conversation goes from **Account** straight to **Body file**. Nothing
  else of the report is left out.
- The top of the copy, the text listing and **Result** say how many
  messages and how many conversations they were left out of.
- They are left out of the text listing, the Word table, the list of
  conversations and the text as it was read as well, and nothing in them is
  translated.
- **The report itself keeps them.** `Report.html` is not changed. To cite
  where a message was read from, look the message up there.
- They are left out only where they are plainly what they are: the words
  **Source Info:** under a message, or **Source file:** in a box, followed
  by files of the extraction. Anything else is left as it is, so a block
  set out in a way LITMUS does not know stays in the copy.

Clear the box to have the copy hold all of it, as the report does. It has
no effect on a web page written as a PDF, which is the page as the browser
prints it.

#### As a PDF instead

Under **Advanced options → Reports and chats**, tick **Write a web page as a
side-by-side PDF instead** to get the same kind
of PDF a PDF report gets. The browser already on the machine (Microsoft
Edge, or Google Chrome if there is no Edge) prints the page to a PDF without
opening a window, and that PDF is translated like any other:

- The printed PDF is kept as `Report.printed.pdf`. The first page of
  `Report.en.pdf` records the web page's SHA-256, the browser and version
  that printed it, and the printed PDF's SHA-256.
- Nothing leaves the machine. The browser is started with its own network
  use off and every address pointed at nothing, and with a profile of its
  own that is deleted afterwards.
- The page numbers are those of the printed PDF, where the browser decides
  the page breaks.
- The pictures the page links to are not read this way; only what the page
  itself shows is in the PDF.
- If no browser is found, or it will not print (a policy on the machine can
  stop it), the page is written as a copy with its English in it after all,
  and **Result** says why.

#### Worth knowing

- This was built from the layout of a Cellebrite HTML report and tested on
  made-up pages laid out the same way. It has not yet been run on a real
  export. The page is read as text and tags without being taken apart, so
  a report written differently should still come out whole; what can differ
  is whether its conversations and its Source Info blocks are found.
- The conversations are found by the **Participants:** line of the box each
  starts with. A page with fewer than two is written without a list.
- One page for the whole report, as Cellebrite writes it. A very large
  report makes a large page, which a browser opens slowly.
- A page that builds what it shows with a script has little text to find.
  **Result** says so; print that one as a PDF instead.
- Anything the page asks for from the internet is not fetched by LITMUS.
  Opened in a browser on a machine with a network, the copy asks for what
  the original asks for, no more.
- An HTML file can be edited, like a Word one. The copy is for reading and
  finding; the report it was made from, and its SHA-256, are the record.
- Before giving up on a PDF with empty bubbles, try **Extract from
  image/PDF…** on it. If the text is in the file it will be read, whatever
  the bubbles show. If only the English comes out, the messages are not in
  that PDF, and the web page is the way.

### Conversations exported one at a time

An older extraction can make the forensic tool unsteady when many
conversations are exported at once, and exporting them one at a time is the
way round it. Each export then makes a folder of its own: the report in it
(a PDF or a web page, whichever you chose), and with a web page the pictures
and attachments it shows. Translated one by one they come back as as many
translations again.

Keep the export folders together in one folder, with nothing else in it:

```
Exports\
    Chat 1\   Report.html   and the folders of what it shows
    Chat 2\   Report.html   ...
    Chat 3\   Report.html   ...
```

Press **Add folder…** and choose that folder (`Exports` here), or drop it on
the Files card. It is listed as one entry, `Exports (folder)`. **Translate
files** then puts the reports together as one and translates that one, in a
folder `Exports translation` written beside `Exports`:

- **Reports saved as web pages** become `Exports.html`: one page with every
  report in it, one after another in the order of their folders' names
  (`Chat 2` before `Chat 10`). Each starts under a grey line that names its
  file and gives its SHA-256. Its pictures and attachments are not copied:
  the page leads to them where each export keeps them, so keep `Exports`
  and `Exports translation` side by side. `Exports.en.html` is that page
  with the English in it, and one list at the top for the conversations of
  every export. See
  [A report saved as a web page](#a-report-saved-as-a-web-page).
- **PDFs** become `Exports.pdf`: the pages of each, one PDF after another,
  with a bookmark where each begins. `Exports.sources.txt` beside it lists
  each PDF, the pages it has in the whole, and its SHA-256.
  `Exports.en.pdf` is the side-by-side translation of the whole, with one
  list of conversations and one set of bookmarks.

Worth knowing:

- The exports themselves are not changed, and nothing is written in their
  folders.
- A report is looked for in each export's folder, and one folder further
  down if it is not there. What an export keeps in folders beside its
  report is never taken for a report.
- One kind at a time. If some exports are web pages and some are PDFs, the
  web pages are put together and each PDF is named under **Skipped**; put
  the PDFs in a folder of their own and add that.
- A report that cannot be read is left out and named under **Skipped**; the
  others are still put together.
- Putting PDFs together needs **PDF bookmarks (pypdf)** in this copy
  (**System status** shows it).
- Links inside a report that jump to another place in the same report may
  land in the first report of the page that has a place of that name.
  Links to pictures and attachments are not affected.

The list of conversations, the bar over each conversation in a web page and
the bookmarks of a PDF name each conversation by its name where it has one,
and otherwise by its participants as its box gives them.

### A folder of chat text files

Cellebrite writes each conversation of an extraction as a text file as well:
`chat-1.txt`, `chat-2.txt` and so on, the **Body file** each conversation's
box names. Now and then those files are all that is handed over. Added one
at a time they come back as as many translations again, with nothing to say
which is which.

Press **Add folder…** and choose the folder the text files are in, or drop
the folder on the Files card. It is listed as one entry, `chats (folder)`.
**Translate files** then does two things:

1. **Puts the text files together as one page.** A folder `chats
   translation` is written beside the folder, and in it `chats.html`: every
   text file of the folder, one after another in the order of their numbers
   (`chat-2` before `chat-10`). Each starts with a box that names the file
   and gives its SHA-256. Under the box are the lines of the file, as they
   are in it. Nothing in a file is left out, moved or changed, and the files
   themselves are not touched.
2. **Translates that page like any report saved as a web page.**
   `chats.en.html` is the page with the English under each passage in
   another language, and a list of the conversations at the top, one for
   each file. See [A report saved as a web page](#a-report-saved-as-a-web-page):
   everything said there of the copy, the list and the extra copies holds
   here. With **Write a web page as a side-by-side PDF instead** ticked
   (Advanced options), the page is printed and you get `chats.en.pdf`.

Worth knowing:

- Only the `.txt` files directly in the folder are taken, not those in
  folders inside it.
- Where a file starts with lines such as `Start Time:` and `Participants:`,
  they go in its box, and the list names who is in each conversation. A
  file without them is listed by its name.
- A file that is not saved as UTF-8 cannot be read reliably and is left out
  of the page. The page says so where the file would have been, and so does
  **Result**.
- **This was built without a real file of this kind to go by.** It does not
  depend on how the file is laid out: every line of it is on the page, and
  every line in another language is translated. If the page reads oddly for
  the files you have (messages run together, or the box takes lines it
  should not), that is what to report.

### Reading copy: emails and letters

**Reading copy** writes the translation as continuous text, which is easier to
read through. Each PDF or image gets, in its folder:

- `<name>.en.txt`: the translation;
- `<name>.en.docx`: the translation as a Word document, with **A Word copy**
  ticked;
- `<name>.ocr.txt`: the extracted text, exactly as it came out, with **The
  text as it was read, before translation** ticked.

Images are always written as a reading copy.

When a PDF holds emails (an Outlook or eDiscovery export, or the emails of a
forensic report), the reading copy is laid out one email at a time, and shows
only what a reader needs:

- **A list of the emails first:** each one's number, date, sender, recipients,
  subject in English and page, to pick out the ones worth reading.
- **Each email** with its date, From, To and Cc lines exactly as written, its
  subject translated with the original underneath, the names of its
  attachments, the page of the original it starts on, and what it says.
- **Transport headers are left out.** The lines mail servers add to a message
  (Received, DKIM-Signature, X-Mailer and the rest) tell a reader nothing
  about what was said. A name or subject the headers hold in encoded form
  (`=?UTF-8?B?...?=`) is put back as text.
- **So are the fields a report prints round each message:** folder, status,
  source file, hashes. The copy says how many lines were left out and which
  kinds. They are all still in the original and in `<name>.ocr.txt`.
- **Banners, running headers and page numbers** that repeat on every page are
  left out too, and listed at the end.

A line is only left out when it sits among an email's header fields or under
its body. A line of the message itself that happens to start "Status:" or
"Received:" stays where it is.

A report that sets each record out as a table of field names and values, as
AXIOM does ("Sender Name", "Recipients", "Subject", "Body", "Headers", with
no colon), is read by where its columns sit, so each name is put with its
value. Such a report prints the message's own headers after what it says,
often over several pages; they are left out all the same.

Two limits:

- **Emails printed one to a row**, with From, Subject and Body in columns
  across the page, are not taken apart this way: the cells of a row come out
  of the PDF run together. Use side by side for those.
- **A message forwarded inside another** stays part of the one that forwards
  it when it follows a line such as "Forwarded message". Without such a
  line it is shown as an email of its own.

### What it leaves alone

Each paragraph or passage is looked at on its own. Foreign ones are
translated. English, names, addresses and numbers are left exactly as written,
and cost no time.

A name or phrase in another script inside an English sentence is translated
where it stands, in square brackets, and the rest of the sentence is not
touched: "Transfer the money to [Wang Jianguo] tomorrow". The original is
beside it in every product.

In a side-by-side translation, a line that only says who a message is from or
to ("From: 20481375" and a nickname) is left as it is written, and is not
marked. A name put through a translator comes out as something else, and a
chat report prints that line with every message. Only a line of names counts:
anything after the label that reads as a sentence is translated like any
other text. The members named in the box at the start of a conversation are
still translated with the rest of that box, once for each conversation.

A passage in a language this copy has no pack for is left as it is and marked
"not translated: no language pack". That includes scripts the tool can name
but not read, such as Georgian, Armenian, Ethiopic or Bengali. Those passages
need a linguist anyway.

### What it can miss

Finding no foreign-language text does not show there is none. Every
side-by-side product says so on its first page. Three things can pass
unnoticed:

- **Short messages in a language written in Latin letters.** A few words of
  Spanish cannot be told from English on their own. The tool judges short
  lines against the rest of the document: once a chat as a whole shows
  Spanish, its short Spanish lines are caught too. On test chats it caught
  about four in five, and flagged no English. One-word messages still slip
  through, and so do a few foreign lines in a long English chat when they
  have no accented letters. If you know the language is there, choose it
  under **From**.
- **A language typed in Latin letters instead of its own script.** Pinyin, or
  Arabic in chat spelling, is not recognised at all. It reads as English to
  the tool.
- **Text in pictures**, unless you ask for them to be read (next).

### Pictures

A report page with text of its own can also hold pictures with text in them:
a screenshot of a chat, a photographed letter. Their text is not part of the
page's text.

- **Large pictures are always read** with OCR: any picture at least a third
  of the page wide. Some reports show each message as a picture of it (AXIOM
  does this with the body of an email), and then everything the message says
  is in the picture.
- **Small pictures are counted, and read on request.** A chat export can hold
  thumbnails by the thousand. The first page of the side-by-side PDF says how
  many pictures were not read and on which pages, and so does **Result**.
  Under **Advanced options**, tick **Read the text in every picture, small ones too (slower)** to read
  them, which adds a few seconds for each.
- What is found in a picture is marked on it and translated like any other
  passage, and in a reading copy it stands where the picture was.
- A picture is read in the language chosen under **From**. Leave **From** on
  Auto-detect when a report's pictures may be in more than one language.

OCR reads a clear screenshot well and a photograph of a crumpled page badly.
A picture that matters is worth opening in the original.

### Scanned pages

On **Auto-detect language**, each scanned page is read in English first, and
the lines English reading could not make out are tried in the other scripts
this copy can read. Text on a pale coloured background, such as the green
bubbles of a WeChat conversation, is read like text on white.

A scan needs enough detail to be read at all:

- Pages saved as pictures at about 150 dots per inch or more read well.
- At screen resolution (about 96), about a quarter of the Chinese characters
  on a made-up test page were lost, and nearly half from a heavily
  compressed copy of it.
- At 72 and below, small Chinese print is not found at all. Export the
  report again at a higher quality, or as a PDF with real text, if you can.

If a scanned page still comes out as nonsense, choose its language under
**From** and extract it again.

### How long it takes

Machine translation is slow on an ordinary computer: a page of dense Chinese
or Arabic can take a minute or more. The status line counts passages and,
after a few seconds, estimates the time left. A passage that repeats (a chat's
"[Picture]", a system message) is translated once. **Cancel** stops at the next
passage.

Once the last passage is translated, the copies are written, and the status
line says which and how far it has got:

1. The text listing (`<name>.en.txt`), if its box is ticked, which takes a
   moment. From then on the translation is on disk whatever happens next.
2. The side-by-side PDF, with its list of conversations and bookmarks if it
   is a chat export.
3. The list of conversations as a workbook and, if asked for, each
   conversation on its own.
4. The Word table, if its box is ticked.

On a report of several thousand pages the PDF and the Word table take a few
minutes each. Writing 2,000 conversations each on their own took a little over
a minute in a test. If the PDF cannot be written, Result says so, and the
text listing holds every passage: it is written then even with its box clear. A Word table of tens of thousands of rows is
slow to open in Word; the text listing holds the same passages.

---

## 12. When something goes wrong

**Start with System status.** It names what this copy can and cannot do, and
rules out half the possibilities in one look.

| What you see | What to do |
| --- | --- |
| Speaker separation fails, mentions the internet | The model cache in this build is not readable. Nothing on this machine will fix it; the build has to be redone. |
| Speech is missing from the transcript | Turn off **Skip silence** and run it again. |
| Two people came out as five | **Redo speaker separation…** with the right count. Next time, set the count before running. |
| A model is not in this build | **System status** lists the ones that are. Pick one of those. |
| It looks like it has frozen | Look for a dialog waiting for an answer — including on your other monitor. |
| Odd failures, files that will not open | Run `LITMUS.exe --verify`. A bundle damaged in transit fails differently every run. |
| Setup says LITMUS is running | Close LITMUS, wait for any job in it to finish first, then continue. Setup does not replace or remove the program while it is open. |
| Setup asks for a disk or a `.bin` file | The `LITMUS-Setup-N.bin` files must be in the same folder as `LITMUS-Setup.exe`. Copy them all across and run Setup again. |
| A scanned page translates as nonsense | Choose its language under **From** on the Translate page and run it again. |
| A chat you know has Spanish (or another Latin-letter language) shows little or none | Choose that language under **From** and run it again. Short messages are only caught once the tool knows to look for the language. |
| The first page says pictures were not read | Under **Advanced options**, tick **Read the text in every picture, small ones too (slower)** and run it again, or open those pages in the original. |
| A chat export was not split into conversations | Its conversations are found by the **Participants:** line of the box each starts with. A report laid out another way is written as one file; say what its box looks like to whoever maintains LITMUS. |
| The PDF has a list of conversations but no bookmarks | **System status** shows whether **PDF bookmarks (pypdf)** is in this copy. If it is, Result says why they could not be added. |
| A PDF report shows chat bubbles with no message in them | Try **Extract from image/PDF…** on it: the text may be in the file all the same. If it is not, save the report from Cellebrite as HTML and add that file instead. See [A report saved as a web page](#a-report-saved-as-a-web-page). |
| The copy of a web page still has the Source Info blocks or the Source file lines, or some of them | The box **Leave the source file lines out of the copy of a web page** (Advanced options) is cleared, or the report sets them out in a way LITMUS does not take for one (it leaves in anything it is not sure of). The top of the copy says how many were left out. |
| The copy of a web page has no pictures or looks unstyled | It was moved out of the export folder. Put the `<name> translation` folder back beside the page it was made from. |
| A picture in a web page was not translated | The grey line under its thumbnail says why: no text was read from it, what was read is not in another language, or it could not be read. A picture with no line under it is one the page only shows small (a thumbnail with no link to the file): tick **Read the text in every picture, small ones too** (Advanced options). OCR misses some print, pale print and print on photographs most of all. |
| A web page asked for as a PDF came out as a copy of the page | **Result** says why: no browser was found (Microsoft Edge or Google Chrome), or the browser did not print it. A machine's policy can stop a browser printing without a window; whoever looks after the machine can say. |
| The side-by-side page is sideways | The page is stored that way in the PDF. The passages are still marked where they are; turn the view in your PDF reader. |
| Every message of a scanned chat starts with the sender's name, oddly translated | On a scanned page the sender's line and the message can be read as one paragraph, and are then translated together. A report exported with its text (not as pictures of pages) keeps them apart. |
| Passages marked "no language pack" | This copy cannot translate that language. The passages are marked for a linguist; a build with that pack can translate them. |
| Translation is taking hours | Expected for dense Chinese or Arabic on an ordinary computer. The status line estimates the time left. English is never sent for translation, so a long English report with a few foreign passages is quick. |

The **Status** tab holds the technical detail for anything that went wrong. It
is the right thing to copy when reporting a problem.

A long recording legitimately takes a long time. A 90-minute call on a bigger
model is an hour or more of work, and speaker separation adds to that. It is
not stuck.

---

## 13. What the results do and do not mean

This section is the most important one in this guide.

> Speaker similarity results produced by LITMUS are investigative indicators
> intended to support lead development and analyst review. They are not
> forensic speaker identification, are not a biometric probability of identity,
> and should not be treated as proof that two recordings contain the same
> person.

In practice:

- **A High similarity band is a lead, not an identification.** It says this
  voice resembles that reference closely enough to be worth someone's
  attention. It does not say they are the same person, and it never will.
- **Never convert the score into a percentage or a probability.** "0.71" is a
  similarity measurement on a scale this tool defines. "71% likely to be him"
  is a different claim, one the tool has not made and cannot support.
- **Do not write "match", "confirmed", or "positive identification".** Write
  what the tool reported — the band — and what you intend to do about it.
- **The thresholds are starting points.** They were set conservatively, not
  calibrated against your recordings. Two results from builds with different
  thresholds are not directly comparable, which is why every report records
  the values it used.
- **A reference profile is only as good as what went into it.** A profile
  built from one short, poor sample will produce confident-looking numbers
  that mean very little. Quality and quantity of reference speech is the main
  thing under your control.
- **A machine translation is for triage, not a translation of record.** Use it
  to find what is in a foreign language and what needs attention. Have
  anything you will quote, rely on or file translated by a qualified,
  court-certified linguist. Every translation LITMUS writes says so.
- **The transcript is a draft until you have checked it.** The tool is good,
  and on bad audio it still guesses. Anything you are going to rely on — a
  quote, a name, a number, a time — should be listened to before it leaves
  your hands.

Used this way the tool is a fast way to find what is worth a human's
attention in far more audio than a human could listen to. Used as an oracle,
it will eventually put a name on the wrong person's words.
