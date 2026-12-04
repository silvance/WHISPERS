# The name: LITMUS

**L**anguage **I**ntelligence **T**riage: **M**ultilingual **U**nderstanding &
**S**creening

A litmus test is a quick indicator. It shows at once which way something
goes, and it is not the full analysis. That is what this tool gives: which
pages of a report need a linguist, which conversation is worth reading, which
voice is worth a review. It narrows material down and proves nothing. The
name is a word first; its letters also say what the tool does.

It was called WHISPERS until another tool turned out to be named WHISPR. It
began as a transcription tool, and most of its use is now the translation of
reports and chats. The line under the name in the window says both: *Offline
translation and audio triage*.

## Language

The tool works on what people say and write, in whatever language they use:

- chat and email exported from phones and accounts;
- forensic extraction reports from Cellebrite and Magnet AXIOM, as PDFs or as
  web pages;
- scanned and printed documents, and photographed pages;
- recorded interviews and calls.

The field that turns human speech and writing into something a computer can
work with is called human language technology: speech recognition, machine
translation and the reading of printed text. LITMUS uses all three.

## Intelligence

The tool exists to support counterintelligence work: to get information of
intelligence value out of material an investigation or operation has already
obtained lawfully. What it produces is for an agent or analyst to assess. It is
never a finding in itself.

## Triage

Triage is the first sorting of what a case has gathered: what needs a person,
and what needs one first. Everything the tool produces is made for that and
says so:

- a translation is an unreviewed machine translation, never a certified one;
- a voice comparison is reported as High, Intermediate or Low similarity: a
  lead to review, never an identification;
- every product names the file it came from by its SHA-256, and the versions
  of the software and models that made it.

## Multilingual

Material rarely comes in one language:

- each passage is translated from its own language, offline, and English is
  left as it was written;
- a page or a chat that mixes languages is handled passage by passage;
- print in other scripts is read from scans and from the pictures a message
  carried, with offline text recognition (OCR);
- recordings are transcribed in the language spoken.

## Understanding

The understanding is the analyst's. The tool's part is to make the material
readable:

- the passages of a report found where they sit on its pages, with the English
  beside or under each;
- the conversations of a chat export told apart, and listed;
- speech in a recording turned into text, with who spoke when;
- transcripts, side-by-side translations and comparison reports that stand on
  their own and can be handed on.

## Screening

Screening, in counterintelligence as elsewhere, is going through a large
amount of material to find what deserves a closer look. Here that means:

- which pages of a long phone report are in a foreign language;
- which conversations of a chat export hold foreign-language text, and how
  much of it;
- which recordings mention a name on the watch list;
- which voices resemble a subject's reference closely enough to review.

The tool narrows the material down. A person makes every decision about what it
means.

## What the name does not say

**It is offline.** LITMUS runs entirely on the analyst's own computer,
including air-gapped machines. Reports, recordings, translations, transcripts
and voice profiles never leave the machine. There is no cloud service, no
account and no telemetry.

**It still does speech.** The name no longer says so, and nothing was taken
out: transcription, speaker separation and voice comparison are all there.

Some words were left out on purpose:

- *Recognition* would suggest the tool identifies people by voice. It does not.
- *Synthesis* would suggest it can generate or alter speech. It cannot, and a
  tool that handles evidence should never be thought to.
- *HUMINT* is a separate discipline from counterintelligence. The name keeps
  to the language and media work the tool does.

## Earlier names

Whispers, Whispr, Sotto, Azhi and WHISPERS, in that order. What each of them
saved is still found and brought across the first time LITMUS starts: see the
README.
