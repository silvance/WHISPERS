"""The conversations of a chat export: where each one starts, and what is in it.

A forensic report prints the chats of a device one after another, and a long
one runs to thousands of pages. Each conversation starts with a box that
names its members (Cellebrite sets "Start Time", "Last Activity",
"Participants" and "Source" on a grey ground, whichever app the chat is
from); nothing else in the file says where one ends and the next begins.

Here a conversation starts at the passage that names its members, and
everything up to the next such passage belongs to it. The box is looked for
as a filled shape around that passage. It gives the conversation's other
fields as the report names them, and it is what the list of conversations at
the front of a side-by-side translation shows, as it is in the original.

What starts a conversation is decided in :func:`_names_members` alone. It is
written from the one layout described above: a report that names the members
of a conversation another way needs its wording added there.
"""

from __future__ import annotations

import bisect
import ctypes
import dataclasses
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Dict,
    List,
    Optional,
    Sequence,
    Set,
    Tuple,
    Union,
)

from .atomicio import write_text_atomic
from .documents import join_wrapped
from .passages import (
    Box,
    PageText,
    Passage,
    _on_page,
    _page_box,
    _page_chars,
    _Segment,
    _segments,
    _union,
    shown,
)
from .transcription import CancelCallback, CancelledError, ProgressCallback
from .xlsx import Cell, write_sheet

if TYPE_CHECKING:
    from .side_by_side import Marked, Triage

PathLike = Union[str, Path]

# How a report names the members of a conversation, where it starts.
_MEMBERS = re.compile(r"(?:^|(?<=\s))(?:Chat )?Participants\s*[:：]")
_MEMBERS_NAME = re.compile(r"^(?:Chat )?Participants$")
# A line of a box that starts a field: "Start Time: 3/2/2023 10:15:22 AM". A
# field's name is a few words; a sentence that happens to hold a colon is not.
_FIELD = re.compile(r"^([A-Z][A-Za-z#/]*(?: [A-Za-z#/]+){0,3})\s*[:：]\s*(.*)$")
_DIGITS = re.compile(r"\d+")
# A fill this light is the paper, not the ground of a box.
_WHITE = 250
# Pieces of one box (a row, a cell) are no further apart than this, in points.
_TOUCHING = 2.0
# Characters a file name cannot hold on Windows.
_NOT_IN_NAMES = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# The most fields of the boxes that get a column of their own in the list.
_MOST_FIELDS = 8
# Where a box does not give its members, they are looked for in the passages
# after the one that names them: no more than this many.
_MOST_MEMBER_PASSAGES = 12


@dataclass
class Conversation:
    """One conversation of an export: where it starts and what was found in it."""

    # 1, 2, 3 in the order of the file; 0 is what comes before the first.
    number: int
    # Its members, as the report writes them.
    title: str
    # The page it starts on (from 0) and how high on that page, as shown.
    page: int
    top: float
    # The box it starts with, as shown; None for what comes before the first.
    box: Optional[Box] = None
    # The lines of the box, by the name the report gives each.
    fields: Dict[str, str] = field(default_factory=dict)
    last_page: int = 0
    marked: List["Marked"] = field(default_factory=list)

    @property
    def label(self) -> str:
        if not self.number:
            return "Before the first conversation"
        return f"Conversation {self.number}"

    @property
    def untranslated(self) -> int:
        return sum(1 for m in self.marked if m.piece.missing)

    def languages(self, triage: "Triage") -> Dict[str, int]:
        """Language name -> how many of its passages are marked in this one."""
        return dict(
            Counter(
                triage.name(m.piece.missing or m.piece.language) for m in self.marked
            )
        )


def _names_members(text: str) -> bool:
    """Whether a passage is where a conversation starts: it names its members.

    The name is at the start of the passage, or the passage starts with
    another field of the same box ("Start Time: ... Participants: ..."). In
    the middle of something a person wrote it starts nothing.
    """
    match = _MEMBERS.search(text)
    if match is None:
        return False
    return match.start() == 0 or _FIELD.match(text) is not None


def find(
    pages: Sequence[PageText], source: Optional[PathLike] = None
) -> List[Conversation]:
    """The conversations in ``pages``, in order; none unless two or more start.

    With the PDF itself at ``source``, the box each starts with is found too.
    """
    starts = [p for page in pages for p in page.passages if _names_members(p.text)]
    if len(starts) < 2:
        return []
    boxes = _boxes(source, starts) if source is not None else {}
    if 2 * len(boxes) >= len(starts):
        # A report starts every conversation the same way. With most of them
        # in a box, a passage outside one is something a person wrote.
        starts = [p for p in starts if id(p) in boxes]
    found: List[Conversation] = []
    for passage in starts:
        box, fields = boxes.get(id(passage), (passage.box, {}))
        if found and found[-1].page == passage.page and found[-1].box == box:
            continue
        found.append(
            Conversation(
                number=len(found) + 1,
                title=_title(passage.text, fields) or _members_after(passage, pages),
                page=passage.page,
                top=box[3],
                box=box,
                fields=fields,
                last_page=passage.page,
            )
        )
    if len(found) < 2:
        return []
    _set_ends(found, pages)
    return found


def _title(text: str, fields: Dict[str, str]) -> str:
    """The members of a conversation as the report writes them."""
    for name, value in fields.items():
        if _MEMBERS_NAME.match(name) and value:
            return value
    match = _MEMBERS.search(text)
    return text[match.end() :].strip() if match else text


def _members_after(start: Passage, pages: Sequence[PageText]) -> str:
    """The members set out under the passage that names them, where the box
    did not give them.

    A report can write "Participants:" on a line of its own and each member
    under it, a picture beside each. Where the box is not found, or does not
    reach that far, the members are the passages that follow on the page, up
    to the next field of the box or the first message.
    """
    page = next((p for p in pages if p.index == start.page), None)
    if page is None:
        return ""
    after = False
    names: List[str] = []
    for passage in page.passages:
        if passage is start:
            after = True
            continue
        if not after:
            continue
        text = passage.text.strip()
        if (
            passage.who
            or _FIELD.match(text)
            or _MEMBERS.search(text)
            or len(names) >= _MOST_MEMBER_PASSAGES
        ):
            break
        if text:
            names.append(" ".join(text.split()))
    return ", ".join(names)


# -- The box a conversation starts with ------------------------------------------


def _boxes(
    source: PathLike, starts: Sequence[Passage]
) -> Dict[int, Tuple[Box, Dict[str, str]]]:
    """For each passage in a filled box: the box and its fields, by ``id``.

    Empty when the file cannot be looked at that way: the passages still say
    where each conversation starts.
    """
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return {}
    by_page: Dict[int, List[Passage]] = {}
    for passage in starts:
        by_page.setdefault(passage.page, []).append(passage)
    out: Dict[int, Tuple[Box, Dict[str, str]]] = {}
    try:
        pdf = pdfium.PdfDocument(str(source))
        try:
            for index, passages in by_page.items():
                page = pdf[index]
                try:
                    filled = _filled(page)
                    if not filled:
                        continue
                    limit = 0.6 * page.get_size()[1]
                    for passage in passages:
                        box = _box_around(filled, passage.box, limit)
                        if box is not None:
                            out[id(passage)] = (box, _fields(page, box))
                finally:
                    page.close()
        finally:
            pdf.close()
    except Exception:  # noqa: BLE001 - the conversations are found without their boxes
        return {}
    return out


def _filled(page) -> List[Tuple[Box, Tuple[int, int, int]]]:
    """The filled shapes on a page that could be the ground of a box."""
    import pypdfium2.raw as raw

    page_box, rotation = _page_box(page), page.get_rotation()
    width, height = page.get_size()
    out: List[Tuple[Box, Tuple[int, int, int]]] = []
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH], max_depth=4):
        fill, stroke = ctypes.c_int(), ctypes.c_int()
        red, green, blue, alpha = (ctypes.c_uint() for _ in range(4))
        if not raw.FPDFPath_GetDrawMode(
            obj.raw, ctypes.byref(fill), ctypes.byref(stroke)
        ):
            continue
        if not fill.value or not raw.FPDFPageObj_GetFillColor(
            obj.raw,
            ctypes.byref(red),
            ctypes.byref(green),
            ctypes.byref(blue),
            ctypes.byref(alpha),
        ):
            continue
        colour = (red.value, green.value, blue.value)
        if not alpha.value or min(colour) >= _WHITE:
            continue
        try:
            box = shown(_on_page(obj), page_box, rotation)
        except Exception:  # noqa: BLE001 - a shape pdfium cannot place
            continue
        across, up = box[2] - box[0], box[3] - box[1]
        if across < 40 or up < 8 or across * up > 0.5 * width * height:
            continue
        out.append((box, colour))
    return out


def _touch(a: Box, b: Box) -> bool:
    across = min(a[2], b[2]) - max(a[0], b[0])
    up = min(a[3], b[3]) - max(a[1], b[1])
    return (across > 0 and up >= -_TOUCHING) or (up > 0 and across >= -_TOUCHING)


def _box_around(
    filled: Sequence[Tuple[Box, Tuple[int, int, int]]], inner: Box, limit: float
) -> Optional[Box]:
    """The filled box around ``inner``, no more than ``limit`` high.

    A box drawn a row or a cell at a time is put together from the pieces of
    one colour that touch.
    """
    x, y = (inner[0] + inner[2]) / 2, (inner[1] + inner[3]) / 2
    around = [
        (box, colour)
        for box, colour in filled
        if box[0] <= x <= box[2] and box[1] <= y <= box[3]
    ]
    if not around:
        return None
    box, colour = min(
        around, key=lambda item: (item[0][2] - item[0][0]) * (item[0][3] - item[0][1])
    )
    grown = True
    while grown:
        grown = False
        for other, other_colour in filled:
            if other_colour != colour or not _touch(box, other):
                continue
            joined = _union(box, other)
            if joined != box and joined[3] - joined[1] <= limit:
                box, grown = joined, True
    return box


def _fields(page, box: Box) -> Dict[str, str]:
    """The lines of the box at ``box``: field name -> value, as written.

    A line that starts with a name and a colon starts a field; any other
    carries the one before it on.
    """
    inside = [
        (ch, place, size)
        for ch, place, size in _page_chars(page)
        if place is None
        or (
            box[0] <= (place[0] + place[2]) / 2 <= box[2]
            and box[1] <= (place[1] + place[3]) / 2 <= box[3]
        )
    ]
    fields: Dict[str, str] = {}
    name: Optional[str] = None
    for segment in _in_reading_order(_segments(inside)):
        match = _FIELD.match(segment.text)
        if match:
            name = match.group(1).strip()
            fields.setdefault(name, match.group(2).strip())
        elif name is not None:
            said = fields[name]
            fields[name] = join_wrapped(said, segment.text) if said else segment.text
    return fields


def _in_reading_order(segments: Sequence[_Segment]) -> List[_Segment]:
    """Segments row by row, top down, each row from the left."""
    rows: List[List[_Segment]] = []
    for segment in sorted(segments, key=lambda s: -s.box[3]):
        if rows and abs(rows[-1][0].box[3] - segment.box[3]) <= 0.5 * segment.size:
            rows[-1].append(segment)
        else:
            rows.append([segment])
    return [s for row in rows for s in sorted(row, key=lambda s: s.box[0])]


# -- Where each conversation ends ------------------------------------------------


def _place(passage: Passage) -> Tuple[str, int, int]:
    return (
        _DIGITS.sub("#", passage.text),
        round(passage.box[0] / 4),
        round(passage.box[3] / 4),
    )


def _furniture(pages: Sequence[PageText]) -> Set[Tuple[str, int, int]]:
    """What is printed in the same place on most pages: running heads, page numbers."""
    seen: Counter = Counter()
    for page in pages:
        seen.update({_place(passage) for passage in page.passages})
    need = max(3, len(pages) // 2)
    return {place for place, count in seen.items() if count >= need}


def _starts_before(conversation: Conversation, passage: Passage) -> bool:
    """Whether ``passage`` is in ``conversation`` or after it."""
    if passage.page != conversation.page:
        return passage.page > conversation.page
    return passage.box[3] <= conversation.top + 1


def _set_ends(found: Sequence[Conversation], pages: Sequence[PageText]) -> None:
    """Set the last page of each: where the last thing in it is printed.

    A running head above the box of the next conversation is not part of the
    one before: that one ended on the page before.
    """
    furniture = _furniture(pages)
    current = -1
    for page in pages:
        for passage in page.passages:
            while current + 1 < len(found) and _starts_before(
                found[current + 1], passage
            ):
                current += 1
            if current >= 0 and _place(passage) not in furniture:
                found[current].last_page = max(found[current].last_page, passage.page)


def assign(triage: "Triage", conversations: Sequence[Conversation]) -> None:
    """Give each marked passage of ``triage`` the conversation it is in.

    Marked passages before the first conversation (a report's cover, its
    contents) are gathered under number 0.
    """
    found = list(conversations)
    keys = [(c.page, -(c.top + 1)) for c in found]
    before = Conversation(0, "Before the first conversation", page=0, top=0.0)
    for conversation in found:
        conversation.marked = []
    for m in triage.all_marked():
        at = bisect.bisect_right(keys, (m.passage.page, -m.passage.box[3])) - 1
        conversation = found[at] if at >= 0 else before
        conversation.marked.append(m)
        conversation.last_page = max(conversation.last_page, m.passage.page)
        m.conversation = conversation.number
    if before.marked:
        before.page = before.marked[0].passage.page
        found.insert(0, before)
    triage.conversations = found


# -- One conversation on its own -------------------------------------------------


def part(triage: "Triage", conversation: Conversation) -> "Triage":
    """``triage`` cut down to what is marked in ``conversation``.

    The pages and the numbers of the passages stay those of the whole file,
    so a passage is called the same in both.
    """
    marked: Dict[int, List["Marked"]] = {}
    for m in conversation.marked:
        marked.setdefault(m.passage.page, []).append(m)
    name = conversation.label
    if conversation.number:
        total = sum(1 for c in triage.conversations if c.number)
        name = f"{name} of {total}: {conversation.title}"
    return dataclasses.replace(
        triage,
        marked=marked,
        conversations=[],
        placed={},
        part=name,
        span=(conversation.page, conversation.last_page),
    )


def file_stem(conversation: Conversation, digits: int, room: int = 60) -> str:
    """A file name for a conversation: its number, then its members, shortened."""
    title = " ".join(_NOT_IN_NAMES.sub(" ", conversation.title).split())
    title = title[: max(0, room)].rstrip(" .")
    return f"{str(conversation.number).zfill(digits)} {title}".strip()


def write_folder(
    triage: "Triage",
    folder: PathLike,
    *,
    progress: Optional[ProgressCallback] = None,
    cancelled: Optional[CancelCallback] = None,
) -> Dict[int, Path]:
    """Write each conversation that has foreign-language text on its own.

    A side-by-side PDF and a text listing for each, named by its number and
    its members, in ``folder``. Returns the PDF of each, by its number.
    """
    from .side_by_side import render_text, write_pdf

    target = Path(folder)
    target.mkdir(parents=True, exist_ok=True)
    wanted = [c for c in triage.conversations if c.marked]
    digits = max(3, len(str(max((c.number for c in wanted), default=0))))
    # Windows stops at 260 characters for a whole path.
    room = min(60, 235 - len(str(target.resolve())) - digits)
    written: Dict[int, Path] = {}
    for done, conversation in enumerate(wanted, 1):
        if cancelled is not None and cancelled():
            raise CancelledError("Cancelled.")
        if progress is not None and (done % 5 == 1 or done == len(wanted)):
            progress(f"Writing conversation {done} of {len(wanted)} on its own…")
        own = part(triage, conversation)
        stem = file_stem(conversation, digits, max(12, room))
        write_text_atomic(target / f"{stem}.txt", render_text(own))
        written[conversation.number] = write_pdf(
            own, target / f"{stem}.pdf", cancelled=cancelled
        )
    return written


# -- The list ------------------------------------------------------------------


def field_names(conversations: Sequence[Conversation]) -> List[str]:
    """The fields of the boxes, in the order first met; the members left out."""
    names: List[str] = []
    for conversation in conversations:
        for name in conversation.fields:
            if name not in names and not _MEMBERS_NAME.match(name):
                names.append(name)
    return names[:_MOST_FIELDS]


def list_rows(
    triage: "Triage", files: Optional[Dict[int, Path]] = None
) -> Tuple[List[str], List[List[Cell]]]:
    """The list of conversations as a table: its headings and a row for each.

    ``files`` are the files conversations were written to on their own.
    """
    extra = field_names(triage.conversations)
    header = ["No.", "Participants", *extra]
    header += ["First page", "Last page", "Foreign passages", "Not translated"]
    header += ["Languages", "Page in the side-by-side PDF"]
    if files is not None:
        header.append("File")
    rows: List[List[Cell]] = []
    for conversation in triage.conversations:
        languages = ", ".join(
            f"{name} {count}" for name, count in conversation.languages(triage).items()
        )
        first = conversation.marked[0].passage.page if conversation.marked else None
        row: List[Cell] = [conversation.number or None, conversation.title]
        row += [conversation.fields.get(name) for name in extra]
        row += [
            conversation.page + 1,
            conversation.last_page + 1,
            len(conversation.marked),
            conversation.untranslated or None,
            languages,
            None if first is None else triage.placed.get(first),
        ]
        if files is not None:
            written = files.get(conversation.number)
            row.append(None if written is None else written.name)
        rows.append(row)
    return header, rows


def write_list(
    triage: "Triage", path: PathLike, files: Optional[Dict[int, Path]] = None
) -> Path:
    """Write the list of conversations as an Excel workbook at ``path``."""
    header, rows = list_rows(triage, files)
    extra = len(header) - 8 - (files is not None)
    widths = [7.0, 60.0] + [26.0] * extra + [10.0, 10.0, 10.0, 10.0, 28.0, 14.0]
    if files is not None:
        widths.append(60.0)
    return write_sheet(path, "Conversations", header, rows, widths)
