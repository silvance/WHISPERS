"""Side-by-side machine translation of a PDF, for language triage.

Each page of the original that has foreign-language text is reproduced
unchanged on the left, its foreign passages highlighted and numbered; the
English for each numbered passage is on the right, level with it where there
is room. A first page says what the file was (name and SHA-256), what was
found in which languages, what was not translated, what produced the
translation, and that it is an unreviewed machine translation for deciding
what a qualified linguist needs to see.

The original page is placed as it is (its text stays selectable and
searchable); only the English is drawn, in the PDF standard font Helvetica,
so nothing needs embedding and every reader shows it.
"""

from __future__ import annotations

import ctypes
import datetime
import hashlib
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Dict, List, Optional, Sequence, Tuple, Union

from .documents import Section
from .passages import Box, PageText, Passage, read_pdf
from .transcription import CancelCallback, CancelledError, ProgressCallback
from .translation import (
    DocumentProgress,
    Piece,
    detect_language_scores,
    translate_document,
)

if TYPE_CHECKING:
    from .conversations import Conversation

PathLike = Union[str, Path]

NOTICE = (
    "Unreviewed machine translation, made offline to find which material "
    "needs a qualified linguist. It is not a certified translation and should "
    "not be quoted as evidence. Have a court-certified linguist translate any "
    "passage that matters."
)


# What a reader must not conclude from finding nothing marked.
LIMITS = (
    "What this cannot see: a short message in another language that is written "
    "in Latin letters (Spanish, French, Indonesian) can pass as English, and so "
    "does a language typed in Latin letters instead of its own script (pinyin, "
    "Arabic chat spelling). Finding no foreign-language text does not show "
    "there is none."
)


@dataclass
class Marked:
    """A foreign passage, its number on its page, and its translation."""

    number: int
    passage: Passage
    piece: Piece
    # The number of the conversation it is in, where the file was found to
    # hold several (see whispers.conversations); 0 is before the first.
    conversation: Optional[int] = None


@dataclass
class PrintedFrom:
    """The file a PDF was printed from: a web page out of a report.

    The PDF is then a means, not the thing translated. What is recorded is
    the file that was handed over, its SHA-256, and what printed it.
    """

    name: str
    sha256: str
    by: str


@dataclass
class Triage:
    """A PDF after its foreign passages were found and translated."""

    source: Path
    sha256: str
    pages: List[PageText]
    marked: Dict[int, List[Marked]] = field(default_factory=dict)
    names: Dict[str, str] = field(default_factory=dict)
    produced: datetime.datetime = field(
        default_factory=lambda: datetime.datetime.now().astimezone()
    )
    # (what, version) as recorded by the software itself; never guessed.
    software: List[Tuple[str, str]] = field(default_factory=list)
    # The conversations of a chat export, once whispers.conversations.assign
    # has given each marked passage its own.
    conversations: List["Conversation"] = field(default_factory=list)
    # Where each page of the original is in the side-by-side PDF last
    # written: page index -> page number in that file.
    placed: Dict[int, int] = field(default_factory=dict)
    # For one conversation taken out of a file: what it is called, and the
    # pages of the file it runs over.
    part: Optional[str] = None
    span: Optional[Tuple[int, int]] = None
    # Set where the PDF is a print of another file (see whispers.webpage).
    printed_from: Optional[PrintedFrom] = None

    def name(self, code: Optional[str]) -> str:
        return self.names.get(code or "", code or "")

    def covered(self) -> List[PageText]:
        """The pages this is about: all of them, or those of its part."""
        if self.span is None:
            return self.pages
        return self.pages[self.span[0] : self.span[1] + 1]

    def all_marked(self) -> List[Marked]:
        return [m for page in sorted(self.marked) for m in self.marked[page]]

    def _tally(self, missing: bool) -> Dict[str, Tuple[int, List[int]]]:
        out: Dict[str, Tuple[int, List[int]]] = {}
        for page in sorted(self.marked):
            for m in self.marked[page]:
                code = m.piece.missing if missing else m.piece.language
                if code is None:
                    continue
                count, pages = out.get(self.name(code), (0, []))
                if not pages or pages[-1] != page:
                    pages = pages + [page]
                out[self.name(code)] = (count + 1, pages)
        return out

    def translated(self) -> Dict[str, Tuple[int, List[int]]]:
        """Language name -> (passages translated, page indexes)."""
        return self._tally(missing=False)

    def untranslated(self) -> Dict[str, Tuple[int, List[int]]]:
        """Language name -> (passages with no language pack, page indexes)."""
        return self._tally(missing=True)

    def summary(self) -> str:
        """One or two sentences for a status line."""
        if not self.marked:
            return (
                "Found no foreign-language text to translate." + self._pictures_note()
            )
        text = (
            f"Foreign-language text on {len(self.marked)} of {len(self.pages)} page(s)."
        )
        done = self.translated()
        if done:
            parts = [f"{n} passage(s) of {lang}" for lang, (n, _) in done.items()]
            text += f" Translated {', '.join(parts)}."
        missing = self.untranslated()
        if missing:
            text += (
                f" No language pack for {', '.join(missing)}: marked, not translated."
            )
        return text + self._pictures_note()

    def unread_pictures(self) -> Tuple[int, List[int]]:
        """How many pictures were not read for text, and their page indexes."""
        pages = [p for p in self.covered() if p.pictures_unread]
        return sum(p.pictures_unread for p in pages), [p.index for p in pages]

    def _pictures_note(self) -> str:
        count, pages = self.unread_pictures()
        if not count:
            return ""
        return (
            f" {count} picture(s) on {len(pages)} page(s) were not read: any "
            "text in them is not covered."
        )


def page_list(indexes: Sequence[int]) -> str:
    """Page indexes as page numbers, runs shortened: "3, 5-9, 12"."""
    numbers = sorted({i + 1 for i in indexes})
    runs: List[str] = []
    start = prev = None
    for n in numbers + [None]:  # type: ignore[list-item]
        if start is not None and n == prev + 1:  # type: ignore[operator]
            prev = n
            continue
        if start is not None:
            runs.append(str(start) if start == prev else f"{start}-{prev}")
        start = prev = n
    return ", ".join(runs)


def sha256_of(path: PathLike) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def software_used(codes: Sequence[str], ocr: bool) -> List[Tuple[str, str]]:
    """What made a translation, as each component reports its own version."""
    from .buildinfo import build_info

    info = build_info()
    whispers = info.application_version
    if info.from_manifest:
        whispers += f" (build {info.build_id}, commit {info.git_commit})"
    else:
        whispers += " (build not identified: no build manifest)"
    out = [("WHISPERS", whispers)]
    out.append(("Argos Translate", _package_version("argostranslate", info)))
    for code, version in sorted(_pack_versions(codes).items()):
        out.append((f"Language pack {code} to English", version or "not recorded"))
    if ocr:
        out.append(("Tesseract OCR", _tesseract_version()))
    return out


def _package_version(name: str, info) -> str:
    recorded = info.dependencies.get(name)
    if recorded:
        return str(recorded)
    try:
        from importlib.metadata import version

        return version(name)
    except Exception:  # noqa: BLE001 - a bundle may not carry the metadata
        return "not recorded"


def _pack_versions(codes: Sequence[str]) -> Dict[str, str]:
    try:
        from argostranslate import package

        installed = package.get_installed_packages()
    except Exception:  # noqa: BLE001 - reported as not recorded
        return {}
    return {
        str(pkg.from_code): str(getattr(pkg, "package_version", "") or "")
        for pkg in installed
        if pkg.from_code in codes and pkg.to_code == "en"
    }


def _tesseract_version() -> str:
    try:
        from .ocr import _configure_pytesseract

        return str(_configure_pytesseract().get_tesseract_version())
    except Exception:  # noqa: BLE001 - reported as not recorded
        return "not recorded"


def translate_pages(
    source: PathLike,
    pages: List[PageText],
    *,
    forced: Optional[str],
    installed: set,
    names: Optional[Dict[str, str]] = None,
    detect: Optional[Callable[[str], List[Tuple[str, float]]]] = detect_language_scores,
    on_progress: Optional[DocumentProgress] = None,
    cancelled: Optional[CancelCallback] = None,
    translator_for: Optional[Callable[[str], object]] = None,
    software: Optional[List[Tuple[str, str]]] = None,
) -> Triage:
    """Translate the foreign passages of ``pages`` and number them per page.

    A line that only says who a message is from or to is left as it is: a
    name put through a translator comes out as something else.
    """
    passages = [p for page in pages for p in page.passages if not p.who]
    document = translate_document(
        [Section(paragraphs=[p.text for p in passages])],
        forced=forced,
        installed=installed,
        names=names,
        detect=detect,
        on_progress=on_progress,
        cancelled=cancelled,
        translator_for=translator_for,
    )
    pieces = document.sections[0].paragraphs if document.sections else []
    triage = Triage(
        source=Path(source),
        sha256=sha256_of(source),
        pages=pages,
        names=dict(document.names),
    )
    for passage, piece in zip(passages, pieces):
        if piece.translated or piece.missing:
            marks = triage.marked.setdefault(passage.page, [])
            marks.append(Marked(len(marks) + 1, passage, piece))
    if software is None:
        codes = sorted({p.language for p in pieces if p.language})
        software = software_used(codes, any(page.ocr for page in pages))
    triage.software = software
    return triage


def translate_pdf(
    source: PathLike,
    *,
    forced: Optional[str],
    installed: set,
    names: Optional[Dict[str, str]] = None,
    ocr_lang: Optional[str] = None,
    pictures: bool = False,
    progress: Optional[ProgressCallback] = None,
    on_progress: Optional[DocumentProgress] = None,
    cancelled: Optional[CancelCallback] = None,
    translator_for: Optional[Callable[[str], object]] = None,
) -> Triage:
    """Find and translate the foreign passages of the PDF at ``source``."""
    pages = read_pdf(
        source,
        lang=ocr_lang,
        pictures=pictures,
        progress=progress,
        cancelled=cancelled,
    )
    return translate_pages(
        source,
        pages,
        forced=forced,
        installed=installed,
        names=names,
        on_progress=on_progress,
        cancelled=cancelled,
        translator_for=translator_for,
    )


# -- Plain text ----------------------------------------------------------------


def header_lines(triage: Triage) -> List[str]:
    """What the file was, what was found, and what made the translation."""
    lines = [f"File: {triage.source.name}", f"SHA-256: {triage.sha256}"]
    if triage.printed_from is not None:
        # The file that was handed over first; the print of it is what the
        # pages that follow are, and is named so that it can be found.
        origin = triage.printed_from
        lines = [
            f"File: {origin.name}",
            f"SHA-256: {origin.sha256}",
            f"Printed as pages by {origin.by}: {triage.source.name}, SHA-256 "
            f"{triage.sha256}",
        ]
    if triage.part is not None and triage.span is not None:
        first, last = triage.span
        lines.append(f"Part of the file: {triage.part}")
        lines.append(
            f"Pages: {page_list(list(range(first, last + 1)))} of {len(triage.pages)}"
        )
    else:
        lines.append(f"Pages: {len(triage.pages)}")
    if triage.conversations:
        count = sum(1 for c in triage.conversations if c.number)
        lines.append(
            f"Conversations: {count}, each found by the box that names its members"
        )
    if triage.marked:
        lines.append(
            f"Pages with foreign-language text: {page_list(list(triage.marked))}"
        )
    for lang, (count, pages) in triage.translated().items():
        lines.append(
            f"{lang}: {count} passage(s) translated, on page(s) {page_list(pages)}"
        )
    for lang, (count, pages) in triage.untranslated().items():
        lines.append(
            f"{lang}: {count} passage(s) NOT translated (no language pack in this "
            f"copy), on page(s) {page_list(pages)}"
        )
    scanned = [page for page in triage.covered() if page.ocr]
    if scanned:
        lines.append(
            f"Read from images with OCR: page(s) {page_list([p.index for p in scanned])}"
        )
    read = [page for page in triage.covered() if page.pictures_read]
    if read:
        lines.append(
            f"Pictures read with OCR: {sum(len(p.pictures_read) for p in read)}, on "
            f"page(s) {page_list([p.index for p in read])}"
        )
    count, unread = triage.unread_pictures()
    if count:
        lines.append(
            f"Pictures NOT read: {count}, on page(s) {page_list(unread)}. Any text "
            "in them (a screenshot, a photographed document) is not in this "
            "translation."
        )
    lines.append(f"Produced: {triage.produced.strftime('%Y-%m-%d %H:%M %Z').strip()}")
    lines += [f"{what}: {version}" for what, version in triage.software]
    return lines


def render_text(triage: Triage) -> str:
    """Every marked passage with its translation, page by page."""
    lines = ["Machine translation for language triage", "", NOTICE, "", LIMITS, ""]
    lines += header_lines(triage)
    by_number = {c.number: c for c in triage.conversations}
    if by_number:
        lines += ["", "The conversations:"]
        for c in triage.conversations:
            members = f": {c.title}" if c.number else ""
            lines.append(
                f"  {c.label} ({_pages_of(c).lower()}){members} - "
                f"{_found_in(triage, c)}"
            )
    current: Optional[int] = None
    for page in sorted(triage.marked):
        lines += ["", f"──────── Page {page + 1} ────────"]
        for m in triage.marked[page]:
            lines.append("")
            if m.conversation in by_number and m.conversation != current:
                # The conversation changes here: on this page, or with it.
                current = m.conversation
                c = by_number[current]
                name = f"{c.label}: {c.title}" if c.number else c.label
                lines += [f"════ {name} ════", ""]
            if m.piece.missing:
                lines.append(
                    f"[{m.number}] {triage.name(m.piece.missing)}: not translated "
                    "(no language pack)"
                )
                lines.append(f"    Original: {m.passage.text}")
                continue
            lines.append(f"[{m.number}] {triage.name(m.piece.language)}")
            lines.append(f"    Original: {m.passage.text}")
            lines.append(f"    English:  {m.piece.text}")
    return "\n".join(lines).rstrip() + "\n"


def _pages_of(conversation: "Conversation") -> str:
    """ "Pages 3-7" or "Page 3": the pages of the original a conversation is on."""
    first, last = conversation.page + 1, conversation.last_page + 1
    return f"Page {first}" if last <= first else f"Pages {first}-{last}"


def _found_in(triage: Triage, conversation: "Conversation") -> str:
    """What was marked in a conversation: "36 foreign passage(s): Chinese 36"."""
    if not conversation.marked:
        return "no foreign-language text found"
    languages = ", ".join(
        f"{name} {count}" for name, count in conversation.languages(triage).items()
    )
    return f"{len(conversation.marked)} foreign passage(s): {languages}"


# -- PDF -----------------------------------------------------------------------

_HIGHLIGHT = (255, 214, 0, 90)
_MISSING_HIGHLIGHT = (230, 60, 60, 70)
_TAG = (176, 82, 0)
_MISSING_TAG = (176, 0, 32)
_GREY = (95, 95, 95)
_LINK = (0, 70, 160)
_BLACK = (0, 0, 0)
_MARGIN = 28.0
_GUTTER = 16.0
_BODY = 9.0
_LEADING = 11.0


def _latin(text: str) -> str:
    """``text`` in characters Helvetica can show; anything else becomes [?].

    A translation can keep words it did not know (a name) in the original
    script; the original is beside it, and the Word copy shows them.
    """
    out: List[str] = []
    unknown = False
    for ch in text:
        if ch in "\r\n\t":
            ch = " "
        try:
            ch.encode("cp1252")
            ok = ch.isprintable()
        except UnicodeEncodeError:
            base = unicodedata.normalize("NFKD", ch)[:1]
            ok = bool(base) and base.isascii() and base.isprintable()
            ch = base
        if ok:
            out.append(ch)
            unknown = False
        elif not unknown:
            out.append("[?]")
            unknown = True
    return "".join(out)


class _Pdf:
    """Drawing on new pages with pdfium: text, boxes, the original page."""

    def __init__(self, doc=None) -> None:
        import pypdfium2 as pdfium
        import pypdfium2.raw as raw

        self.pdfium = pdfium
        self.raw = raw
        # A font belongs to the document it was loaded for.
        self.doc = pdfium.PdfDocument.new() if doc is None else doc
        self.regular = raw.FPDFText_LoadStandardFont(self.doc.raw, b"Helvetica")
        self.bold = raw.FPDFText_LoadStandardFont(self.doc.raw, b"Helvetica-Bold")
        self._widths: Dict[Tuple[int, str], float] = {}
        self._buffers: List[ctypes.Array] = []

    def width(self, text: str, font, size: float) -> float:
        total = 0.0
        key_font = id(font)
        for ch in text:
            key = (key_font, ch)
            if key not in self._widths:
                value = ctypes.c_float()
                self.raw.FPDFFont_GetGlyphWidth(
                    font, ord(ch), ctypes.c_float(1000.0), ctypes.byref(value)
                )
                self._widths[key] = value.value / 1000.0
            total += self._widths[key]
        return total * size

    def wrap(self, text: str, font, size: float, width: float) -> List[str]:
        lines: List[str] = []
        for paragraph in _latin(text).split("\n"):
            line = ""
            for word in paragraph.split():
                candidate = f"{line} {word}" if line else word
                if self.width(candidate, font, size) <= width:
                    line = candidate
                    continue
                if line:
                    lines.append(line)
                while self.width(word, font, size) > width and len(word) > 1:
                    cut = len(word) - 1
                    while cut > 1 and self.width(word[:cut], font, size) > width:
                        cut -= 1
                    lines.append(word[:cut])
                    word = word[cut:]
                line = word
            lines.append(line)
        return lines

    def text(
        self,
        page,
        text: str,
        x: float,
        y: float,
        font,
        size: float,
        rgb=_BLACK,
        turn: Tuple[float, float, float, float] = (1.0, 0.0, 0.0, 1.0),
    ):
        """Draw ``text`` from (x, y); ``turn`` is the rotation part of its matrix."""
        raw = self.raw
        obj = raw.FPDFPageObj_CreateTextObj(self.doc.raw, font, ctypes.c_float(size))
        data = (_latin(text) + "\0").encode("utf-16-le")
        buffer = ctypes.create_string_buffer(data, len(data))
        self._buffers.append(buffer)
        raw.FPDFText_SetText(obj, ctypes.cast(buffer, raw.FPDF_WIDESTRING))
        raw.FPDFPageObj_SetFillColor(obj, *rgb, 255)
        raw.FPDFPageObj_Transform(obj, *turn, x, y)
        raw.FPDFPage_InsertObject(page.raw, obj)

    def rect(self, page, box: Box, rgba, stroke: Optional[Tuple[int, int, int]] = None):
        raw = self.raw
        left, bottom, right, top = box
        obj = raw.FPDFPageObj_CreateNewRect(left, bottom, right - left, top - bottom)
        raw.FPDFPageObj_SetFillColor(obj, *rgba)
        if stroke is not None:
            raw.FPDFPageObj_SetStrokeColor(obj, *stroke, 255)
            raw.FPDFPageObj_SetStrokeWidth(obj, ctypes.c_float(0.5))
        raw.FPDFPath_SetDrawMode(obj, raw.FPDF_FILLMODE_WINDING, stroke is not None)
        raw.FPDFPage_InsertObject(page.raw, obj)

    def image(self, page, bitmap, box: Box) -> None:
        """Place the picture in ``bitmap`` so that it fills ``box``."""
        left, bottom, right, top = box
        picture = self.pdfium.PdfImage.new(self.doc)
        picture.set_bitmap(bitmap)
        picture.set_matrix(
            self.pdfium.PdfMatrix()
            .scale(right - left, top - bottom)
            .translate(left, bottom)
        )
        page.insert_obj(picture)

    def draw(self, page, sheet: "_Sheet") -> None:
        """Draw what was laid out on ``sheet`` onto ``page``."""
        for kind, *what in sheet.marks:
            if kind == "rect":
                self.rect(page, *what)
            else:
                text, x, y, bold, size, rgb = what
                font = self.bold if bold else self.regular
                self.text(page, text, x, y, font, size, rgb)

    def save(self, path: PathLike) -> None:
        self.doc.save(str(path))
        self.doc.close()


class _Sheet:
    """One page of the result as laid out: the boxes and text to draw on it.

    Laying a page out and drawing it are kept apart so that pages can be
    drawn many at a time (see :func:`_add_sheets`).
    """

    def __init__(self, index: int, width: float, height: float) -> None:
        # The page of the original shown on the left, and its size as shown.
        self.index = index
        self.width = width
        self.height = height
        self.marks: List[tuple] = []

    def rect(self, box: Box, rgba, stroke: Optional[Tuple[int, int, int]] = None):
        self.marks.append(("rect", box, rgba, stroke))

    def text(self, text: str, x: float, y: float, bold: bool, size: float, rgb=_BLACK):
        self.marks.append(("text", text, x, y, bold, size, rgb))

    def tag(self, out: _Pdf, number: int, x: float, y_top: float, rgb) -> float:
        """A numbered tag with its top left at (x, y_top); returns its width."""
        label = str(number)
        width = out.width(label, out.bold, 6.5) + 4
        self.rect((x, y_top - 9, x + width, y_top), (*rgb, 255))
        self.text(label, x + 2, y_top - 7, True, 6.5, (255, 255, 255))
        return width


# How many pages of the result are drawn in one go. More share their fonts
# with more pages; fewer keep each go quick (see _add_sheets).
_SHEETS_AT_ONCE = 200


def write_pdf(
    triage: Triage,
    path: PathLike,
    *,
    progress: Optional[ProgressCallback] = None,
    cancelled: Optional[CancelCallback] = None,
    contents: bool = True,
    links: bool = False,
) -> Path:
    """Write the side-by-side translation of ``triage`` to ``path``.

    Where the file was found to hold several conversations, they are listed
    after the first page, unless ``contents`` is False. ``links`` says that
    the rows of that list will be made to lead to their conversations (see
    :mod:`whispers.bookmarks`), so they are drawn to look it. The file
    appears under its name only once it is whole.
    """
    import pypdfium2 as pdfium

    out = _Pdf()
    source = pdfium.PdfDocument(str(triage.source))
    try:
        half, height = _sheet_size(triage)
        width = 2 * half
        listed = list(triage.conversations) if contents else []
        plan = _list_plan(listed, half, height)
        _summary_page(out, triage, width, height, listed=bool(listed))
        # The pages before the first page of the original: this one, and the list.
        count = 1 + len(plan)
        triage.placed = {}
        waiting: List[_Sheet] = []
        pages = sorted(triage.marked)
        for done, index in enumerate(pages, 1):
            if cancelled is not None and cancelled():
                raise CancelledError("Cancelled.")
            sheets = _lay_out(out, triage, index)
            triage.placed[index] = count + 1
            count += len(sheets)
            same_size = not waiting or (
                round(waiting[0].width, 2) == round(sheets[0].width, 2)
                and round(waiting[0].height, 2) == round(sheets[0].height, 2)
            )
            if waiting and (
                not same_size or len(waiting) + len(sheets) > _SHEETS_AT_ONCE
            ):
                _add_sheets(out, source, waiting)
                waiting = []
            waiting += sheets
            if progress is not None and (done % 20 == 0 or done == len(pages)):
                progress(f"Writing the side-by-side PDF: page {done} of {len(pages)}…")
        if waiting:
            _add_sheets(out, source, waiting)
        if plan:
            if progress is not None:
                progress("Writing the list of conversations…")
            _add_list(out, source, triage, plan, half, height, links, cancelled)
    finally:
        source.close()
    target = Path(path)
    unfinished = target.with_name(target.name + ".part")
    out.save(unfinished)
    unfinished.replace(target)
    return target


def _footer_text(triage: Triage) -> str:
    name, digest = triage.source.name, triage.sha256
    if triage.printed_from is not None:
        name, digest = triage.printed_from.name, triage.printed_from.sha256
    return (
        f"{name}  ·  SHA-256 {digest[:16]}…  ·  Unreviewed "
        "machine translation for triage, not a certified translation"
    )


def _footer(out: _Pdf, page, triage: Triage) -> None:
    out.text(page, _footer_text(triage), _MARGIN, 14, out.regular, 6.5, _GREY)


def _summary_page(
    out: _Pdf, triage: Triage, width: float, height: float, listed: bool = False
) -> None:
    page = out.doc.new_page(width, height)
    y = height - _MARGIN - 16
    out.text(
        page,
        "Machine translation for language triage",
        _MARGIN,
        y,
        out.bold,
        16,
    )
    y -= 26
    text_width = min(width - 2 * _MARGIN, 640)
    notice = out.wrap(NOTICE, out.bold, 10, text_width - 16)
    box_height = 12 * len(notice) + 12
    out.rect(
        page,
        (_MARGIN, y - box_height + 10, _MARGIN + text_width, y + 10),
        (255, 243, 205, 255),
        stroke=(176, 82, 0),
    )
    for line in notice:
        out.text(page, line, _MARGIN + 8, y - 4, out.bold, 10)
        y -= 12
    y -= 18
    for line in header_lines(triage):
        for wrapped in out.wrap(line, out.regular, 9.5, text_width):
            if y < _MARGIN + 30:
                break
            out.text(page, wrapped, _MARGIN, y, out.regular, 9.5)
            y -= 12.5
    y -= 10
    how = (
        "How to read it: each original page with foreign-language text follows, "
        "unchanged, on the left. Its foreign passages are highlighted and "
        "numbered; the English for each number is on the right, level with it "
        "where there is room. Passages in red have no language pack in this copy "
        "and were not translated. Text in English, and pages with no "
        "foreign-language text, were left as they are and are not repeated here. "
        "A line that only names who a message is from or to is left as it is "
        "written: a name is not translated."
    )
    if listed:
        how = (
            "The conversations in this file are listed on the next page(s), each "
            "with the page it starts on. " + how
        )
    for paragraph in (how, LIMITS):
        for wrapped in out.wrap(paragraph, out.regular, 9.5, text_width):
            out.text(page, wrapped, _MARGIN, y, out.regular, 9.5, _GREY)
            y -= 12.5
        y -= 6
    _footer(out, page, triage)
    page.gen_content()
    page.close()


def _add_sheets(out: _Pdf, source, sheets: Sequence[_Sheet]) -> None:
    """Add ``sheets``, all of one page size, to the end of the result.

    Each sheet shows a page of the original on its left half. The originals
    are copied over together and set two to a sheet beside a blank page, so
    that the library places each one as it is shown (turned pages, pages
    whose coordinates do not start at their corner) and copies what they
    share, the fonts above all, once for all of them. Copied one page at a
    time, every page carried its own copy of every font it used: 338 test
    pages made a 15 MB file from 0.6 MB, and a long report would not fit in
    memory.

    The sheets are drawn in a document of their own and moved to the result
    when done. The library looks through the whole of a document each time
    a page in it is finished, so finishing the pages of a long result one by
    one in the result itself took four times as long for twice the pages,
    and a report of thousands never finished.
    """
    raw, pdfium = out.raw, out.pdfium
    width, height = sheets[0].width, sheets[0].height
    originals = pdfium.PdfDocument.new()
    try:
        indexes = (ctypes.c_int * len(sheets))(*[sheet.index for sheet in sheets])
        if not raw.FPDF_ImportPagesByIndex(
            originals.raw, source.raw, indexes, len(sheets), 0
        ):
            raise RuntimeError("Could not copy the pages of the original.")
        for place in range(len(sheets)):
            originals.new_page(width, height, index=2 * place + 1).close()
        handle = raw.FPDF_ImportNPagesToOne(
            originals.raw, ctypes.c_float(2 * width), ctypes.c_float(height), 2, 1
        )
        if not handle:
            raise RuntimeError("Could not set the original pages beside their English.")
        drawn = _Pdf(pdfium.PdfDocument(handle))
        try:
            if len(drawn.doc) != len(sheets):
                raise RuntimeError("The original pages did not come over one for one.")
            for place, sheet in enumerate(sheets):
                page = drawn.doc[place]
                drawn.draw(page, sheet)
                page.gen_content()
                page.close()
            out.doc.import_pages(drawn.doc)
        finally:
            drawn.doc.close()
    finally:
        originals.close()


# -- The list of conversations -----------------------------------------------------

# Room on a page of the list for its heading and for its foot.
_LIST_HEAD = 56.0
_LIST_FOOT = 30.0
# The lines of words beside each box, and the space between two rows.
_ROW_WORDS = 48.0
_ROW_GAP = 8.0
# A group's box can name hundreds of members: this much of it, from its top,
# is enough to know it by.
_TALLEST_BOX = 130.0
# The picture of a box has this many dots to the point (180 to the inch).
_BOX_DOTS = 2.5
# How many pages of the list are drawn in one go (see _add_sheets).
_LIST_PAGES_AT_ONCE = 40


def _box_shown(conversation: "Conversation", half: float) -> Tuple[Box, float]:
    """The part of a conversation's box the list shows, and how much smaller."""
    assert conversation.box is not None
    left, bottom, right, top = conversation.box
    part = (left, max(bottom, top - _TALLEST_BOX), right, top)
    return part, min(1.0, (half - 12.0) / max(1.0, right - left))


def _row_height(conversation: "Conversation", half: float) -> float:
    if conversation.box is None:
        return _ROW_WORDS + _ROW_GAP
    part, scale = _box_shown(conversation, half)
    return max(_ROW_WORDS, (part[3] - part[1]) * scale) + _ROW_GAP


def _sheet_size(triage: Triage) -> Tuple[float, float]:
    """The size of a page of the original as shown: half a sheet's width, its height."""
    first = triage.pages[0] if triage.pages else None
    return (first.width if first else 612.0), (first.height if first else 792.0)


def list_places(triage: Triage) -> List[Tuple[int, Box, "Conversation"]]:
    """Where each conversation's row is in the list at the front of the PDF.

    For each: the page of the list it is on (from 0), and the row's box on
    that page.
    """
    half, height = _sheet_size(triage)
    places: List[Tuple[int, Box, "Conversation"]] = []
    for number, rows in enumerate(_list_plan(triage.conversations, half, height)):
        top = height - _LIST_HEAD
        for conversation in rows:
            bottom = top - _row_height(conversation, half)
            places.append((number, (0.0, bottom, 2 * half, top), conversation))
            top = bottom
    return places


def _list_plan(
    listed: Sequence["Conversation"], half: float, height: float
) -> List[List["Conversation"]]:
    """The conversations set out on the pages of the list, a row for each."""
    room = height - _LIST_HEAD - _LIST_FOOT
    pages: List[List["Conversation"]] = []
    used = room + 1
    for conversation in listed:
        high = _row_height(conversation, half)
        if used + high > room:
            pages.append([])
            used = 0.0
        pages[-1].append(conversation)
        used += high
    return pages


def _add_list(
    out: _Pdf,
    source,
    triage: Triage,
    plan: Sequence[Sequence["Conversation"]],
    half: float,
    height: float,
    links: bool = False,
    cancelled: Optional[CancelCallback] = None,
) -> None:
    """Add the list of conversations after the first page of the result.

    Each conversation is shown by a picture of the box it starts with, taken
    from its page of the original: the names in it are in whatever script
    they were written in, which the font the English is drawn in cannot
    show. Beside it is where the conversation is, in the original and in
    this file.

    A picture, because the box cannot be had any other way without what
    surrounds it. Set in as the original pages are, the whole of its page
    comes with it and is only hidden, so a search finds text nobody can
    see; and the page cannot be cut down first, because the library, made
    to write a page of the original out again, has been seen to put other
    characters in the place of Chinese names.

    The pages are drawn in documents of their own, a few at a time, for the
    reason the pages of the result are (see :func:`_add_sheets`).
    """
    for start in range(0, len(plan), _LIST_PAGES_AT_ONCE):
        if cancelled is not None and cancelled():
            raise CancelledError("Cancelled.")
        drawn = _Pdf()
        try:
            for number, rows in enumerate(plan[start : start + _LIST_PAGES_AT_ONCE]):
                page = drawn.doc.new_page(2 * half, height)
                _list_page(drawn, page, source, triage, rows, start + number > 0, links)
                page.gen_content()
                page.close()
            out.doc.import_pages(drawn.doc, index=1 + start)
        finally:
            drawn.doc.close()


def _list_page(
    out: _Pdf,
    page,
    source,
    triage: Triage,
    rows: Sequence["Conversation"],
    continued: bool,
    links: bool = False,
) -> None:
    """Draw one page of the list: its heading, then each box and where it leads."""
    width, height = page.get_size()
    half = width / 2
    total = sum(1 for c in triage.conversations if c.number)
    title = "Conversations in this file" + (" (continued)" if continued else "")
    out.text(page, title, _MARGIN, height - 24, out.bold, 13)
    note = (
        f"{total} conversation(s) were found, each by the box that names its "
        "members. Left: a picture of that box from the original. Right: where "
        "the conversation is. Pages with no foreign-language text are not in "
        "this file; the page numbers of the original are those of the whole file."
    )
    y = height - 37
    for line in out.wrap(note, out.regular, 8, width - 2 * _MARGIN)[:2]:
        out.text(page, line, _MARGIN, y, out.regular, 8, _GREY)
        y -= 9.5
    panel_left = half + _GUTTER
    panel_width = max(160.0, half - _GUTTER - _MARGIN)
    top = height - _LIST_HEAD
    for conversation in rows:
        bottom = top - _row_height(conversation, half)
        out.rect(page, (0, top - 0.5, width, top), (180, 180, 180, 255))
        out.rect(page, (half, bottom, half + 0.6, top - 0.5), (180, 180, 180, 255))
        if conversation.box is None:
            out.text(page, conversation.label, _MARGIN, top - 17, out.bold, 9)
        else:
            _box_picture(out, page, source, triage, conversation, top - _ROW_GAP / 2)
        x = panel_left
        if conversation.number:
            tag = str(conversation.number)
            tag_width = out.width(tag, out.bold, 6.5) + 4
            out.rect(page, (x, top - 15, x + tag_width, top - 6), (*_TAG, 255))
            out.text(page, tag, x + 2, top - 13, out.bold, 6.5, (255, 255, 255))
            x += tag_width + 4
        where = f"{_pages_of(conversation)} of the original"
        out.text(page, where, x, top - 13, out.bold, 9)
        y = top - 25
        # Its members in the letters this font has: found by a search for an
        # account name or a number, which the picture is not.
        if conversation.number:
            members = out.wrap(conversation.title, out.regular, 7.5, panel_width)
            out.text(page, members[0], panel_left, y, out.regular, 7.5, _GREY)
            y -= 10.5
        found = _found_in(triage, conversation)
        found = found[:1].upper() + found[1:]
        line = out.wrap(found, out.regular, 8.5, panel_width)[0]
        out.text(page, line, panel_left, y, out.regular, 8.5)
        y -= 10.5
        first = conversation.marked[0].passage.page if conversation.marked else None
        if first is None:
            out.text(page, "Not in this file.", panel_left, y, out.regular, 8.5, _GREY)
        else:
            starts = f"Starts on page {triage.placed.get(first, '?')} of this file."
            # In the blue of a link where a click on the row will lead there.
            ink = _LINK if links else _BLACK
            out.text(page, starts, panel_left, y, out.regular, 8.5, ink)
            if conversation.untranslated:
                out.text(
                    page,
                    f"{conversation.untranslated} passage(s) not translated: no "
                    "language pack in this copy.",
                    panel_left + out.width(starts, out.regular, 8.5) + 8,
                    y,
                    out.regular,
                    8.5,
                    _MISSING_TAG,
                )
        top = bottom
    out.rect(page, (0, top - 0.5, width, top), (180, 180, 180, 255))
    _footer(out, page, triage)


def _box_picture(
    out: _Pdf, page, source, triage: Triage, conversation: "Conversation", top: float
) -> None:
    """Put a picture of a conversation's box on ``page``, its top at ``top``."""
    half = page.get_size()[0] / 2
    info = triage.pages[conversation.page]
    part, scale = _box_shown(conversation, half)
    original = source[conversation.page]
    try:
        bitmap = original.render(
            scale=_BOX_DOTS,
            crop=(
                max(0.0, part[0]),
                max(0.0, part[1]),
                max(0.0, info.width - part[2]),
                max(0.0, info.height - part[3]),
            ),
            grayscale=True,
        )
    finally:
        original.close()
    try:
        across, up = (part[2] - part[0]) * scale, (part[3] - part[1]) * scale
        # Where it is across its own page, as far as it fits there.
        left = max(6.0, min(part[0] * scale, half - across - 6.0))
        out.image(page, bitmap, (left, top - up, left + across, top))
    finally:
        bitmap.close()


def _lay_out(out: _Pdf, triage: Triage, index: int) -> List[_Sheet]:
    """The sheets for page ``index``: its passages marked, the English beside them.

    One sheet, and further ones showing the page again where the English
    runs on. ``out`` is used to measure text.
    """
    info = triage.pages[index]
    marks = triage.marked[index]
    panel_left = info.width + _GUTTER
    panel_width = max(160.0, info.width - _GUTTER - _MARGIN)
    total = len(triage.pages)
    sheets: List[_Sheet] = []
    # Which conversation the page is in, where the file holds several: its
    # box is pages back, and the list at the front says who is in it.
    numbers = sorted({m.conversation for m in marks if m.conversation})
    where = ""
    if len(numbers) == 1:
        where = f"  ·  Conversation {numbers[0]}"
    elif numbers:
        where = f"  ·  Conversations {numbers[0]}-{numbers[-1]}"

    def new_sheet(continued: bool) -> _Sheet:
        sheet = _Sheet(index, info.width, info.height)
        sheet.rect((info.width, 0, info.width + 0.6, info.height), (180, 180, 180, 255))
        for m in marks:
            missing = bool(m.piece.missing)
            left, bottom, right, top = m.passage.box
            sheet.rect(
                (left - 1, bottom - 1, right + 1, top + 1),
                _MISSING_HIGHLIGHT if missing else _HIGHLIGHT,
            )
            tag_width = out.width(str(m.number), out.bold, 6.5) + 4
            x = left - tag_width - 2 if left - tag_width - 2 > 2 else left
            sheet.tag(out, m.number, x, top + 1, _MISSING_TAG if missing else _TAG)
        title = f"Page {index + 1} of {total}{where}"
        if continued:
            title += " (continued)"
        sheet.text(title, panel_left, info.height - _MARGIN, True, 9)
        sheet.text(
            "English machine translation of the numbered passages",
            panel_left,
            info.height - _MARGIN - 11,
            False,
            7,
            _GREY,
        )
        sheet.text(_footer_text(triage), _MARGIN, 14, False, 6.5, _GREY)
        sheets.append(sheet)
        return sheet

    sheet = new_sheet(False)
    cursor = info.height - _MARGIN - 28
    aligned = True
    for m in marks:
        missing = bool(m.piece.missing)
        language = triage.name(m.piece.missing or m.piece.language)
        label = (
            f"{language}: no language pack in this copy, not translated"
            if missing
            else language
        )
        body = (
            "Needs a linguist: this copy cannot translate it."
            if missing
            else m.piece.text
        )
        lines = out.wrap(body, out.regular, _BODY, panel_width - 4)
        needed = 11 + _LEADING * len(lines)
        top = min(cursor, m.passage.box[3]) if aligned else cursor
        room = top - _MARGIN - 10
        fits_a_page = needed <= info.height - 2 * _MARGIN - 40
        # A passage that would not fit goes to the next page, unless it would
        # not fit on one anyway: then it starts here and runs on.
        if room < needed and (fits_a_page or room < 11 + 3 * _LEADING):
            sheet = new_sheet(True)
            aligned = False
            top = info.height - _MARGIN - 28
        tag_width = sheet.tag(
            out, m.number, panel_left, top, _MISSING_TAG if missing else _TAG
        )
        sheet.text(
            label,
            panel_left + tag_width + 4,
            top - 7,
            True,
            7.5,
            _MISSING_TAG if missing else _GREY,
        )
        y = top - 11 - _BODY
        for line in lines:
            if y < _MARGIN + 10:
                sheet = new_sheet(True)
                aligned = False
                y = info.height - _MARGIN - 28 - _BODY
            sheet.text(line, panel_left, y, False, _BODY)
            y -= _LEADING
        cursor = y - 4
    return sheets
