"""The Translate tab: offline foreign->English text translation, with OCR.

Paste text or batch files. A text file is translated to ``<name>.en.txt``
beside it. Images and PDFs are OCR'd first when the OCR engine is bundled, and
what is written for each goes into a folder of its own beside the original,
``<name> translation``: the translation, and whichever of a Word copy, a text
listing and the text as it was read are asked for.

A document is translated paragraph by paragraph (see :mod:`litmus.documents`):
English is left as it was, running page headers and footers are dropped, and
exported emails keep their header fields, with the subject translated. The
source language can be chosen explicitly or detected for each paragraph.
"""

from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from typing import Callable, Dict, List, Optional, Set, Tuple

from .. import bookmarks, combined, conversations, webpage, webreport
from ..documents import parse, parse_pages, remove_page_furniture
from ..export import (
    side_by_side_docx,
    text_to_docx,
    translation_to_docx,
    web_report_docx,
)
from ..ocr import (
    OCR_EXTENSIONS,
    extract_pages,
    is_ocr_file,
    is_pdf,
    tesseract_lang,
)
from ..passages import read_pdf, reading_pages
from ..side_by_side import PrintedFrom, Triage, sha256_of, translate_pages, write_pdf
from ..side_by_side import render_text as render_side_by_side
from ..textfiles import UnreadableText, read_text
from ..transcription import CancelledError
from ..translation import TranslatedDocument, translate_document
from .dialogs import active_window
from .errors import friendly_error
from .theme import SPACE_LG, SPACE_MD, SPACE_SM, SPACE_XS, Style
from .widgets import (
    Card,
    Disclosure,
    PageHeader,
    bind_wheel,
    primary_button,
    register_drop,
    scrollable_body,
    secondary_button,
    style_text_widget,
    subtle_button,
)

# Sentinel shown in the "From" dropdown for automatic language detection.
AUTO_DETECT_LABEL = "Auto-detect language"
AUTO_DETECT_CODE = "__auto__"
# Lets users OCR an English document by picking English explicitly. There is no
# English->English translation, so this is extract-only (the OCR'd text is the
# output). Mapped to the target code "en".
ENGLISH_LABEL = "English (OCR only, no translation)"
# What a PDF in the batch is written as.
SIDE_BY_SIDE = "side_by_side"
READING_COPY = "reading"
# When "From" is Auto-detect, a scanned page's script is detected before it is
# read (see litmus.ocr), so a Chinese or Arabic scan is not read as English.


class TranslateTab:
    """Builds and drives the Translate tab inside ``parent``."""

    def __init__(
        self,
        parent: ttk.Frame,
        root: tk.Misc,
        *,
        ocr_available: bool,
        detect_available: bool,
        dnd_ok: bool,
    ) -> None:
        self.parent = parent
        self.root = root
        # This page's own cancel signal. It was shared with every page, so
        # starting a translation cleared a transcription's pending cancel.
        self._cancel_event = threading.Event()
        # One job at a time, claimed on the UI thread before its worker starts.
        # Nothing stopped a second Translate click starting a second job, which
        # then cleared the first one's cancel.
        self._busy = False
        self._start_buttons: List[ttk.Button] = []
        self._ocr_available = ocr_available
        self._detect_available = detect_available
        self._dnd_ok = dnd_ok
        self._translate_lang_codes: dict[str, str] = {}
        # The last translation shown in Result, for Save as Word: the text it
        # was rendered as, and the document behind it.
        self._last: Optional[Tuple[str, TranslatedDocument]] = None
        # The text last extracted into the paste box, and the running headers
        # and footers left out of it, reported with its translation.
        self._extracted: Tuple[str, List[str]] = ("", [])
        self.keep_original_var = tk.BooleanVar(value=False)
        self.pdf_output_var = tk.StringVar(value=SIDE_BY_SIDE)
        self.read_pictures_var = tk.BooleanVar(value=False)
        # The copies written for a PDF or image besides the translation itself.
        # Only the listing to start with: it is the translation kept as text
        # whatever becomes of the rest. The others are for whoever asks.
        self.word_copy_var = tk.BooleanVar(value=False)
        self.text_listing_var = tk.BooleanVar(value=True)
        self.extracted_text_var = tk.BooleanVar(value=False)
        # What is made of a chat export that holds many conversations.
        self.list_conversations_var = tk.BooleanVar(value=True)
        self.split_conversations_var = tk.BooleanVar(value=False)
        # A web page is copied with its English in it; printed as a PDF on request.
        self.web_as_pdf_var = tk.BooleanVar(value=False)
        # Without the files each message was read from, named under it.
        self.web_without_sources_var = tk.BooleanVar(value=True)
        self._build()

    # -- UI construction ---------------------------------------------------

    def _build(self) -> None:
        translate_canvas, container = scrollable_body(self.parent)

        PageHeader(
            container,
            "Translate",
            "Turn text, images or documents in another language into English.",
        ).pack(fill="x", pady=(0, SPACE_LG))

        languages = Card(container, "Languages")
        languages.pack(fill="x")
        lang_frame = languages.body
        lang_frame.columnconfigure(1, weight=1)
        ttk.Label(lang_frame, text="From", style=Style.FIELD_LABEL).grid(
            row=0, column=0, sticky="w", padx=(0, 8), pady=4
        )
        self.translate_from_var = tk.StringVar()
        self.translate_from_combo = ttk.Combobox(
            lang_frame, textvariable=self.translate_from_var, state="readonly", width=28
        )
        self.translate_from_combo.grid(row=0, column=1, sticky="w", pady=4)
        subtle_button(lang_frame, "Refresh", self._refresh_languages).grid(
            row=0, column=2, padx=(SPACE_SM, 0), pady=SPACE_XS
        )
        ttk.Label(lang_frame, text="To", style=Style.FIELD_LABEL).grid(
            row=1, column=0, sticky="w", padx=(0, SPACE_SM), pady=SPACE_XS
        )
        ttk.Label(lang_frame, text="English", style=Style.BODY).grid(
            row=1, column=1, sticky="w", pady=SPACE_XS
        )
        ttk.Label(
            lang_frame,
            text=(
                "English is left as it is. With a language chosen under From, "
                "other languages are still found and translated."
            ),
            wraplength=620,
            justify="left",
            style=Style.META,
        ).grid(row=2, column=0, columnspan=3, sticky="w", pady=(SPACE_XS, 0))
        self.translate_hint_var = tk.StringVar()
        ttk.Label(
            lang_frame,
            textvariable=self.translate_hint_var,
            wraplength=620,
            justify="left",
            style=Style.MUTED,
        ).grid(row=3, column=0, columnspan=3, sticky="w", pady=(SPACE_SM, 0))

        # --- Paste box -----------------------------------------------------
        paste_card = Card(container, "Text")
        paste_card.pack(fill="both", expand=True, pady=(SPACE_MD, 0))
        paste_frame = paste_card.body
        ttk.Label(
            paste_frame, text="Paste the text to translate", style=Style.FIELD_LABEL
        ).pack(anchor="w")
        self.translate_input = ScrolledText(paste_frame, wrap="word", height=6)
        style_text_widget(self.translate_input)
        self.translate_input.pack(fill="both", expand=True, pady=(SPACE_XS, SPACE_SM))
        paste_buttons = ttk.Frame(paste_frame, style=Style.CARD_INNER)
        paste_buttons.pack(fill="x")
        translate_button = primary_button(
            paste_buttons, "Translate", self._translate_paste_in_thread
        )
        translate_button.pack(side="left")
        self._start_buttons.append(translate_button)
        if self._ocr_available:
            # OCR a single image/PDF into the box so its text can be reviewed and
            # corrected before translating (OCR is rarely perfect).
            extract_button = secondary_button(
                paste_buttons, "Extract from image/PDF…", self._extract_to_paste
            )
            extract_button.pack(side="left", padx=(SPACE_SM, 0))
            self._start_buttons.append(extract_button)
        result_header = ttk.Frame(paste_frame, style=Style.CARD_INNER)
        result_header.pack(fill="x", pady=(SPACE_MD, 0))
        ttk.Label(result_header, text="Result", style=Style.FIELD_LABEL).pack(
            side="left"
        )
        secondary_button(result_header, "Copy", self._copy_translation).pack(
            side="right"
        )
        secondary_button(
            result_header, "Save as Word…", self._save_translation_docx
        ).pack(side="right", padx=(0, SPACE_SM))
        self.translate_output = ScrolledText(
            paste_frame, wrap="word", height=6, state="disabled"
        )
        style_text_widget(self.translate_output)
        self.translate_output.pack(fill="both", expand=True, pady=(SPACE_XS, 0))
        # Drop an image/PDF (or text file) onto the paste box to extract its text.
        register_drop(
            self.root, self._dnd_ok, self.translate_input, self._on_drop_source
        )

        # --- Batch files ---------------------------------------------------
        batch_card = Card(container, "Files")
        batch_card.pack(fill="x", pady=(SPACE_MD, 0))
        batch_frame = batch_card.body
        self._translate_files: List[Path] = []
        self.translate_files_var = tk.StringVar(value="No files selected.")
        row = ttk.Frame(batch_frame, style=Style.CARD_INNER)
        row.pack(fill="x")
        files_button = primary_button(
            row, "Translate files", self._translate_files_in_thread
        )
        files_button.pack(side="left")
        self._start_buttons.append(files_button)
        secondary_button(row, "Add files…", self._add_translate_files).pack(
            side="left", padx=(SPACE_SM, 0)
        )
        secondary_button(row, "Add folder…", self._add_translate_folder).pack(
            side="left", padx=(SPACE_SM, 0)
        )
        subtle_button(row, "Clear", self._clear_translate_files).pack(side="left")
        ttk.Label(
            batch_frame,
            textvariable=self.translate_files_var,
            wraplength=620,
            justify="left",
            style=Style.MUTED,
        ).pack(anchor="w", pady=(SPACE_SM, 0))
        batch_help = (
            'Each file gets a folder beside it, named "<name> translation", '
            "with its translation in it. A report saved as a web page (.html) "
            "stays in its folder: add the page itself. Conversations exported "
            "one at a time, each to a folder of its own: use Add folder… on "
            "the folder that holds those folders, and they are put together "
            "and translated as one report (so are an extraction's chat-1.txt, "
            "chat-2.txt). A single text file is translated to <name>.en.txt "
            "next to it."
        )
        ttk.Label(
            batch_frame,
            text=batch_help,
            wraplength=620,
            justify="left",
            style=Style.META,
        ).pack(anchor="w")
        if self._ocr_available:
            ttk.Label(
                batch_frame,
                text="Write each PDF or web page as",
                style=Style.FIELD_LABEL,
            ).pack(anchor="w", pady=(SPACE_SM, 0))
            ttk.Radiobutton(
                batch_frame,
                text=(
                    "Side by side, for reports and chats: the English beside "
                    "each page, or under each passage of a web page"
                ),
                variable=self.pdf_output_var,
                value=SIDE_BY_SIDE,
                style=Style.RADIO,
            ).pack(anchor="w")
            ttk.Radiobutton(
                batch_frame,
                text=(
                    "Reading copy, for emails and letters: the translation as "
                    "continuous text"
                ),
                variable=self.pdf_output_var,
                value=READING_COPY,
                style=Style.RADIO,
            ).pack(anchor="w")
        # Drop files onto the batch box to add them to the queue.
        register_drop(self.root, self._dnd_ok, batch_frame, self._on_drop_files)
        self._build_advanced(container)

        # --- Run controls + progress --------------------------------------
        run_frame = ttk.Frame(container, style=Style.PAGE)
        run_frame.pack(fill="x", pady=(SPACE_LG, 0))
        run_frame.columnconfigure(1, weight=1)
        self.translate_cancel_button = secondary_button(
            run_frame, "Cancel", self._cancel
        )
        self.translate_cancel_button.configure(state="disabled")
        self.translate_cancel_button.grid(row=0, column=0, sticky="w")
        self.translate_progress = ttk.Progressbar(run_frame, mode="determinate")
        self.translate_progress.grid(row=0, column=1, sticky="ew", padx=(SPACE_MD, 0))
        self.translate_status_var = tk.StringVar(value="Ready")
        ttk.Label(
            run_frame,
            textvariable=self.translate_status_var,
            style=Style.PAGE_SUBTITLE,
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(SPACE_XS, 0))

        self._refresh_languages()
        bind_wheel(translate_canvas, container)

    def _build_advanced(self, parent: tk.Misc) -> None:
        """Everything a translation can be asked for beyond the usual.

        Shut to start with. What is set as a copy of LITMUS arrives is what
        suits a report or a chat export in the field: the translation, a
        list of the conversations, and nothing an analyst has to clear away.
        The rest is here for whoever needs it, and is remembered once set.
        """
        self._advanced = Disclosure(parent, "Advanced options")
        self._advanced.pack(fill="x", pady=(SPACE_MD, 0))
        body = self._advanced.body

        def tick(card: Card, text: str, variable: tk.BooleanVar) -> None:
            ttk.Checkbutton(
                card.body, text=text, variable=variable, style=Style.CHECK
            ).pack(anchor="w")

        def note(card: Card, text: str) -> None:
            ttk.Label(
                card.body, text=text, wraplength=620, justify="left", style=Style.META
            ).pack(anchor="w", pady=(SPACE_XS, 0))

        copies = Card(body, "What is written")
        copies.pack(fill="x")
        tick(
            copies,
            "Keep the original under each translated paragraph",
            self.keep_original_var,
        )
        tick(copies, "A Word copy (<name>.en.docx)", self.word_copy_var)
        tick(
            copies,
            "A text listing of the passages (<name>.en.txt)",
            self.text_listing_var,
        )
        tick(
            copies,
            "The text as it was read, before translation (<name>.ocr.txt)",
            self.extracted_text_var,
        )
        note(
            copies,
            "The original is kept under pasted text, text files and reading "
            "copies. The three copies are extras for a PDF, an image or a web "
            "page: the translation needs none of them. A reading copy is "
            "always written as text.",
        )

        reports = Card(body, "Reports and chats")
        reports.pack(fill="x", pady=(SPACE_MD, 0))
        tick(
            reports,
            "List the conversations of a chat export at the front, and as a "
            "spreadsheet",
            self.list_conversations_var,
        )
        if self._ocr_available:
            tick(
                reports,
                "Write each conversation of a PDF on its own as well, in a "
                "folder beside it",
                self.split_conversations_var,
            )
        tick(
            reports,
            "Leave the source file lines out of the copy of a web page (Source "
            "Info, Source file)",
            self.web_without_sources_var,
        )
        if self._ocr_available:
            tick(
                reports,
                "Write a web page as a side-by-side PDF instead (printed by the "
                "browser on this machine, with no network)",
                self.web_as_pdf_var,
            )
            pictures = Card(body, "Pictures")
            pictures.pack(fill="x", pady=(SPACE_MD, 0))
            tick(
                pictures,
                "Read the text in every picture, small ones too (slower)",
                self.read_pictures_var,
            )
            note(
                pictures,
                "Large pictures, and the pictures a message carried, are "
                "always read. Thumbnails and icons are read only when this is "
                "ticked, which adds a few seconds for each.",
            )

    # -- Cancellation ------------------------------------------------------

    def is_busy(self) -> bool:
        return self._busy

    def _cancel(self) -> None:
        """Ask this page's job to stop at its next checkpoint."""
        if not self._busy:
            return
        self._cancel_event.set()
        self.translate_cancel_button.configure(state="disabled")
        self.translate_status_var.set("Cancelling…")

    def _start(self, target: Callable[..., None], *args: object) -> None:
        """Run ``target`` on a worker, unless a job is already running."""
        if self._busy:
            self.translate_status_var.set(
                "Wait for the current job to finish, or cancel it."
            )
            return
        self._busy = True
        for button in self._start_buttons:
            button.configure(state="disabled")
        self._cancel_event.clear()

        def run() -> None:
            try:
                target(*args)
            except Exception as exc:  # noqa: BLE001 - e.g. a failed import
                # Each worker frees the page in its own finally; this covers
                # one that fails before reaching it, which would otherwise
                # leave every start button off for good.
                self._set_translate_busy(False, friendly_error(exc))

        threading.Thread(target=run, daemon=True).start()

    # -- Languages ---------------------------------------------------------

    def _refresh_languages(self) -> None:
        self.translate_hint_var.set("Loading languages…")
        threading.Thread(target=self._load_languages, daemon=True).start()

    def _load_languages(self) -> None:
        try:
            from ..translation import available_source_languages

            langs = available_source_languages()
            err: Optional[Exception] = None
        except Exception as exc:  # noqa: BLE001 - surfaced to the user as a hint
            langs, err = [], exc

        def _apply() -> None:
            self._translate_lang_codes = {name: code for code, name in langs}
            names = list(self._translate_lang_codes)
            # Offer automatic detection (langdetect) as the first choice.
            if names and self._detect_available:
                self._translate_lang_codes[AUTO_DETECT_LABEL] = AUTO_DETECT_CODE
                names = [AUTO_DETECT_LABEL] + names
            # Offer English explicitly so English images/PDFs can be OCR'd
            # (extract-only; there's no English->English translation).
            if names and self._ocr_available:
                self._translate_lang_codes[ENGLISH_LABEL] = "en"
                names = names + [ENGLISH_LABEL]
            self.translate_from_combo.configure(values=names)
            if names:
                if self.translate_from_var.get() not in names:
                    self.translate_from_var.set(names[0])
                self.translate_hint_var.set("")
            elif err is not None:
                self.translate_hint_var.set(friendly_error(err))
            else:
                self.translate_hint_var.set(
                    "No language packs found. Use a build with bundled packs, or "
                    "install Argos packs."
                )

        self.root.after(0, _apply)

    def _selected_from_code(self) -> Optional[str]:
        return self._translate_lang_codes.get(self.translate_from_var.get())

    def _installed_from_codes(self) -> set[str]:
        """Set of source language codes that have an installed pack to English."""
        # Exclude the auto sentinel and the target ("en"): there's no en->en pack.
        return {
            code
            for code in self._translate_lang_codes.values()
            if code not in (AUTO_DETECT_CODE, "en")
        }

    def _forced_code(self) -> Optional[str]:
        """The language chosen under From, or None for automatic detection."""
        selected = self._selected_from_code()
        if not selected or selected in (AUTO_DETECT_CODE, "en"):
            return None
        return selected

    def _language_names(self) -> Dict[str, str]:
        return {
            code: name
            for name, code in self._translate_lang_codes.items()
            if code not in (AUTO_DETECT_CODE, "en")
        }

    def _ocr_lang_code(self) -> Optional[str]:
        """Tesseract language for scanned pages, from the 'From' language.

        None (Auto-detect) has OCR detect each page's script; a chosen
        language is read alongside English.
        """
        selected = self._selected_from_code()
        if not selected or selected == AUTO_DETECT_CODE:
            return None
        return tesseract_lang(selected)

    def _progress(self, done: int, total: int, left: Optional[float]) -> None:
        self._set_translate_progress(done / max(1, total))
        when = f", {_duration(left)} left" if left is not None else ""
        self._set_translate_status(f"Translating passage {done} of {total}{when}…")

    def _translate(
        self, text: str, removed: List[str], pages: Optional[List[str]] = None
    ) -> TranslatedDocument:
        """Translate the foreign paragraphs of ``text``, reporting progress.

        With the ``pages`` the text was joined from, each email is given the
        page it starts on.
        """
        return translate_document(
            parse_pages(pages) if pages is not None else parse(text),
            forced=self._forced_code(),
            installed=self._installed_from_codes(),
            names=self._language_names(),
            on_progress=self._progress,
            cancelled=self._cancel_event.is_set,
            removed=removed,
        )

    def _side_by_side(
        self,
        src: Path,
        named: Optional[Path] = None,
        printed: Optional[webpage.Printed] = None,
    ) -> Tuple[bool, str]:
        """Write the side-by-side translation of the PDF ``src``.

        Where the PDF is a print of another file (``printed``, of the web
        page ``named``), what is written is named after that file and
        records it: the print is a means, not what was handed over.

        Returns whether anything was translated, and what was found.
        """
        named = src if named is None else named
        self._set_translate_status(f"Reading {named.name}…")
        pages = read_pdf(
            src,
            lang=self._ocr_lang_code(),
            pictures=bool(self.read_pictures_var.get()),
            progress=self._set_translate_status,
            cancelled=self._cancel_event.is_set,
        )
        if self._writes_extracted():
            # The text as it was read, even if none of it can be translated.
            _write(_extracted_copy(named), "\n\n".join(reading_pages(pages)))
        self._set_translate_status(f"Translating {named.name}…")
        triage = translate_pages(
            src,
            pages,
            forced=self._forced_code(),
            installed=self._installed_from_codes(),
            names=self._language_names(),
            on_progress=self._progress,
            cancelled=self._cancel_event.is_set,
        )
        if printed is not None:
            triage.printed_from = PrintedFrom(named.name, sha256_of(named), printed.by)
        emails = sum(section.is_email for section in parse_pages(reading_pages(pages)))
        hint = (
            f" This looks like an export of {emails} emails: written as a "
            "reading copy, each is shown with only its date, sender, "
            "recipients, subject and what it says."
            if emails >= 3
            else ""
        )
        if not triage.marked:
            return False, triage.summary() + hint
        listing = bool(self.list_conversations_var.get())
        splitting = bool(self.split_conversations_var.get())
        found = conversations.find(pages, src) if listing or splitting else []
        if found:
            conversations.assign(triage, found)
        folder = _folder_of(named)
        folder.mkdir(parents=True, exist_ok=True)
        with_word = bool(self.word_copy_var.get())
        with_text = bool(self.text_listing_var.get())
        if with_text:
            # The text listing first: it takes a moment, and with it on disk the
            # translation is kept whatever happens to the copies that take longer.
            _write(_text_copy(named), render_side_by_side(triage))
        copy = _side_by_side_copy(named)
        self._set_translate_status(f"Writing {copy.name}…")
        written = f' Written to {copy.name}, in the folder "{folder.name}".'
        if printed is not None:
            written = (
                f" Printed as pages by {printed.by} ({printed.pdf.name})." + written
            )
        # Bookmarks, and rows of the list that lead to their conversations.
        marking = bool(found) and listing and bookmarks.available()
        try:
            write_pdf(
                triage,
                copy,
                progress=self._set_translate_status,
                cancelled=self._cancel_event.is_set,
                contents=listing,
                links=marking,
            )
            if marking:
                self._set_translate_status(f"Adding bookmarks to {copy.name}…")
                try:
                    bookmarks.add(copy, triage)
                except Exception as exc:  # noqa: BLE001 - the PDF is whole without
                    marking = False
                    written += (
                        f" Its bookmarks could not be added ({friendly_error(exc)})."
                    )
        except CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - the other copies still get written
            # An earlier run's copy would pass for this one's.
            copy.unlink(missing_ok=True)
            triage.placed = {}
            marking = False
            if not with_text:
                # Asked for or not: the translation is not lost with the PDF.
                _write(_text_copy(named), render_side_by_side(triage))
            kept = _text_copy(named).name
            if with_word:
                kept += f" and {_word_copy(named).name}"
            written = (
                f" {copy.name} could not be written ({friendly_error(exc)}). "
                f'Every passage is in {kept}, in the folder "{folder.name}".'
            )
        if found:
            written += self._write_conversations(
                named, triage, listing and copy.exists(), marking, splitting
            )
        elif splitting:
            written += (
                " No conversations were found in it to write on their own: "
                "nothing in it starts with a line naming the participants."
            )
        if with_word:
            self._set_translate_status(f"Writing {_word_copy(named).name}…")
            side_by_side_docx(
                triage,
                _word_copy(named),
                progress=self._set_translate_status,
                cancelled=self._cancel_event.is_set,
            )
        return True, triage.summary() + hint + written

    def _write_conversations(
        self, src: Path, triage: Triage, in_pdf: bool, marked: bool, splitting: bool
    ) -> str:
        """Write the list of conversations and, if asked, each on its own.

        Returns what to say about it. ``in_pdf`` is whether the list is also
        at the front of the side-by-side PDF, and ``marked`` whether that
        PDF has a bookmark for each.
        """
        count = sum(1 for c in triage.conversations if c.number)
        listing = bool(self.list_conversations_var.get())
        said: List[str] = []
        files: Optional[Dict[int, Path]] = None
        try:
            if splitting:
                folder = _conversations_folder(src)
                files = conversations.write_folder(
                    triage,
                    folder,
                    progress=self._set_translate_status,
                    cancelled=self._cancel_event.is_set,
                )
                conversations.write_list(triage, folder / "conversations.xlsx", files)
                size = sum(f.stat().st_size for f in folder.iterdir() if f.is_file())
                said.append(
                    f"the {len(files)} with foreign-language text are each "
                    f"written on their own in the folder {folder.name} "
                    f"({_size(size)})"
                )
            if listing:
                sheet = conversations.write_list(
                    triage, _conversations_list(src), files
                )
                where = "in "
                if in_pdf:
                    marks = " (with bookmarks)" if marked else ""
                    where = (
                        f"at the front of {_side_by_side_copy(src).name}{marks} and in "
                    )
                said.insert(0, f"listed {where}{sheet.name}")
        except CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - the translation itself is written
            return (
                f" {count} conversations were found, but they could not all be "
                f"written out ({friendly_error(exc)})."
            )
        return f" {count} conversations found: {'; '.join(said)}."

    def _removed_from(self, text: str) -> List[str]:
        """The page headers and footers left out of ``text`` when it was extracted.

        None once the paste box holds something else: corrections to the
        extracted text keep most of its lines, a different document does not.
        """
        extracted, removed = self._extracted
        lines = {line.strip() for line in extracted.split("\n") if line.strip()}
        if not removed or not lines:
            return []
        kept = lines & {line.strip() for line in text.split("\n")}
        return removed if len(kept) >= len(lines) / 2 else []

    # -- Batch file list ---------------------------------------------------

    def _add_translate_files(self) -> None:
        pages = " ".join(f"*{ext}" for ext in webpage.EXTENSIONS)
        if self._ocr_available:
            ocr_patterns = " ".join(f"*{ext}" for ext in OCR_EXTENSIONS)
            filetypes = [
                ("Text, web pages, images & PDFs", f"*.txt {pages} {ocr_patterns}"),
                ("All files", "*.*"),
            ]
        else:
            filetypes = [
                ("Text files & web pages", f"*.txt {pages}"),
                ("All files", "*.*"),
            ]
        paths = filedialog.askopenfilenames(
            filetypes=filetypes, parent=active_window(self.root)
        )
        self._add_translate_paths([Path(raw) for raw in paths if raw])

    def _add_translate_folder(self) -> None:
        """Add a folder of exports or text files, to be translated as one."""
        chosen = filedialog.askdirectory(parent=active_window(self.root))
        if chosen:
            self._add_translate_paths([Path(chosen)])

    def _add_translate_paths(self, paths: List[Path]) -> None:
        for path in paths:
            if path not in self._translate_files:
                self._translate_files.append(path)
        self._update_translate_files_label()

    def _clear_translate_files(self) -> None:
        self._translate_files = []
        self._update_translate_files_label()

    def _update_translate_files_label(self) -> None:
        count = len(self._translate_files)
        if not count:
            self.translate_files_var.set("No files selected.")
            return
        names = ", ".join(
            f"{p.name} (folder)" if p.is_dir() else p.name
            for p in self._translate_files[:5]
        )
        more = "" if count <= 5 else f" (+{count - 5} more)"
        self.translate_files_var.set(f"{count} file(s): {names}{more}")

    # -- Thread-safe widget updates ---------------------------------------

    def _set_translate_busy(self, busy: bool, message: Optional[str] = None) -> None:
        def _do() -> None:
            self.translate_cancel_button.configure(
                state="normal" if busy else "disabled"
            )
            if not busy:
                self.translate_progress["value"] = 0
                self._busy = False
                for button in self._start_buttons:
                    button.configure(state="normal")
            self.translate_status_var.set(message or ("Working…" if busy else "Ready"))

        self.root.after(0, _do)

    def _set_translate_progress(self, fraction: float) -> None:
        pct = max(0.0, min(1.0, fraction)) * 100.0
        self.root.after(0, lambda: self.translate_progress.configure(value=pct))

    def _set_translate_status(self, message: str) -> None:
        self.root.after(0, lambda: self.translate_status_var.set(message))

    def _set_translate_output(self, text: str) -> None:
        def _do() -> None:
            self.translate_output.configure(state="normal")
            self.translate_output.delete("1.0", "end")
            self.translate_output.insert("end", text)
            self.translate_output.configure(state="disabled")

        self.root.after(0, _do)

    def _set_translate_input(self, text: str) -> None:
        def _do() -> None:
            self.translate_input.delete("1.0", "end")
            self.translate_input.insert("end", text)

        self.root.after(0, _do)

    # -- Translate (paste) -------------------------------------------------

    def get_settings(self) -> Dict[str, object]:
        return {
            "keep_original": bool(self.keep_original_var.get()),
            "pdf_output": self.pdf_output_var.get(),
            "read_pictures": bool(self.read_pictures_var.get()),
            "word_copy": bool(self.word_copy_var.get()),
            "text_listing": bool(self.text_listing_var.get()),
            "extracted_text": bool(self.extracted_text_var.get()),
            "list_conversations": bool(self.list_conversations_var.get()),
            "split_conversations": bool(self.split_conversations_var.get()),
            "web_as_pdf": bool(self.web_as_pdf_var.get()),
            "web_without_sources": bool(self.web_without_sources_var.get()),
        }

    def apply_settings(self, data: Dict[str, object]) -> None:
        self.keep_original_var.set(bool(data.get("keep_original", False)))
        output = data.get("pdf_output")
        if output in (SIDE_BY_SIDE, READING_COPY):
            self.pdf_output_var.set(str(output))
        self.read_pictures_var.set(bool(data.get("read_pictures", False)))
        self.word_copy_var.set(bool(data.get("word_copy", False)))
        self.text_listing_var.set(bool(data.get("text_listing", True)))
        self.extracted_text_var.set(bool(data.get("extracted_text", False)))
        self.list_conversations_var.set(bool(data.get("list_conversations", True)))
        self.split_conversations_var.set(bool(data.get("split_conversations", False)))
        self.web_as_pdf_var.set(bool(data.get("web_as_pdf", False)))
        self.web_without_sources_var.set(bool(data.get("web_without_sources", True)))

    def _wants_side_by_side(self) -> bool:
        return self._ocr_available and self.pdf_output_var.get() == SIDE_BY_SIDE

    def _writes_side_by_side(self, src: Path) -> bool:
        """Whether ``src`` is written side by side: a PDF with its English
        beside each page, or a web page with its English in a copy of it."""
        if webpage.is_webpage(src):
            # A copy of the page needs nothing but the page.
            return self.pdf_output_var.get() == SIDE_BY_SIDE
        return self._wants_side_by_side() and is_pdf(src)

    def _prints_web_pages(self) -> bool:
        """Whether a web page is printed as a PDF: asked for, and possible."""
        return (
            self._wants_side_by_side()
            and bool(self.web_as_pdf_var.get())
            and webpage.find_browser() is not None
        )

    def _print_page(self, src: Path) -> webpage.Printed:
        """Have the browser on this machine print the web page ``src`` as pages."""
        self._set_translate_status(f"Printing {src.name} as pages…")
        return webpage.print_to_pdf(
            src, _printed_copy(src), cancelled=self._cancel_event.is_set
        )

    def _writes_extracted(self) -> bool:
        """Whether the text read from a PDF or image is saved as it came.

        Always with From on English: there is nothing to translate then, and
        the text itself is what was asked for.
        """
        return bool(self.extracted_text_var.get()) or self._selected_from_code() == "en"

    def _outputs_of(self, src: Path) -> List[Path]:
        """What translating ``src`` would write, as this page is set."""
        if src.is_dir():
            # What is in it is put together as one file, and that file then
            # gets what any report of its kind does.
            together = _together(src)
            if together is None:
                return []
            listed = [combined.sources_list(together)] if is_pdf(together) else []
            return [together] + listed + self._outputs_of(together)
        return _outputs(
            src,
            self._writes_side_by_side(src),
            word=bool(self.word_copy_var.get()),
            text=bool(self.text_listing_var.get()),
            extracted=self._writes_extracted(),
            listing=bool(self.list_conversations_var.get()),
            splitting=bool(self.split_conversations_var.get()),
            printing=self._prints_web_pages(),
        )

    def _web_page(self, src: Path, exports: Optional[Path] = None) -> Tuple[bool, str]:
        """Write the web page ``src`` side by side: as a copy with its English
        in it, or, where that was asked for, as a PDF the browser prints.

        ``exports`` is the folder of exports the page was put together from,
        for a page that was: its pictures are in there, not beside it.

        Returns whether anything was translated, and what was found.
        """
        if not (self._wants_side_by_side() and self.web_as_pdf_var.get()):
            return self._web_report(src, exports)
        if webpage.find_browser() is None:
            why = (
                "no browser was found to print it as pages (Microsoft Edge or "
                "Google Chrome)"
            )
        else:
            try:
                printed = self._print_page(src)
            except CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - the page is still translated
                why = f"it could not be printed as pages ({friendly_error(exc)})"
            else:
                return self._side_by_side(printed.pdf, named=src, printed=printed)
        wrote, summary = self._web_report(src, exports)
        return wrote, f"{summary} It is a copy of the page and not a PDF: {why}."

    def _web_report(
        self, src: Path, exports: Optional[Path] = None
    ) -> Tuple[bool, str]:
        """Write a copy of the web page ``src`` with its English in it.

        Returns whether anything was translated, and what was found.
        """
        self._set_translate_status(f"Reading {src.name}…")
        page = webreport.read(
            src,
            without_sources=bool(self.web_without_sources_var.get()),
            pictures_in=exports,
        )
        note = ""
        if page.pictures and self._ocr_available:
            webreport.read_pictures(
                page,
                lang=self._ocr_lang_code(),
                small=bool(self.read_pictures_var.get()),
                progress=self._set_translate_status,
                cancelled=self._cancel_event.is_set,
            )
        elif page.pictures:
            note = " Its pictures were not read: this copy has no OCR."
        if len(page.lines) < 10 and "<script" in page.text.lower():
            note += (
                " The page has little text of its own. If it builds what it "
                "shows with a script, have it printed as a PDF instead (the "
                "box under Advanced options)."
            )
        if self._writes_extracted():
            # The text as it was read, even if none of it can be translated.
            _write(_extracted_copy(src), page.text_read())
        self._set_translate_status(f"Translating {src.name}…")
        translated = webreport.translate(
            page,
            forced=self._forced_code(),
            installed=self._installed_from_codes(),
            names=self._language_names(),
            on_progress=self._progress,
            cancelled=self._cancel_event.is_set,
        )
        folder = _folder_of(src)
        if self.text_listing_var.get():
            # First: with it on disk the translation is kept whatever happens
            # to the copies that take longer.
            _write(_text_copy(src), webreport.render_text(translated))
        copy = _web_copy(src)
        written = webreport.write(
            translated,
            copy,
            progress=self._set_translate_status,
            cancelled=self._cancel_event.is_set,
        )
        said = f' Written to {copy.name}, in the folder "{folder.name}".'
        if page.left_out_note():
            said += f" Left out of it: {page.left_out_note()}."
        if len(written) > 1:
            said += (
                f" {len(written) - 1} picture(s) that text was read from each "
                f"have a page in the folder {webreport.PICTURES_FOLDER}."
            )
        if page.conversations and self.list_conversations_var.get():
            sheet = webreport.write_list(
                translated, _conversations_list(src), copy.name
            )
            said += (
                f" It starts with a list of its {len(page.conversations)} "
                f"conversations, which is also in {sheet.name}."
            )
        if self.word_copy_var.get():
            self._set_translate_status(f"Writing {_word_copy(src).name}…")
            try:
                web_report_docx(
                    translated,
                    _word_copy(src),
                    progress=self._set_translate_status,
                    cancelled=self._cancel_event.is_set,
                )
            except RuntimeError as exc:  # python-docx missing
                said += f" No Word copy ({exc})."
        return bool(translated.marked), translated.summary() + note + said

    def _translate_paste_in_thread(self) -> None:
        if not self._selected_from_code():
            self.translate_status_var.set("Pick a 'From' language first.")
            return
        text = self.translate_input.get("1.0", "end-1c")
        if not text.strip():
            self.translate_status_var.set("Nothing to translate.")
            return
        self._start(self._translate_paste, text)

    def _translate_paste(self, text: str) -> None:
        self._set_translate_busy(True, "Translating…")
        final = "Done"
        try:
            if self._selected_from_code() == "en":
                self._set_translate_output(
                    "That's English already, so there's nothing to translate. To "
                    "pull text out of an image or PDF, use 'Extract from "
                    "image/PDF…'."
                )
                return
            document = self._translate(text, self._removed_from(text))
            shown = document.render_text(originals=self.keep_original_var.get())
            self._last = (shown, document)
            self._set_translate_output(shown)
            final = document.summary()
        except CancelledError:
            final = "Cancelled"
        except Exception as exc:  # noqa: BLE001
            self._set_translate_output(friendly_error(exc))
            final = "Error"
        finally:
            self._set_translate_busy(False, final)

    # -- Translate (batch files) ------------------------------------------

    def _translate_files_in_thread(self) -> None:
        if not self._selected_from_code():
            self.translate_status_var.set("Pick a 'From' language first.")
            return
        if not self._translate_files:
            self.translate_status_var.set("Add files first.")
            return
        files = list(self._translate_files)
        # Existing translations were overwritten without a word.
        existing = [
            out for src in files for out in self._outputs_of(src) if out.exists()
        ]
        keep: Set[Path] = set()
        if existing:
            replace = messagebox.askyesnocancel(
                "Replace existing translations?",
                f"{len(existing)} file(s) this would write already exist, for "
                f"example {existing[0].name}.\n\nYes replaces them. No leaves "
                "them and skips those files. Cancel stops here.",
                icon="warning",
                default="no",
                parent=active_window(self.root),
            )
            if replace is None:
                return
            if not replace:
                keep = {
                    src
                    for src in files
                    if any(o.exists() for o in self._outputs_of(src))
                }
        self._start(self._translate_files_worker, files, keep)

    def _translate_files_worker(self, files: List[Path], keep: Set[Path]) -> None:
        self._set_translate_busy(True, "Translating files…")
        final = "Done"
        translated_count = 0
        extracted_count = 0
        skipped = 0
        reasons: List[str] = []
        found: List[str] = []
        try:
            total = max(1, len(files))
            for index, src in enumerate(files):
                if self._cancel_event.is_set():
                    raise CancelledError("Translation cancelled.")
                if src in keep:
                    skipped += 1
                    reasons.append(f"{src.name}: already translated; left as it was.")
                    self._set_translate_progress((index + 1) / total)
                    continue
                lead = f"{src.name}: "
                exports: Optional[Path] = None
                if src.is_dir():
                    # What a folder holds becomes one file, and the file goes
                    # the way any report of its kind goes.
                    self._set_translate_status(f"Putting {src.name} together…")
                    try:
                        kind, together = combined.combine(src, _together_in(src))
                    except (ValueError, RuntimeError) as exc:
                        skipped += 1
                        reasons.append(str(exc))
                        self._set_translate_progress((index + 1) / total)
                        continue
                    reasons += [
                        f"{name}, in the folder {src.name}: {why}"
                        for name, why in together.unread
                    ]
                    lead += (
                        f"{len(together.files)} {combined.NAMES[kind]} put "
                        f"together as {together.page.name}"
                    )
                    if kind == combined.PDFS:
                        listed = combined.sources_list(together.page).name
                        lead += f" (which pages are whose is in {listed})"
                    elif kind == combined.PAGES:
                        exports = src
                    lead += ". "
                    src = together.page
                is_page = webpage.is_webpage(src)
                if self._writes_side_by_side(src):
                    wrote, summary = (
                        self._web_page(src, exports)
                        if is_page
                        else self._side_by_side(src)
                    )
                    if self._writes_extracted():
                        extracted_count += 1
                    if wrote:
                        translated_count += 1
                    found.append(f"{lead}{summary}")
                    self._set_translate_progress((index + 1) / total)
                    continue
                # Get the foreign text: read text files and web pages directly,
                # OCR images/PDFs.
                is_ocr = is_ocr_file(src)
                foldered = is_ocr or is_page
                extracting = foldered and self._writes_extracted()
                removed: List[str] = []
                if is_page:
                    self._set_translate_status(f"Reading {src.name}…")
                    text = webpage.page_text(src)
                    if extracting:
                        _write(_extracted_copy(src), text)
                        extracted_count += 1
                    dest = _text_copy(src)
                elif is_ocr:
                    self._set_translate_status(f"Reading {src.name} (OCR)…")
                    pages = _pages_to_read(
                        src,
                        lang=self._ocr_lang_code(),
                        pictures=bool(self.read_pictures_var.get()),
                        progress=self._set_translate_status,
                        cancelled=self._cancel_event.is_set,
                    )
                    if extracting:
                        # The text as it came, page headers and all, even if
                        # none of it can be translated.
                        _write(_extracted_copy(src), "\n\n".join(pages))
                        extracted_count += 1
                    pages, removed = remove_page_furniture(pages)
                    text = "\n\n".join(pages)
                    dest = _text_copy(src)
                else:
                    try:
                        text = read_text(src)
                    except UnreadableText as exc:
                        skipped += 1
                        reasons.append(str(exc))
                        self._set_translate_progress((index + 1) / total)
                        continue
                    dest = src.with_name(f"{src.stem}.en{src.suffix}")

                self._set_translate_status(f"Translating {src.name}…")
                document = self._translate(text, removed, pages if is_ocr else None)
                if not any(piece.translated for piece in document.pieces()):
                    # With the text as it was read saved, that is what there
                    # is; otherwise nothing was written for this file.
                    if extracting:
                        self._set_translate_status(
                            f"{src.name}: extracted text only (no foreign language "
                            "to translate)."
                        )
                    else:
                        skipped += 1
                        reasons.append(f"{src.name}: {document.summary()}")
                    self._set_translate_progress((index + 1) / total)
                    continue
                originals = self.keep_original_var.get()
                _write(dest, document.render_text(originals=originals))
                if foldered and self.word_copy_var.get():
                    try:
                        translation_to_docx(
                            document,
                            _word_copy(src),
                            title=f"Translation of {src.name}",
                            originals=originals,
                        )
                    except RuntimeError as exc:  # python-docx missing
                        reasons.append(f"{src.name}: no Word copy ({exc})")
                translated_count += 1
                self._set_translate_status(f"Wrote {dest.name}")
                self._set_translate_progress((index + 1) / total)
            parts = []
            if translated_count:
                parts.append(f"translated {translated_count}")
            if extracted_count:
                parts.append(f"extracted {extracted_count}")
            if skipped:
                parts.append(f"skipped {skipped}")
            final = "Done: " + (", ".join(parts) if parts else "nothing to do")
            # The status line holds one sentence; what each PDF held, and
            # why any file was skipped, go where they can be read.
            report = []
            if found:
                report.append("Found:\n\n" + "\n\n".join(found))
            if reasons:
                report.append("Skipped:\n\n" + "\n\n".join(reasons))
            if report:
                self._set_translate_output("\n\n".join(report))
                final += " (see Result)"
        except CancelledError:
            final = "Cancelled"
        except Exception as exc:  # noqa: BLE001
            # Show the cause in the Result box; the status line is too short and
            # gets overwritten by the final "busy off" message below.
            self._set_translate_output(friendly_error(exc))
            final = "Error: see the Result box"
        finally:
            self._set_translate_busy(False, final)

    # -- OCR extract to the paste box --------------------------------------

    def _extract_to_paste(self) -> None:
        """OCR a single image/PDF into the paste box for review before translating."""
        lang = self._ocr_lang_code()
        patterns = " ".join(f"*{ext}" for ext in OCR_EXTENSIONS)
        path = filedialog.askopenfilename(
            title="Choose an image or PDF",
            filetypes=[("Images & PDFs", patterns), ("All files", "*.*")],
            parent=active_window(self.root),
        )
        if not path:
            return
        self._start(self._extract_to_paste_worker, Path(path), lang)

    def _extract_to_paste_worker(self, path: Path, lang: Optional[str]) -> None:
        self._set_translate_busy(True, f"Reading {path.name} (OCR)…")
        final = "Extracted. Review it, then Translate."
        try:
            pages = _pages_to_read(
                path,
                lang=lang,
                pictures=bool(self.read_pictures_var.get()),
                progress=self._set_translate_status,
                cancelled=self._cancel_event.is_set,
            )
            pages, removed = remove_page_furniture(pages)
            text = "\n\n".join(pages).strip()
            self._extracted = (text, removed)
            self._set_translate_input(text)
            if not text.strip():
                final = "No text found in that file."
            elif removed:
                final = (
                    f"Extracted {len(pages)} page(s), leaving out {len(removed)} "
                    "repeated header, footer and page-number line(s). Review it, "
                    "then Translate."
                )
        except CancelledError:
            final = "Cancelled"
        except Exception as exc:  # noqa: BLE001
            self._set_translate_output(friendly_error(exc))
            final = "Error — see Result box"
        finally:
            self._set_translate_busy(False, final)

    # -- Export / clipboard ------------------------------------------------

    def _copy_translation(self) -> None:
        text = self.translate_output.get("1.0", "end-1c")
        if not text.strip():
            self.translate_status_var.set("Nothing to copy yet.")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.translate_status_var.set("Translation copied to clipboard.")

    def _save_translation_docx(self) -> None:
        text = self.translate_output.get("1.0", "end-1c")
        if not text.strip():
            self.translate_status_var.set("Nothing to save yet.")
            return
        path = filedialog.asksaveasfilename(
            title="Save translation as Word",
            defaultextension=".docx",
            initialfile="translation.docx",
            filetypes=[("Word document", "*.docx")],
            parent=active_window(self.root),
        )
        if not path:
            return
        try:
            if self._last is not None and self._last[0].rstrip() == text.rstrip():
                translation_to_docx(
                    self._last[1], path, originals=self.keep_original_var.get()
                )
            else:
                text_to_docx(text, path)
            self.translate_status_var.set(f"Saved {Path(path).name}")
        except Exception as exc:  # noqa: BLE001
            self.translate_status_var.set(friendly_error(exc))

    # -- Drag-and-drop -----------------------------------------------------

    def _on_drop_source(self, paths: List[Path]) -> None:
        """A file dropped on the paste box: OCR an image/PDF, or load a text file."""
        path = paths[0]
        if is_ocr_file(path):
            lang = self._ocr_lang_code()
            self._start(self._extract_to_paste_worker, path, lang)
        else:
            try:
                self._extracted = ("", [])
                self._set_translate_input(read_text(path))
            except UnreadableText as exc:
                self._set_translate_output(str(exc))
                self.translate_status_var.set("Not loaded: see Result")
            except OSError as exc:
                self.translate_status_var.set(friendly_error(exc))

    def _on_drop_files(self, paths: List[Path]) -> None:
        """Files dropped on the batch box: add them to the queue."""
        self._add_translate_paths(paths)
        self.translate_status_var.set(f"Added {len(paths)} file(s) to the batch.")


def _pages_to_read(
    src: Path,
    *,
    lang: Optional[str],
    pictures: bool,
    progress: Callable[[str], None],
    cancelled: Callable[[], bool],
) -> List[str]:
    """The text of each page of an image or a PDF, to be read through.

    A PDF is read by where its text sits, so that a report's table of field
    names and values comes out as "Name: value" lines and what its pictures
    say is in its place (see :func:`litmus.passages.read_pdf`).
    """
    if is_pdf(src):
        return reading_pages(
            read_pdf(
                src,
                lang=lang,
                pictures=pictures,
                progress=progress,
                cancelled=cancelled,
            )
        )
    return extract_pages(src, lang=lang, progress=progress, cancelled=cancelled)


def _outputs(
    src: Path,
    side_by_side: bool = False,
    *,
    word: bool = True,
    text: bool = True,
    extracted: bool = True,
    listing: bool = False,
    splitting: bool = False,
    printing: bool = False,
) -> List[Path]:
    """The files translating ``src`` writes.

    For a PDF, an image or a web page they depend on what was asked for: a
    Word copy (``word``), a text listing beside a side-by-side translation
    (``text``), the text as it was read (``extracted``), and what is made of
    a chat export's conversations (``listing``, ``splitting``). A web page
    is written as a copy of itself, or as a PDF where it is printed
    (``printing``).
    """
    if not (is_ocr_file(src) or webpage.is_webpage(src)):
        return [src.with_name(f"{src.stem}.en{src.suffix}")]
    out: List[Path] = []
    if extracted:
        out.append(_extracted_copy(src))
    if word:
        out.append(_word_copy(src))
    if not side_by_side:
        # The reading copy itself is text.
        return out + [_text_copy(src)]
    if webpage.is_webpage(src) and not printing:
        out += [_web_copy(src), _folder_of(src) / webreport.PICTURES_FOLDER]
        if text:
            out.append(_text_copy(src))
        if listing:
            out.append(_conversations_list(src))
        return out
    if webpage.is_webpage(src):
        out.append(_printed_copy(src))
    out.append(_side_by_side_copy(src))
    if text:
        out.append(_text_copy(src))
    if listing:
        out.append(_conversations_list(src))
    if splitting:
        out.append(_conversations_folder(src))
    return out


def _folder_of(src: Path) -> Path:
    """The folder that everything written for the PDF or image ``src`` goes in.

    Beside the original and named after it. A batch of reports then leaves
    one folder for each beside them, where it used to leave four files or
    more, and each folder can be handed on as it is. A page that is in such
    a folder of its own already (the file a folder of exports or text files
    was put together as) is translated where it is.
    """
    if src.parent.name == f"{src.stem} translation":
        return src.parent
    return src.with_name(f"{src.stem} translation")


def _together_in(folder: Path) -> Path:
    """Where what ``folder`` holds is put together, less the file's ending."""
    return folder.with_name(f"{folder.name} translation") / folder.name


def _together(folder: Path) -> Optional[Path]:
    """The file that what ``folder`` holds is put together as, if anything is."""
    kind = combined.contents(folder).kind
    if not kind:
        return None
    target = _together_in(folder)
    return target.with_name(target.name + combined.SUFFIXES[kind])


def _write(path: Path, text: str) -> None:
    """Write ``text`` to ``path``, making the folder it goes in if need be."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _extracted_copy(src: Path) -> Path:
    """Where the text read from a PDF or image is saved as it came."""
    return _folder_of(src) / f"{src.stem}.ocr.txt"


def _text_copy(src: Path) -> Path:
    """Where the translation of a PDF or image is written as text."""
    return _folder_of(src) / f"{src.stem}.en.txt"


def _web_copy(src: Path) -> Path:
    """Where the copy of a web page with its English in it is written."""
    return _folder_of(src) / f"{src.stem}.en.html"


def _printed_copy(src: Path) -> Path:
    """Where a web page is kept as the browser printed it."""
    return _folder_of(src) / f"{src.stem}.printed.pdf"


def _side_by_side_copy(src: Path) -> Path:
    """Where the side-by-side translation of a PDF is written."""
    return _folder_of(src) / f"{src.stem}.en.pdf"


def _word_copy(src: Path) -> Path:
    """Where the Word copy of a translated PDF or image is written."""
    return _folder_of(src) / f"{src.stem}.en.docx"


def _conversations_list(src: Path) -> Path:
    """Where the list of a chat export's conversations is written."""
    return _folder_of(src) / f"{src.stem}.en.conversations.xlsx"


def _conversations_folder(src: Path) -> Path:
    """Where each conversation of a chat export is written on its own.

    A short name: it is inside a folder already named after the file, and
    the files in it have long names of their own.
    """
    return _folder_of(src) / "conversations"


def _size(count: int) -> str:
    """A number of bytes in words: "640 KB", "12 MB", "1.4 GB"."""
    if count < 1024 * 1024:
        return f"{max(1, round(count / 1024))} KB"
    if count < 1024**3:
        return f"{round(count / 1024**2)} MB"
    return f"{count / 1024**3:.1f} GB"


def _duration(seconds: Optional[float]) -> str:
    """Roughly how long, in words: "about 40 sec", "about 12 min", "about 2 h 5 min"."""
    if seconds is None:
        return ""
    if seconds < 60:
        return f"about {max(1, round(seconds))} sec"
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"about {minutes} min"
    return f"about {minutes // 60} h {minutes % 60} min"
