"""A report saved as a web page, translated where it stands.

A forensic tool can write a report as a web page in a folder of its own: the
page, and beside it the folders its pictures and attachments are in
(Cellebrite: ``Report.html`` with ``attachments``, ``icons``,
``party_photos`` and ``resources``). The page is the copy of a report that
is easiest to read, and the only one from which a picture a message carried
can be opened.

Here the page is copied, and the English is put under each passage of it
that is in another language. The copy reads as the report does: its boxes,
its bubbles and its links are the report's own, because nothing of the page
is taken apart and built again. The page is read as a run of text and tags,
the text between two breaks is a passage, and what is added goes in at the
end of a passage. No tag of the report is moved, so a report written
another way than the one this was made from still comes out whole.

Four more things are done with what the page shows:

- **Conversations.** A conversation starts at the passage that names its
  members ("Participants:"), in the table that holds it. Each gets a line
  above it that leads to the one before and the one after, and the copy
  starts with a list of them.
- **Pictures.** A picture the page leads to is a file in the report's
  folder. It is read with OCR at its full size, not as the thumbnail the
  page shows, and what it says is translated with the rest. The English goes
  under the thumbnail, with a link to a page of its own: the picture with
  its passages marked, and the English beside it. A picture that gave
  nothing to translate has a line under it that says why.
- **Addresses.** The copy is written in a folder beside the page, so every
  address in it that is relative to the page is rewritten to lead back to
  the report's folder. Nothing the report holds is copied or changed.
- **Source Info.** Under every message a report names the files of the
  extraction the message was read from, and where in each: several long
  lines to a message of a few words. The box of a conversation names its
  files the same way ("Source file:"). On request both are left out of the
  copy (:func:`read`, ``without_sources``). The report itself keeps them.

A page that builds what it shows with a script has little text to find this
way; that one has to be printed (see :mod:`litmus.webpage`).
"""

from __future__ import annotations

import bisect
import datetime
import html
import os
import re
import tempfile
from array import array
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union
from urllib.parse import quote, unquote, urljoin

from .conversations import _FIELD, _MEMBERS
from .documents import Section, names_who
from .side_by_side import LIMITS, NOTICE, sha256_of, software_used
from .transcription import CancelCallback, CancelledError, ProgressCallback
from .translation import (
    DocumentProgress,
    Piece,
    detect_language_scores,
    translate_document,
)
from .webpage import decoded
from .xlsx import Cell, write_sheet

PathLike = Union[str, Path]

# Where one passage ends and the next begins.
_BLOCKS = frozenset(
    "address article aside blockquote br caption dd div dl dt fieldset "
    "figcaption figure footer form h1 h2 h3 h4 h5 h6 header hr li main nav ol "
    "p pre section table tbody td tfoot th thead tr ul".split()
)
# What is not for reading, and where nothing may be added.
_UNSEEN = frozenset(
    "script style head title noscript template svg select textarea".split()
)
# Tags that hold nothing, and so have no end.
_VOID = frozenset(
    "area base br col embed hr img input link meta param source track wbr".split()
)
# The attributes of a tag that hold an address.
_ADDRESSES = frozenset("src href poster data background".split())
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")
_CSS_URL = re.compile(r"""url\(\s*(['"]?)([^'")]+)\1\s*\)""", re.IGNORECASE)
_CSS_IMPORT = re.compile(r"""(@import\s+)(['"])([^'"]+)\2""", re.IGNORECASE)
# A box with no table of its own is taken to end this many passages on.
_MOST_BOX_LINES = 80
# The field a message ends with: what comes before it is not a box's.
_ENDS_MESSAGE = frozenset({"Source Info"})
# What a message's Source Info block starts with, or the files of a
# conversation in its box, and anything on that line.
_SOURCE = re.compile(r"^Source (Info|file)\s*[:：]\s*(.*)$", re.IGNORECASE)
# The field of a box that holds its files.
_SOURCE_FIELD = "source file"
# The name a line starts with: "Body file: ". Not the letter of a drive.
_LABEL = re.compile(r"^[A-Z][A-Za-z ]{1,30}[:：]\s*")
# A file of an extraction, by the folders that lead to it: the first of them.
_PATH = re.compile(r"^([^\s/\\][^/\\]*)[/\\]\S")
# Where in a file something was read: "… : 0x1A2B3", "… : (Size: 4096 bytes)".
_PLACE = re.compile(r"\s:\s*(?:0x[0-9A-Fa-f]+\b|\((?:Table|Size)\s*:)")
# The same where a page gives it a cell of its own.
_PLACE_ALONE = re.compile(r"^(?:0x[0-9A-Fa-f]+|\((?:Table|Size)\s*:[^)]*\))$")
# What may stand between a passage and the break that ends it.
_INLINE = re.compile(
    r"^(?:\s|</?(?:a|b|code|em|font|i|small|span|strong|tt|u)\b[^<>]*>)*$",
    re.IGNORECASE,
)
# The members of a conversation can be set out after the table that names
# them: they are looked for no further than this many passages on.
_MOST_MEMBER_LINES = 24
# Fewer than this many boxes, and the page is not a set of conversations.
_FEWEST = 2
# A picture the page only shows (no link leads to it) is read when its
# shorter side is at least this many pixels: a screenshot, not a thumbnail
# or a face. The small ones are read on request.
_LARGE_PICTURE = 300
# Nothing this small holds text.
_TINY_PICTURE = 40
# Words OCR finds in a photograph of something other than text are read with
# little confidence (0-100); a paragraph below this is left out.
_PICTURE_MIN_CONFIDENCE = 45.0
# How much of what a picture says is shown under it in the report.
_SHOWN_OF_PICTURE = 400
# How much of who is in a conversation the line above it has room for.
_LONGEST_IN_BAR = 90
# The list of conversations starts open up to this many.
_OPEN_LIST = 60
# Characters a file name cannot hold on Windows.
_NOT_IN_NAMES = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# The most fields of the boxes that get a column of their own in the list.
_MOST_FIELDS = 8

# How a picture file starts, whatever it is called: a report can name a
# picture ``21.pic``.
_SIGNATURES = (
    b"\xff\xd8\xff",
    b"\x89PNG\r\n\x1a\n",
    b"GIF87a",
    b"GIF89a",
    b"BM",
    b"II*\x00",
    b"MM\x00*",
)

OcrBox = Tuple[int, int, int, int]


@dataclass
class Line:
    """A passage of the page: the text between two breaks."""

    text: str
    # Where its text starts in the page as written, and where what follows
    # its last word starts: there its English goes.
    start: int
    end: int
    # A line that only says who a message is from or to: not translated.
    who: bool = False
    # Part of a message's Source Info block that the copy is written without.
    left_out: bool = False


@dataclass
class Conversation:
    """A conversation of the page: where it starts, and what its box says."""

    number: int
    # Where its box starts in the page as written.
    at: int
    fields: List[Tuple[str, str]] = field(default_factory=list)
    members: List[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        return f"Conversation {self.number}"

    @property
    def title(self) -> str:
        """What it is called: its name where it has one, or else its members."""
        name = self.value("Name")
        text = name or ", ".join(self.members)
        return text if len(text) <= 120 else text[:117].rstrip() + "…"

    def value(self, name: str) -> str:
        return next((v for n, v in self.fields if n == name), "")


@dataclass
class Picture:
    """A picture in the report's folder that the page shows or leads to."""

    number: int
    path: Path
    # As the page names it.
    href: str
    # Where in the page what is said of it goes: after the link to it, or
    # after the picture itself.
    at: int
    # A link leads to it; it is not only shown.
    linked: bool
    size: Tuple[int, int] = (0, 0)
    # What OCR read, a paragraph at a time, and where in the picture.
    paragraphs: List[Tuple[str, OcrBox]] = field(default_factory=list)
    read: bool = False
    # Why it could not be read, where it could not.
    problem: str = ""


@dataclass
class _Tag:
    """A tag that holds an address, to write again with the address changed."""

    start: int
    end: int
    name: str
    attrs: List[Tuple[str, Optional[str]]]
    closed: bool


@dataclass
class Page:
    """A web page as it was read."""

    source: Path
    sha256: str
    # The page as written.
    text: str
    lines: List[Line] = field(default_factory=list)
    conversations: List[Conversation] = field(default_factory=list)
    pictures: List[Picture] = field(default_factory=list)
    # Where what is said of the whole page goes: the start of its body.
    top: int = 0
    # The address the page says its own are relative to, if it says.
    base: str = ""
    tags: List[_Tag] = field(default_factory=list)
    styles: List[Tuple[int, int]] = field(default_factory=list)
    # The Tesseract languages its pictures were read with.
    ocr: Optional[str] = None
    # The pieces of the page the copy is written without: the Source Info
    # blocks of this many messages, and the files named in this many boxes.
    cuts: List[Tuple[int, int]] = field(default_factory=list)
    sources_left_out: int = 0
    source_files_left_out: int = 0

    def left_out_note(self) -> str:
        """What was left out, in words, or "" where nothing was."""
        parts = []
        if self.sources_left_out:
            parts.append(f"the Source Info block of {self.sources_left_out} message(s)")
        if self.source_files_left_out:
            parts.append(
                f"the Source file lines of {self.source_files_left_out} conversation(s)"
            )
        return " and ".join(parts)

    def conversation_at(self, offset: int) -> int:
        """The number of the conversation ``offset`` is in; 0 before the first."""
        starts = [c.at for c in self.conversations]
        return bisect.bisect_right(starts, offset)

    def text_read(self) -> str:
        """The text of the page a passage to a line, then what its pictures say."""
        out = [line.text for line in self.lines if not line.left_out]
        for picture in self.pictures:
            if picture.paragraphs:
                out += ["", f"[Picture {picture.number}: {picture.href}]"]
                out += [text for text, _ in picture.paragraphs]
        return "\n".join(out)


@dataclass
class Marked:
    """A foreign passage, its number in the page, and its translation."""

    number: int
    piece: Piece
    conversation: int = 0
    # The passage of the page it is, or the picture it was read from and
    # which of the picture's paragraphs.
    line: Optional[int] = None
    picture: Optional[int] = None
    paragraph: int = 0


@dataclass
class Translated:
    """A web page after its foreign passages were found and translated."""

    page: Page
    marked: List[Marked] = field(default_factory=list)
    names: Dict[str, str] = field(default_factory=dict)
    produced: datetime.datetime = field(
        default_factory=lambda: datetime.datetime.now().astimezone()
    )
    software: List[Tuple[str, str]] = field(default_factory=list)

    def name(self, code: Optional[str]) -> str:
        return self.names.get(code or "", code or "")

    def language_of(self, mark: Marked) -> str:
        code = mark.piece.missing or mark.piece.language
        return self.name(code) + (" (no language pack)" if mark.piece.missing else "")

    def in_conversation(self, number: int) -> List[Marked]:
        return [m for m in self.marked if m.conversation == number]

    def in_picture(self, number: int) -> List[Marked]:
        return [m for m in self.marked if m.picture == number]

    def tally(self, marks: Optional[Iterable[Marked]] = None) -> Dict[str, int]:
        """Language name -> passages in it, in the order first met."""
        out: Dict[str, int] = {}
        for mark in self.marked if marks is None else marks:
            name = self.language_of(mark)
            out[name] = out.get(name, 0) + 1
        return out

    def pictures_note(self) -> str:
        """One sentence on the pictures of the page, or ""."""
        pictures = self.page.pictures
        if not pictures:
            return ""
        read = [p for p in pictures if p.read]
        with_text = {m.picture for m in self.marked if m.picture is not None}
        failed = sum(1 for p in pictures if p.problem)
        text = (
            f" Pictures: {len(pictures)} in the report's folder, {len(read)} read, "
            f"{len(with_text)} with foreign-language text."
        )
        if failed:
            text += f" {failed} could not be read."
        unread = len(pictures) - len(read) - failed
        if unread:
            text += f" {unread} small one(s) the page shows were not read."
        return text

    def summary(self) -> str:
        """One or two sentences for a status line."""
        if not self.marked:
            return "Found no foreign-language text to translate." + self.pictures_note()
        done = [m for m in self.marked if not m.piece.missing]
        missing = [m for m in self.marked if m.piece.missing]
        text = f"{len(self.marked)} foreign-language passage(s)"
        if self.page.conversations:
            holding = {m.conversation for m in self.marked if m.conversation}
            text += (
                f" in {len(holding)} of {len(self.page.conversations)} conversation(s)"
            )
        text += "."
        if done:
            parts = [f"{n} of {lang}" for lang, n in self.tally(done).items()]
            text += f" Translated {', '.join(parts)}."
        if missing:
            names = sorted({self.name(m.piece.missing) for m in missing})
            text += f" No language pack for {', '.join(names)}: marked, not translated."
        return text + self.pictures_note()


# -- Reading the page ------------------------------------------------------------


def _relative(address: str) -> bool:
    """Whether ``address`` is relative to the page it is in."""
    address = address.strip()
    return (
        bool(address)
        and not address.startswith(("#", "/", "\\", "?"))
        and not _SCHEME.match(address)
    )


@dataclass
class _Box:
    """Where a conversation's box was found, while the page is being read."""

    at: int
    first: int
    named: int
    last: int
    table: Optional[int]
    open: bool = True


@dataclass
class _Mention:
    """A picture or a link in the page: what it names, and where it ends."""

    href: str
    after: int
    linked: bool
    # For a picture shown inside a link: what the link leads to.
    within: Optional[str] = None


class _Reader(HTMLParser):
    """Reads a page into passages, and notes where each thing in it is."""

    def __init__(self, source: str) -> None:
        super().__init__(convert_charrefs=True)
        self._source = source
        self._starts = [0] + [m.end() for m in re.finditer("\n", source)]
        self.lines: List[Line] = []
        self.boxes: List[_Box] = []
        self.tags: List[_Tag] = []
        self.styles: List[Tuple[int, int]] = []
        self.mentions: List[_Mention] = []
        self.base = ""
        self.body: Optional[int] = None
        self.before_body = 0
        self._unseen = 0
        self._in_style = False
        self._parts: List[str] = []
        self._line_start: Optional[int] = None
        self._line_end = 0
        self._run = False
        # Each table that is open: where it starts, and the passages before it.
        self._tables: List[Tuple[int, int]] = []
        self._links: List[Optional[str]] = []
        # Where each thing with a start and an end tag starts and ends, in the
        # order they end; each run of text; each line break. Numbers only: a
        # report of many thousands of messages has millions of them.
        self.opens = array("q")
        self.closes = array("q")
        self.run_starts = array("q")
        self.run_ends = array("q")
        self.break_starts = array("q")
        self.break_ends = array("q")
        self._open: List[Tuple[str, int]] = []
        self._run_start = 0

    def _here(self) -> int:
        line, column = self.getpos()
        return self._starts[line - 1] + column

    def _after_tag(self, start: int) -> int:
        end = self._source.find(">", start)
        return len(self._source) if end < 0 else end + 1

    def _event(self, at: int) -> None:
        """Something other than text starts at ``at``: the text before it ends."""
        if self._run:
            self._line_end = at
            self._run = False
            self.run_starts.append(self._run_start)
            self.run_ends.append(at)

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        start = self._here()
        raw = self.get_starttag_text() or ""
        end = start + len(raw)
        self._event(start)
        if tag == "body":
            # A page that never closes its head still has a body to read.
            self._unseen = 0
            if self.body is None:
                self.body = end
        elif tag == "html":
            self.before_body = end
        if tag in _UNSEEN:
            self._unseen += 1
        if tag in _BLOCKS:
            self._end_line()
        if tag == "br":
            self.break_starts.append(start)
            self.break_ends.append(end)
        elif tag not in _VOID:
            self._open.append((tag, start))
        if tag == "table":
            self._tables.append((start, len(self.lines)))
        elif tag == "style":
            self._in_style = True
        values = dict(attrs)
        if tag == "base" and values.get("href"):
            self.base = values["href"] or ""
            self.tags.append(_Tag(start, end, tag, attrs, raw.endswith("/>")))
        elif any(
            (name in _ADDRESSES and value and _relative(value))
            or (name == "style" and value and "url(" in value.lower())
            for name, value in attrs
        ):
            self.tags.append(_Tag(start, end, tag, attrs, raw.endswith("/>")))
        if tag == "a":
            if self._links:
                self._close_link(start)
            self._links.append(values.get("href"))
        elif tag == "img" and values.get("src") and not self._unseen:
            within = self._links[-1] if self._links else None
            self.mentions.append(_Mention(values["src"] or "", end, False, within))

    def _close_link(self, after: int) -> None:
        href = self._links.pop()
        if href and not self._unseen:
            self.mentions.append(_Mention(href, after, True))

    def handle_endtag(self, tag: str) -> None:
        start = self._here()
        end = self._after_tag(start)
        self._event(start)
        if tag in _UNSEEN and self._unseen:
            self._unseen -= 1
        if tag in _BLOCKS:
            self._end_line()
        for depth in range(len(self._open) - 1, -1, -1):
            if self._open[depth][0] == tag:
                # What was left open inside it ends with it, wherever that is.
                self.opens.append(self._open[depth][1])
                self.closes.append(end)
                del self._open[depth:]
                break
        if tag == "table" and self._tables:
            table, _ = self._tables.pop()
            for box in self.boxes:
                if box.table == table:
                    box.open = False
        elif tag == "a" and self._links:
            self._close_link(end)
        elif tag == "style":
            self._in_style = False
        elif tag == "head":
            self.before_body = end

    def handle_data(self, data: str) -> None:
        start = self._here()
        if self._in_style:
            # As written: nothing in a style is a character reference.
            self.styles.append((start, start + len(data)))
            return
        if self._unseen:
            return
        self._parts.append(data)
        if data.strip():
            if self._line_start is None:
                self._line_start = start
            if not self._run:
                self._run_start = start
            self._run = True

    def handle_comment(self, data: str) -> None:
        self._event(self._here())

    def handle_decl(self, decl: str) -> None:
        start = self._here()
        self._event(start)
        self.before_body = max(self.before_body, self._after_tag(start))

    def handle_pi(self, data: str) -> None:
        self._event(self._here())

    def unknown_decl(self, data: str) -> None:
        self._event(self._here())

    def close(self) -> None:
        super().close()
        self._event(len(self._source))
        self._end_line()

    def _end_line(self) -> None:
        text = " ".join("".join(self._parts).split())
        self._parts = []
        start, self._line_start = self._line_start, None
        if not text or start is None:
            return
        index = len(self.lines)
        self.lines.append(Line(text, start, self._line_end, names_who(text)))
        self._in_box(index)

    def _in_box(self, index: int) -> None:
        """Note the passage at ``index`` where it starts or continues a box."""
        line = self.lines[index]
        current = self.boxes[-1] if self.boxes else None
        if _MEMBERS.search(line.text):
            table = self._tables[-1] if self._tables else None
            if table is not None and all(b.table != table[0] for b in self.boxes):
                at, first = table
                self.boxes.append(_Box(at, first, index, index, at))
                return
            # No table of its own: its fields are the passages just before,
            # back to where the message before it ends.
            after = current.last if current is not None else -1
            first = at_line = index
            while at_line - 1 > after and index - at_line < _MOST_BOX_LINES:
                before = self.lines[at_line - 1]
                named = _FIELD.match(before.text)
                if before.who or (named and named.group(1) in _ENDS_MESSAGE):
                    break
                at_line -= 1
                if named:
                    first = at_line
            if current is not None:
                current.open = False
            self.boxes.append(_Box(self.lines[first].start, first, index, index, None))
        elif current is not None and current.open:
            if current.table is None and (
                line.who or index - current.named > _MOST_BOX_LINES
            ):
                current.open = False
            else:
                current.last = index


def _conversation(number: int, box: _Box, lines: Sequence[Line]) -> Conversation:
    """What the box of a conversation says: its fields, and its members."""
    out = Conversation(number, box.at)
    members = False
    for index in range(box.first, box.last + 1):
        text = lines[index].text
        named = _FIELD.match(text)
        if index == box.named:
            members = True
            rest = _MEMBERS.split(text, maxsplit=1)[-1].strip()
            if rest:
                out.members.append(rest)
        elif named:
            members = False
            out.fields.append((named.group(1), named.group(2).strip()))
        elif members:
            out.members.append(text)
        elif out.fields:
            # A value that runs over several lines: the files of a source.
            name, value = out.fields[-1]
            out.fields[-1] = (name, f"{value}\n{text}".strip())
    if members and not out.members:
        # The box ended with its members named nowhere in it: a report can
        # put "Participants:" in one table and the members in the next.
        # They run on to the next field of the box or the first message.
        for index in range(box.last + 1, len(lines)):
            line = lines[index]
            if (
                line.who
                or index - box.named > _MOST_MEMBER_LINES
                or _FIELD.match(line.text)
                or _MEMBERS.search(line.text)
            ):
                break
            out.members.append(line.text)
    return out


def _is_picture(path: Path) -> bool:
    try:
        with open(path, "rb") as handle:
            start = handle.read(16)
    except OSError:
        return False
    return start.startswith(_SIGNATURES) or (
        start[:4] == b"RIFF" and start[8:12] == b"WEBP"
    )


def _in_folder(
    href: str, folder: Path, base: str, within: Optional[Path] = None
) -> Optional[Path]:
    """The file that ``href`` names in a page of ``folder``, if it is one
    that may be opened.

    Nothing outside the report's folder is opened, whatever the page says.
    ``within`` is that folder where it is not the page's own: a page put
    together from the reports of a folder leads back into that folder.
    """
    href = urljoin(base, href) if base else href
    if not _relative(href):
        return None
    name = unquote(href.split("#", 1)[0].split("?", 1)[0]).replace("\\", "/")
    if not name:
        return None
    try:
        target = (folder / name).resolve()
    except (OSError, ValueError):
        return None
    bound = folder if within is None else within
    if bound not in target.parents or not target.is_file():
        return None
    return target


def _root(text: str) -> Optional[str]:
    """The first folder of the path ``text`` is, if it is a path."""
    found = None if "://" in text else _PATH.match(text)
    return found.group(1) if found else None


def _names_a_file(text: str, roots: Set[str], held: bool) -> bool:
    """Whether a passage after the words "Source Info:" is one of its files.

    ``held`` is for a passage the page keeps in one piece with those words:
    any path will do there. One that only follows them has to start as the
    files of this extraction do, so that a message which happens to hold a
    slash is never taken for one.
    """
    root = _root(text)
    if root is None:
        return held and bool(_PLACE_ALONE.match(text))
    return held or root in roots


def _leave_out_sources(page: Page, reader: _Reader) -> None:
    """Mark each message's Source Info block, and what of the page it is.

    A block is the passage "Source Info:" and the files named after it, or,
    in the box of a conversation, "Source file:" and its files. What is cut
    is each piece of the page that holds nothing else (a table of its own, a
    row, a paragraph) and, where the block shares its piece with something
    that stays, only its words and the line breaks that end them. A block
    this cannot be sure of is left as it is.
    """
    lines, source = page.lines, page.text
    roots = {
        _root(_LABEL.sub("", line.text)) or ""
        for line in lines
        if _PLACE.search(line.text)
    } - {""}
    firsts = [box.first for box in reader.boxes]

    def boxed(index: int) -> int:
        """The box the passage at ``index`` is in, counted from 1; 0 for none."""
        at = bisect.bisect_right(firsts, index) - 1
        return at + 1 if at >= 0 and index <= reader.boxes[at].last else 0

    opens, closes = reader.opens, reader.closes
    cuts: List[Tuple[int, int]] = []
    first = -1
    while first + 1 < len(lines):
        first += 1
        named = _SOURCE.match(lines[first].text)
        # Under a message it is "Source Info"; in a box it is "Source file".
        box = boxed(first)
        if named is None or (named.group(1).lower() == "file") != bool(box):
            continue
        rest = named.group(2).strip()
        if rest and not _names_a_file(rest, roots, True):
            continue
        # As far as the passages that follow could be its files at all: not
        # past the box it is in, nor into one, nor to the next thing named.
        far = first
        while (
            far + 1 < len(lines)
            and not lines[far + 1].who
            and boxed(far + 1) == box
            and not _LABEL.match(lines[far + 1].text)
            and _names_a_file(lines[far + 1].text, roots, True)
        ):
            far += 1
        floor = lines[first - 1].end if first else 0
        limit = lines[far + 1].start if far + 1 < len(lines) else len(source)
        # The largest piece of the page that starts with the words and holds
        # only such passages: all of it is the block.
        held_to = lines[first].end
        at = bisect.bisect_left(closes, held_to)
        while at < len(closes) and closes[at] <= limit:
            if floor <= opens[at] <= lines[first].start:
                held_to = closes[at]
            at += 1
        last = first
        while last < far and (
            lines[last + 1].end <= held_to
            or _names_a_file(lines[last + 1].text, roots, False)
        ):
            last += 1
        if last == first and not rest:
            continue
        # Every piece that holds passages of the block whole, and no other.
        limit = lines[last + 1].start if last + 1 < len(lines) else len(source)
        whole: List[Tuple[int, int]] = []
        at = bisect.bisect_left(closes, lines[first].end)
        while at < len(closes) and closes[at] <= limit:
            start, end = opens[at], closes[at]
            at += 1
            inside = [
                line
                for line in lines[first : last + 1]
                if line.end > start and line.start < end
            ]
            if (
                start < floor
                or not inside
                or inside[0].start < start
                or inside[-1].end > end
            ):
                continue
            while whole and whole[-1][0] >= start:
                whole.pop()
            whole.append((start, end))

        def cut(at: int) -> bool:
            return any(start <= at < end for start, end in whole)

        for index in range(first, last + 1):
            line = lines[index]
            line.left_out = True
            if not cut(line.start):
                run = bisect.bisect_left(reader.run_starts, line.start)
                while run < len(reader.run_starts) and (
                    reader.run_starts[run] < line.end
                ):
                    cuts.append((reader.run_starts[run], reader.run_ends[run]))
                    run += 1
            # The break that ended the line would leave an empty line.
            after = lines[index + 1].start if index + 1 < len(lines) else len(source)
            br = bisect.bisect_left(reader.break_starts, line.end)
            if br < len(reader.break_starts):
                at = reader.break_starts[br]
                if at < after and not cut(at) and _INLINE.match(source[line.end : at]):
                    cuts.append((at, reader.break_ends[br]))
        cuts += whole
        if box:
            page.source_files_left_out += 1
        else:
            page.sources_left_out += 1
        first = last
    page.cuts = sorted(cuts)
    if page.source_files_left_out:
        for conversation in page.conversations:
            conversation.fields = [
                (name, value)
                for name, value in conversation.fields
                if name.lower() != _SOURCE_FIELD
            ]


def read(
    path: PathLike,
    *,
    without_sources: bool = False,
    pictures_in: Optional[PathLike] = None,
) -> Page:
    """Read the web page at ``path``: its passages, conversations and pictures.

    With ``without_sources``, the Source Info block under each message is
    marked to be left out of everything written from the page.

    Pictures are opened only inside the page's own folder. ``pictures_in``
    names another folder to keep to instead, for a page that was put
    together from the reports of that folder (:mod:`litmus.combined`) and
    is kept beside it. It is for whoever made the page to say, never the
    page.
    """
    source = Path(path)
    text = decoded(source.read_bytes())
    reader = _Reader(text)
    reader.feed(text)
    reader.close()
    page = Page(
        source=source,
        sha256=sha256_of(source),
        text=text,
        lines=reader.lines,
        top=reader.body if reader.body is not None else reader.before_body,
        base=reader.base if _relative(reader.base) else "",
        tags=reader.tags,
        styles=reader.styles,
    )
    if len(reader.boxes) >= _FEWEST:
        page.conversations = [
            _conversation(number, box, reader.lines)
            for number, box in enumerate(reader.boxes, 1)
        ]
    folder = source.parent.resolve()
    bound = Path(pictures_in).resolve() if pictures_in is not None else None
    found: Dict[Path, Picture] = {}
    for mention in reader.mentions:
        target = _in_folder(mention.href, folder, page.base, bound)
        if target is None:
            continue
        if mention.within:
            # A thumbnail of the picture its link leads to: that one is read.
            whole = _in_folder(mention.within, folder, page.base, bound)
            if whole is not None and whole != target and _is_picture(whole):
                continue
        picture = found.get(target)
        if picture is None:
            if not _is_picture(target):
                continue
            picture = Picture(
                len(found) + 1, target, mention.href, mention.after, mention.linked
            )
            found[target] = picture
        elif mention.linked and not picture.linked:
            # Under the link to it, rather than inside one.
            picture.at, picture.linked = mention.after, True
    page.pictures = list(found.values())
    if without_sources:
        _leave_out_sources(page, reader)
    return page


def read_pictures(
    page: Page,
    *,
    lang: Optional[str] = None,
    small: bool = False,
    progress: Optional[ProgressCallback] = None,
    cancelled: Optional[CancelCallback] = None,
) -> None:
    """Read with OCR the pictures of ``page`` that can hold text.

    A picture a link leads to is read at the size of its file, which is the
    picture itself and not the thumbnail of it the page shows. One the page
    only shows is read when it is large, or, with ``small``, whatever its
    size. ``lang`` is a Tesseract language to read alongside English, or
    None to find each picture's script.
    """
    from PIL import Image, ImageOps

    from . import ocr

    found: List[str] = []
    used: List[str] = []
    for done, picture in enumerate(page.pictures, 1):
        if cancelled is not None and cancelled():
            raise CancelledError("Cancelled.")
        try:
            with Image.open(picture.path) as opened:
                # As a browser shows it: turned the way its camera says.
                image = ImageOps.exif_transpose(opened) or opened
                picture.size = image.size
                side = min(image.size)
                if side < _TINY_PICTURE or not (
                    small or picture.linked or side >= _LARGE_PICTURE
                ):
                    continue
                if progress is not None:
                    progress(f"Reading picture {done} of {len(page.pictures)}…")
                # Twice: a picture of a screen has pale print, and print
                # on coloured buttons, that one reading does not find.
                chosen, picture.paragraphs = ocr.ocr_paragraphs(
                    image,
                    lang,
                    found,
                    min_confidence=_PICTURE_MIN_CONFIDENCE,
                    thorough=True,
                )
                picture.read = True
                used += [code for code in chosen.split("+") if code not in used]
        except CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - one picture, not the report
            picture.problem = f"{type(exc).__name__}: {exc}"[:200]
    page.ocr = "+".join(used) or None


# -- Translating -----------------------------------------------------------------


def translate(
    page: Page,
    *,
    forced: Optional[str],
    installed: Set[str],
    names: Optional[Dict[str, str]] = None,
    detect: Optional[Callable[..., Sequence[Tuple[str, float]]]] = (
        detect_language_scores
    ),
    on_progress: Optional[DocumentProgress] = None,
    cancelled: Optional[CancelCallback] = None,
    translator_for: Optional[Callable[[str], object]] = None,
) -> Translated:
    """Translate the foreign passages of ``page`` and number them down it.

    A line that only says who a message is from or to is left as it is. What
    a picture says is numbered where the picture is.
    """
    # (where in the page, passage of the page, picture and its paragraph)
    items: List[Tuple[int, str, Optional[int], Optional[int], int]] = [
        (line.end, line.text, index, None, 0)
        for index, line in enumerate(page.lines)
        if not line.who and not line.left_out
    ]
    for picture in page.pictures:
        items += [
            (picture.at, text, None, picture.number, index)
            for index, (text, _) in enumerate(picture.paragraphs)
        ]
    items.sort(key=lambda item: item[0])
    document = translate_document(
        [Section(paragraphs=[item[1] for item in items])],
        forced=forced,
        installed=installed,
        names=names,
        detect=detect,
        on_progress=on_progress,
        cancelled=cancelled,
        translator_for=translator_for,
    )
    pieces = document.sections[0].paragraphs if document.sections else []
    out = Translated(page, names=dict(document.names))
    for (at, _, line, shown_in, paragraph), piece in zip(items, pieces):
        if piece.translated or piece.missing:
            out.marked.append(
                Marked(
                    len(out.marked) + 1,
                    piece,
                    page.conversation_at(at),
                    line,
                    shown_in,
                    paragraph,
                )
            )
    codes = sorted({p.language for p in pieces if p.language})
    out.software = software_used(codes, any(p.read for p in page.pictures))
    return out


# -- What is said of it ----------------------------------------------------------


def header_lines(translated: Translated) -> List[str]:
    """What the page was, what was found, and what made the translation."""
    page = translated.page
    lines = [f"File: {page.source.name}", f"SHA-256: {page.sha256}"]
    lines.append(f"Passages read: {len(page.lines)}")
    if page.conversations:
        lines.append(f"Conversations: {len(page.conversations)}")
    if page.left_out_note():
        lines.append(
            f"Left out: {page.left_out_note()} (the files of the extraction "
            "each was read from; the report itself has them)"
        )
    done = [m for m in translated.marked if not m.piece.missing]
    missing = [m for m in translated.marked if m.piece.missing]
    for name, count in translated.tally(done).items():
        lines.append(f"Translated from {name}: {count} passage(s)")
    for name, count in translated.tally(missing).items():
        lines.append(f"Not translated, {name}: {count} passage(s)")
    if not translated.marked:
        lines.append("No foreign-language text was found.")
    note = translated.pictures_note().strip()
    if note:
        lines.append(note)
    if page.ocr:
        lines.append(f"Pictures read with OCR in: {page.ocr}")
    lines.append(
        f"Produced: {translated.produced.strftime('%Y-%m-%d %H:%M %Z').strip()}"
    )
    lines += [f"{what}: {version}" for what, version in translated.software]
    return lines


def _where(translated: Translated, mark: Marked) -> str:
    """Where a passage is, in words: its conversation, and its picture."""
    parts = []
    if translated.page.conversations:
        parts.append(
            f"Conversation {mark.conversation}"
            if mark.conversation
            else "Before the first conversation"
        )
    if mark.picture is not None:
        picture = translated.page.pictures[mark.picture - 1]
        parts.append(f"picture {picture.number} ({picture.href})")
    return ", ".join(parts)


def _found_in(translated: Translated, marks: Sequence[Marked]) -> str:
    if not marks:
        return "no foreign-language text"
    tally = ", ".join(
        f"{name} {count}" for name, count in translated.tally(marks).items()
    )
    return f"{len(marks)} passage(s): {tally}"


def render_text(translated: Translated) -> str:
    """Every marked passage with its translation, down the page."""
    lines = ["Machine translation for language triage", "", NOTICE, "", LIMITS, ""]
    lines += header_lines(translated)
    conversations = translated.page.conversations
    if conversations:
        lines += ["", "The conversations:"]
        for c in conversations:
            found = _found_in(translated, translated.in_conversation(c.number))
            lines.append(f"  {c.label}: {c.title} - {found}")
    by_number = {c.number: c for c in conversations}
    current: Optional[int] = None
    for mark in translated.marked:
        lines.append("")
        if conversations and mark.conversation != current:
            current = mark.conversation
            held = by_number.get(current)
            name = (
                f"{held.label}: {held.title}"
                if held
                else "Before the first conversation"
            )
            lines += [f"════ {name} ════", ""]
        where = ""
        if mark.picture is not None:
            picture = translated.page.pictures[mark.picture - 1]
            where = f", in picture {picture.number} ({picture.href})"
        if mark.piece.missing:
            lines.append(
                f"[{mark.number}] {translated.name(mark.piece.missing)}: not "
                f"translated (no language pack){where}"
            )
            lines.append(f"    Original: {mark.piece.original}")
            continue
        lines.append(f"[{mark.number}] {translated.name(mark.piece.language)}{where}")
        lines.append(f"    Original: {mark.piece.original}")
        lines.append(f"    English:  {mark.piece.text}")
    return "\n".join(lines).rstrip() + "\n"


def table_rows(
    translated: Translated,
) -> Iterable[Tuple[str, int, str, str, Optional[str]]]:
    """Each marked passage as a row: where, number, language, original, English."""
    for mark in translated.marked:
        yield (
            _where(translated, mark),
            mark.number,
            translated.language_of(mark),
            mark.piece.original,
            None if mark.piece.missing else mark.piece.text,
        )


def list_rows(translated: Translated, copy: str) -> Tuple[List[str], List[List[Cell]]]:
    """The list of conversations as a table: its headings and a row for each.

    ``copy`` is the name of the translated page, which each row leads to.
    """
    conversations = translated.page.conversations
    extra: List[str] = []
    for conversation in conversations:
        for name, _ in conversation.fields:
            if name not in extra:
                extra.append(name)
    extra = extra[:_MOST_FIELDS]
    header = ["No.", "Participants", *extra]
    header += ["Foreign passages", "Not translated", "Languages", "In the translation"]
    rows: List[List[Cell]] = []
    for conversation in conversations:
        marks = translated.in_conversation(conversation.number)
        row: List[Cell] = [conversation.number, ", ".join(conversation.members)]
        row += [conversation.value(name) or None for name in extra]
        row += [
            len(marks),
            sum(1 for m in marks if m.piece.missing) or None,
            ", ".join(f"{n} {c}" for n, c in translated.tally(marks).items()),
            f"{copy}#litmus-c{conversation.number}",
        ]
        rows.append(row)
    return header, rows


def write_list(translated: Translated, path: PathLike, copy: str) -> Path:
    """Write the list of conversations as an Excel workbook at ``path``."""
    header, rows = list_rows(translated, copy)
    widths = [7.0, 60.0] + [26.0] * (len(header) - 6) + [10.0, 10.0, 28.0, 40.0]
    return write_sheet(path, "Conversations", header, rows, widths)


# -- Writing the copy ------------------------------------------------------------

_STYLE = """
.litmus-top{all:initial;display:block;font:14px/1.45 "Segoe UI",Arial,sans-serif;
color:#1b1b1b;background:#f4f7f2;border:1px solid #9db58f;border-left:6px solid #3f8f2f;
padding:12px 16px;margin:8px 8px 18px 8px}
.litmus-top div{all:initial;display:block;font:inherit;color:inherit;margin:0 0 8px 0}
.litmus-top summary{cursor:pointer;font-weight:600;margin:0 0 6px 0}
.litmus-top .litmus-title{font-size:18px;font-weight:600}
.litmus-top .litmus-notice{font-weight:600}
.litmus-top .litmus-small{font-size:12.5px;color:#444}
.litmus-top table{all:initial;display:table;border-collapse:collapse;font:inherit;
color:inherit;margin:6px 0 4px 0}
.litmus-top tr{all:initial;display:table-row;font:inherit;color:inherit}
.litmus-top td,.litmus-top th{all:initial;display:table-cell;font:inherit;
font-size:13px;color:inherit;text-align:left;vertical-align:top;padding:3px 10px;
border:1px solid #c5d3bd;background:#fff}
.litmus-top th{font-weight:600;background:#e6efe0}
.litmus-top a,.litmus-bar a,.litmus-en a{all:initial;font:inherit;color:#0b5cad;
text-decoration:underline;cursor:pointer}
.litmus-up{all:initial;position:fixed;right:14px;bottom:14px;z-index:99999;
font:13px "Segoe UI",Arial,sans-serif;color:#fff !important;background:#3f8f2f;
padding:7px 12px;border-radius:4px;cursor:pointer;text-decoration:none !important}
.litmus-bar{all:initial;display:block;font:13px/1.4 "Segoe UI",Arial,sans-serif;
color:#1b1b1b;background:#e6efe0;border-left:6px solid #3f8f2f;padding:6px 12px;
margin:22px 0 4px 0}
.litmus-en{all:initial;display:inline-block;box-sizing:border-box;max-width:100%;
font:13.5px/1.4 "Segoe UI",Arial,sans-serif;color:#10240f;background:#eaf6e3;
border-left:3px solid #3f8f2f;border-radius:2px;padding:2px 8px;margin:3px 0;
white-space:normal;text-align:left;direction:ltr;word-break:break-word}
.litmus-en.litmus-missing{color:#7a1010;background:#fbe9e7;border-left-color:#c62828}
.litmus-n{all:initial;font:inherit;font-weight:700;color:inherit;margin-right:6px}
.litmus-en.litmus-none{color:#444;background:#f1f1f1;border-left-color:#9a9a9a;
font-size:12.5px}
.litmus-en:target,.litmus-bar:target{outline:3px solid #f0a000}
@media print{.litmus-up{display:none}}
"""

_PICTURE_STYLE = """
body{font:14px/1.45 "Segoe UI",Arial,sans-serif;color:#1b1b1b;margin:18px 22px}
h1{font-size:20px;margin:6px 0}
.notice{font-weight:600;background:#f4f7f2;border-left:6px solid #3f8f2f;padding:8px 12px}
.small{font-size:12.5px;color:#444;word-break:break-all}
.pair{display:flex;gap:22px;align-items:flex-start;flex-wrap:wrap}
.shot{flex:1 1 380px;max-width:60%}
.said{flex:1 1 320px}
.frame{position:relative;display:inline-block;line-height:0;border:1px solid #999}
.frame img{max-width:100%;height:auto}
.mark{position:absolute;box-sizing:border-box;border:2px solid #e08a00;
background:rgba(255,200,0,.18)}
.mark.missing{border-color:#c62828;background:rgba(198,40,40,.15)}
.mark span{position:absolute;left:-2px;top:-17px;font:700 12px/15px "Segoe UI",Arial,
sans-serif;color:#fff;background:#e08a00;padding:0 4px}
.mark.missing span{background:#c62828}
table{border-collapse:collapse;width:100%}
td,th{border:1px solid #c5c5c5;padding:5px 8px;text-align:left;vertical-align:top}
th{background:#e6efe0}
td.en{background:#eaf6e3}
td.none{background:#fbe9e7;color:#7a1010}
pre{white-space:pre-wrap;background:#f6f6f6;border:1px solid #ddd;padding:8px 10px}
"""


def _css(text: str, prefix: str, base: str) -> str:
    """``text`` (a style) with the relative addresses in it led back by ``prefix``."""

    def led(address: str) -> str:
        address = urljoin(base, address) if base else address
        return prefix + address if _relative(address) else address

    text = _CSS_URL.sub(
        lambda m: f"url({m.group(1)}{led(m.group(2))}{m.group(1)})", text
    )
    return _CSS_IMPORT.sub(
        lambda m: f"{m.group(1)}{m.group(2)}{led(m.group(3))}{m.group(2)}", text
    )


def _tag_text(tag: _Tag, prefix: str, base: str) -> str:
    """``tag`` written again, its relative addresses led back by ``prefix``."""
    if tag.name == "base":
        # What it said is now part of each address.
        return ""
    parts = [tag.name]
    for name, value in tag.attrs:
        if value is None:
            parts.append(name)
            continue
        if name in _ADDRESSES:
            joined = urljoin(base, value) if base and _relative(value) else value
            value = prefix + joined if _relative(joined) else joined
        elif name == "style":
            value = _css(value, prefix, base)
        parts.append(f'{name}="{html.escape(value, quote=True)}"')
    return "<" + " ".join(parts) + (" /" if tag.closed else "") + ">"


def _address(target: Path, start: Path) -> str:
    """The address of ``target`` as a page in the folder ``start`` writes it."""
    try:
        relative = os.path.relpath(target, start)
    except ValueError:
        # Another drive: there is no way there but the whole address.
        return target.resolve().as_uri()
    return quote(relative.replace(os.sep, "/"))


def _write_bytes(path: Path, data: bytes) -> None:
    """Write ``data`` at ``path``; it appears there only once it is whole."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(
        dir=str(path.parent), prefix=path.name, suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def _write_page(path: Path, text: str) -> None:
    # Marked as UTF-8 at its first bytes: that outranks whatever character
    # set the page itself names, which was true of the original only.
    _write_bytes(path, b"\xef\xbb\xbf" + text.encode("utf-8", errors="replace"))


def _english(translated: Translated, mark: Marked, shorten: int = 0) -> str:
    """The numbered English of a passage, as HTML."""
    if mark.piece.missing:
        text = (
            f"{translated.name(mark.piece.missing)}: not translated (no language pack)"
        )
    else:
        text = mark.piece.text
        if shorten and len(text) > shorten:
            text = text[:shorten].rstrip() + "…"
    return f'<span class="litmus-n">{mark.number}</span>{html.escape(text)}'


def _passage_html(translated: Translated, mark: Marked) -> str:
    kind = " litmus-missing" if mark.piece.missing else ""
    title = html.escape(
        f"{translated.language_of(mark)}: unreviewed machine translation", quote=True
    )
    return (
        f'<br class="litmus-br"><span class="litmus-en{kind}" '
        f'id="litmus-p{mark.number}" lang="en" title="{title}">'
        f"{_english(translated, mark)}</span>"
    )


def picture_page_name(picture: Picture) -> str:
    name = _NOT_IN_NAMES.sub("_", picture.path.name).strip(" .") or "picture"
    return f"{picture.number:04d} {name[:80]}.html"


def _nothing_note(picture: Picture, pages: str) -> str:
    """What goes under a picture that gave nothing to translate: why not."""
    link = ""
    if picture.problem:
        said = "could not be read."
    elif not picture.paragraphs:
        said = "no text was read from it."
    else:
        said = "the text read from it is not in another language."
        link = (
            f' <a href="{pages}/{quote(picture_page_name(picture))}">Open the '
            "picture with what was read</a>"
        )
    return (
        f'<br class="litmus-br"><span class="litmus-en litmus-none" '
        f'id="litmus-pic{picture.number}" lang="en" title="Read with OCR, '
        f'which can miss text and misread it">'
        f'<span class="litmus-n">Picture {picture.number}</span>{said}{link}</span>'
    )


def _picture_note(translated: Translated, picture: Picture, pages: str) -> str:
    """What goes under a picture in the report: what it says, and a way to it."""
    marks = translated.in_picture(picture.number)
    left = _SHOWN_OF_PICTURE
    said = []
    for mark in marks:
        if left <= 0:
            said.append("…")
            break
        said.append(_english(translated, mark, left))
        left -= len(mark.piece.text)
    link = f"{pages}/{quote(picture_page_name(picture))}"
    return (
        f'<br class="litmus-br"><span class="litmus-en" '
        f'id="litmus-pic{picture.number}" lang="en" title="Text read from the '
        f'picture with OCR: unreviewed machine translation">'
        f'<span class="litmus-n">Picture {picture.number}</span>'
        f"{' '.join(said)} "
        f'<a href="{link}">Open the picture with its translation</a></span>'
    )


def _bar(translated: Translated, conversation: Conversation) -> str:
    """The line above a conversation: which it is, and the way to the others."""
    count = len(translated.page.conversations)
    number = conversation.number
    who = conversation.title
    if len(who) > _LONGEST_IN_BAR:
        who = who[:_LONGEST_IN_BAR].rstrip() + "…"
    name = f"{conversation.label} of {count}" + (f": {who}" if who else "")
    parts = [f"<b>{html.escape(name)}</b>"]
    if number > 1:
        parts.append(f'<a href="#litmus-c{number - 1}">‹ Previous</a>')
    if number < count:
        parts.append(f'<a href="#litmus-c{number + 1}">Next ›</a>')
    parts.append('<a href="#litmus-top">List of conversations</a>')
    parts.append(html.escape(_found_in(translated, translated.in_conversation(number))))
    return (
        f'<span class="litmus-bar" id="litmus-c{number}">'
        f"{' &nbsp;·&nbsp; '.join(parts)}</span>"
    )


def _top(translated: Translated) -> str:
    """What the copy starts with: what it is, what was found, and the list."""
    page = translated.page
    facts = " &nbsp;·&nbsp; ".join(
        html.escape(line) for line in header_lines(translated)
    )
    out = [
        f"<style>{_STYLE}</style>",
        '<div class="litmus-top" id="litmus-top" lang="en">',
        f'<div class="litmus-title">LITMUS: machine translation of '
        f"{html.escape(page.source.name)}</div>",
        f'<div class="litmus-notice">{html.escape(NOTICE)}</div>',
        f'<div class="litmus-small">{html.escape(LIMITS)}</div>',
        '<div class="litmus-small">This is a copy of the report with the English '
        "added in a green box under each passage that is in another language. "
        "Each box has the number the passage has in the text listing and the "
        "Word table. A red box is a language this copy of LITMUS has no pack "
        "for. "
        + (
            "Left out of this copy are the files of the extraction each message "
            "and conversation was read from: the Source Info block under a "
            "message, and the Source file lines in a conversation's box. "
            if page.left_out_note()
            else ""
        )
        + "Nothing else of the report is changed, and the report itself is "
        "untouched.</div>",
        f'<div class="litmus-small">{facts}</div>',
    ]
    conversations = page.conversations
    if conversations:
        # "File" is what a page put together from text files has in each box.
        extra = [
            n
            for n in ("File", "Start Time", "Last Activity")
            if any(c.value(n) for c in conversations)
        ]
        opened = " open" if len(conversations) <= _OPEN_LIST else ""
        out.append(
            f"<details{opened}><summary>Conversations ({len(conversations)})</summary>"
            "<table><tr><th>No.</th><th>Conversation</th>"
            + "".join(f"<th>{html.escape(n)}</th>" for n in extra)
            + "<th>Foreign-language passages</th></tr>"
        )
        for c in conversations:
            found = _found_in(translated, translated.in_conversation(c.number))
            out.append(
                f'<tr><td>{c.number}</td><td><a href="#litmus-c{c.number}">'
                f"{html.escape(c.title or c.label)}</a></td>"
                + "".join(f"<td>{html.escape(c.value(n))}</td>" for n in extra)
                + f"<td>{html.escape(found)}</td></tr>"
            )
        out.append("</table></details>")
    out.append("</div>")
    if conversations:
        out.append('<a class="litmus-up" href="#litmus-top">↑ Conversations</a>')
    return "".join(out)


def _picture_page(
    translated: Translated, picture: Picture, folder: Path, back: str
) -> str:
    """A page for one picture: its passages marked on it, the English beside."""
    marks = translated.in_picture(picture.number)
    width, height = picture.size
    boxes = []
    rows = []
    for mark in marks:
        left, top, right, bottom = picture.paragraphs[mark.paragraph][1]
        kind = " missing" if mark.piece.missing else ""
        boxes.append(
            f'<div class="mark{kind}" style="left:{100 * left / width:.2f}%;'
            f"top:{100 * top / height:.2f}%;width:{100 * (right - left) / width:.2f}%;"
            f'height:{100 * (bottom - top) / height:.2f}%"><span>{mark.number}</span></div>'
        )
        english = (
            '<td class="none">Not translated: no language pack in this copy.</td>'
            if mark.piece.missing
            else f'<td class="en">{html.escape(mark.piece.text)}</td>'
        )
        rows.append(
            f"<tr><td>{mark.number}</td><td>{html.escape(translated.language_of(mark))}"
            f"</td><td>{html.escape(mark.piece.original)}</td>{english}</tr>"
        )
    name = html.escape(picture.path.name)
    everything = html.escape("\n\n".join(text for text, _ in picture.paragraphs))
    conversation = translated.page.conversation_at(picture.at)
    where = (
        f"Conversation {conversation}"
        if translated.page.conversations and conversation
        else ""
    )
    table = (
        "<table><tr><th>No.</th><th>Language</th><th>As read</th>"
        f"<th>English (machine translation)</th></tr>{''.join(rows)}</table>"
        if rows
        else "<p>Nothing read from this picture is in another language.</p>"
    )
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        f"<title>Picture {picture.number}: {name}</title>"
        f"<style>{_PICTURE_STYLE}</style></head><body>"
        f'<p><a href="{back}#litmus-pic{picture.number}">← Back to the report</a></p>'
        f"<h1>Picture {picture.number}: {name}</h1>"
        f'<p class="notice">{html.escape(NOTICE)}</p>'
        f'<p class="small">File: {html.escape(picture.href)} &nbsp;·&nbsp; SHA-256: '
        f"{sha256_of(picture.path)} &nbsp;·&nbsp; {width} × {height} pixels"
        + (f" &nbsp;·&nbsp; {html.escape(where)}" if where else "")
        + " &nbsp;·&nbsp; text read with OCR, which can misread</p>"
        '<div class="pair"><div class="shot"><div class="frame">'
        f'<img src="{_address(picture.path, folder)}" alt="">{"".join(boxes)}'
        f'</div></div><div class="said">{table}'
        "<h2>Everything read from this picture</h2>"
        f"<pre>{everything}</pre></div></div></body></html>\n"
    )


def _assembled(
    source: str, replaced: Sequence[Tuple[int, int, str]], added: Dict[int, List[str]]
) -> str:
    """``source`` with each of ``replaced`` in place and ``added`` put in."""
    spans = {start: (end, text) for start, end, text in replaced}
    out: List[str] = []
    at = 0
    for point in sorted(set(spans) | set(added)):
        if point < at:
            # Inside a tag that was written again: after it, then.
            out.extend(added.get(point, ()))
            continue
        out.append(source[at:point])
        at = point
        out.extend(added.get(point, ()))
        if point in spans:
            end, text = spans[point]
            out.append(text)
            at = end
    out.append(source[at:])
    return "".join(out)


PICTURES_FOLDER = "pictures"


def write(
    translated: Translated,
    out: PathLike,
    *,
    progress: Optional[ProgressCallback] = None,
    cancelled: Optional[CancelCallback] = None,
) -> List[Path]:
    """Write the translated copy of the page at ``out``, and its picture pages.

    Each picture text was read from has a page, in a folder ``pictures``
    beside the copy. Returns everything written, the copy first.
    """
    page = translated.page
    target = Path(out)
    folder = target.parent
    folder.mkdir(parents=True, exist_ok=True)
    prefix = _address(page.source.parent, folder)
    prefix = "" if prefix == "." else prefix.rstrip("/") + "/"
    replaced = [(t.start, t.end, _tag_text(t, prefix, page.base)) for t in page.tags]
    replaced += [
        (start, end, _css(page.text[start:end], prefix, page.base))
        for start, end in page.styles
    ]
    # Last: a piece that is left out is not written again in part.
    replaced += [(start, end, "") for start, end in page.cuts]
    added: Dict[int, List[str]] = {page.top: [_top(translated)]}
    foreign = {m.picture for m in translated.marked if m.picture is not None}
    # A page for each picture the copy leads to: one with text to show.
    with_text = [
        p.number
        for p in page.pictures
        if p.paragraphs and (p.number in foreign or p.linked)
    ]
    for mark in translated.marked:
        if mark.line is not None:
            added.setdefault(page.lines[mark.line].end, []).append(
                _passage_html(translated, mark)
            )
    for picture in page.pictures:
        if picture.number in foreign:
            note = _picture_note(translated, picture, PICTURES_FOLDER)
        elif picture.linked and (picture.read or picture.problem):
            # A picture a message carried: what became of it is said.
            note = _nothing_note(picture, PICTURES_FOLDER)
        else:
            continue
        added.setdefault(picture.at, []).append(note)
    for conversation in page.conversations:
        added.setdefault(conversation.at, []).append(_bar(translated, conversation))
    if progress is not None:
        progress(f"Writing {target.name}…")
    _write_page(target, _assembled(page.text, replaced, added))
    written = [target]
    pictures = folder / PICTURES_FOLDER
    wanted = {picture_page_name(page.pictures[n - 1]) for n in with_text}
    if pictures.is_dir():
        # A page from an earlier run would pass for one of this run's.
        for old in pictures.iterdir():
            if re.match(r"^\d{4} .*\.html$", old.name) and old.name not in wanted:
                old.unlink(missing_ok=True)
    back = "../" + quote(target.name)
    for done, number in enumerate(with_text, 1):
        if cancelled is not None and cancelled():
            raise CancelledError("Cancelled.")
        picture = page.pictures[number - 1]
        if progress is not None and (done % 50 == 0 or done == len(with_text)):
            progress(f"Writing the picture pages: {done} of {len(with_text)}…")
        path = pictures / picture_page_name(picture)
        _write_page(path, _picture_page(translated, picture, pictures, back))
        written.append(path)
    return written
