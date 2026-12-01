"""The passages of text on each page of a PDF, and where each one sits.

Forensic reports (Cellebrite, Magnet AXIOM) lay messages out in tables,
label/value blocks and chat bubbles, and every tool and version does it
differently. Rather than parse each layout, text is grouped by where it sits
on the page:

* each line is cut where a wide gap separates columns, so a table row
  becomes its cells (number, time, sender, message, status);
* a cell that wraps onto the next lines is put back together, because its
  lines sit directly under one another, aligned, in the same script;
* a scanned page is read with OCR, which reports paragraphs and their
  boxes the same way.

Each passage keeps its box in PDF points, so a side-by-side copy can mark it
on the original page. Boxes are in the page **as it is shown**: a landscape
page is often stored as a portrait one with a rotation, and a page's own
coordinates need not start at its corner, so both are undone first (see
:func:`shown`). Nothing here translates or decides what is foreign.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple, Union

from .documents import (
    clean,
    dominant_script,
    is_field_name,
    join_wrapped,
    names_who,
)
from .transcription import CancelCallback, CancelledError, ProgressCallback

PathLike = Union[str, Path]
# (left, bottom, right, top) in PDF points, origin at the bottom left.
Box = Tuple[float, float, float, float]

# Two characters on a line further apart than this many times the font size
# are in different columns. A word space is about a quarter of it.
_COLUMN_GAP = 0.8
# A line no further below the one above it than this many times the font
# size carries on the same passage; table rows and chat bubbles sit further
# apart than lines of one paragraph.
_LINE_GAP = 0.8
# How far, in font sizes, the edges of two lines of one passage may differ.
_ALIGNED = 1.5
# A picture is an icon, an avatar or a logo, nothing that could hold text
# worth reading, when its shorter side is under this many points (72 to the
# inch) or it covers less than an inch square. A strip one line of text high
# and most of the page wide is not: a short message shown as a picture.
_PICTURE_MIN_SIDE = 14.0
_PICTURE_MIN_AREA = 72.0 * 72.0
# A picture at least this share of the page wide is read without being asked
# for: a message a report shows as a picture, a full-width screenshot. The
# small ones, a chat's thumbnails by the thousand, are read on request.
_LARGE_PICTURE = 0.35
# A picture covering this share of a page that has text of its own is a scan
# with a text layer: its text has already been read.
_SCAN_SHARE = 0.85
# Words OCR finds in a photograph of something other than text are read with
# little confidence (0-100); a paragraph below this is left out.
_PICTURE_MIN_CONFIDENCE = 45.0


@dataclass
class Passage:
    """A run of text on a page: a table cell, a paragraph, a message."""

    page: int
    text: str
    box: Box
    # Dominant script (see whispers.documents.dominant_script); None for numbers
    # and punctuation.
    script: Optional[str]
    size: float = 10.0
    # A line that only says who a message is from or to (see
    # whispers.documents.names_who): a name and an account, not something
    # to translate.
    who: bool = False


@dataclass
class PageText:
    """One page: its size, its text as extracted, and its passages."""

    index: int
    width: float
    height: float
    text: str
    passages: List[Passage] = field(default_factory=list)
    # The Tesseract languages a scanned page was read with; None when the
    # page had text of its own.
    ocr: Optional[str] = None
    # Pictures on a page that has text of its own, where they are shown, and
    # those of them that were read with OCR: only their text is in the
    # passages.
    pictures: List[Box] = field(default_factory=list)
    pictures_read: List[Box] = field(default_factory=list)
    # The page as text to read through, where that is not ``text``: a table
    # of field names and values set out as "Name: value" lines, or the text
    # of the page with what its pictures say after it.
    reading: Optional[str] = None

    @property
    def pictures_unread(self) -> int:
        return len(self.pictures) - len(self.pictures_read)


@dataclass
class _Segment:
    text: str
    box: Box
    size: float

    @property
    def script(self) -> Optional[str]:
        return dominant_script(self.text)

    @cached_property
    def who(self) -> bool:
        return names_who(self.text)


def _union(a: Box, b: Box) -> Box:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def shown(box: Box, page_box: Box, rotation: int) -> Box:
    """``box``, given in a page's own coordinates, as the page is shown.

    ``page_box`` is the part of the page that is shown and ``rotation`` how
    far it is turned clockwise for showing (0, 90, 180 or 270). The result is
    measured from the bottom left of the page as a reader sees it.
    """
    left, bottom, right, top = page_box
    width, height = right - left, top - bottom
    x0, y0, x1, y1 = box[0] - left, box[1] - bottom, box[2] - left, box[3] - bottom
    if rotation % 360 == 90:
        return (y0, width - x1, y1, width - x0)
    if rotation % 360 == 180:
        return (width - x1, height - y1, width - x0, height - y0)
    if rotation % 360 == 270:
        return (height - y1, x0, height - y0, x1)
    return (x0, y0, x1, y1)


def _text_turn(chars: Sequence[Tuple[str, Optional[Box], float]]) -> int:
    """How the text on a page runs, as shown: 0 across, 90 up or 270 down it.

    A wide table is sometimes set sideways on an upright page, to be read
    with the head turned. Most pairs of neighbouring characters then sit one
    above the other instead of side by side.
    """
    up = down = across = 0
    last: Optional[Box] = None
    for _, box, _ in chars:
        if box is None:
            last = None
            continue
        if last is not None:
            dx = (box[0] + box[2]) - (last[0] + last[2])
            dy = (box[1] + box[3]) - (last[1] + last[3])
            if abs(dy) <= abs(dx):
                across += 1
            elif dy > 0:
                up += 1
            else:
                down += 1
        last = box
    if max(up, down) <= across:
        return 0
    return 90 if up > down else 270


def _turned(box: Box, turn: int, back: bool = False) -> Box:
    """``box`` with the page turned so that its text runs across, or back."""
    x0, y0, x1, y1 = box
    if (turn == 90) != back:
        return (y0, -x1, y1, -x0)
    return (-y1, x0, -y0, x1)


def _page_passages(
    page, index: int, table: Optional["_Table"] = None
) -> Tuple[List[Passage], List[_Segment]]:
    """The passages of a page that has text of its own, and its lines.

    The lines are returned, cut into their cells, where the page holds a
    table of field names and values that ``table`` could make out; the
    values of one row are then never joined to the next row's.
    """
    chars = _page_chars(page)
    turn = _text_turn(chars)
    if turn:
        chars = [
            (ch, None if box is None else _turned(box, turn), size)
            for ch, box, size in chars
        ]
    segments = _segments(chars)
    in_table = table is not None and not turn and table.find(segments)
    breaks = table.row_tops(segments) if table is not None and in_table else ()
    passages = group(segments, index, breaks)
    if turn:
        for passage in passages:
            passage.box = _turned(passage.box, turn, back=True)
    return passages, (segments if in_table else [])


# -- Tables of field names and values --------------------------------------------

_RECORD = re.compile(r"^\s*Record\s+(\d+)\s*$", re.IGNORECASE)


class _Table:
    """A report's table of field names and values, followed from page to page.

    AXIOM sets each record out in two columns: the names of its fields
    ("Sender Name", "Subject", "Body", "Headers"), with no colon, and beside
    them their values. Read line by line the two run together, and nothing
    says where a field starts. Here the column of names is found by where it
    sits: at least three names this tool knows, all to the left of the place
    where the values start. A page that only carries a long value on (the
    name repeated at its top, or not) is known by the same place.
    """

    def __init__(self) -> None:
        # Where the values start, and where the names end or start.
        self.edge: Optional[float] = None
        self.name_right: Optional[float] = None
        self.name_left: Optional[float] = None
        # The field the last page ended in.
        self.last_name: Optional[str] = None

    def find(self, segments: Sequence[_Segment]) -> bool:
        """Whether this page holds the table; remembers where its columns are."""
        starts = Counter(round(segment.box[0]) for segment in segments)
        for edge, count in starts.most_common(6):
            if count < 2:
                break
            names = [
                segment
                for segment in segments
                if segment.box[2] <= edge - 2 and is_field_name(segment.text)
            ]
            if len(names) >= 3:
                self.edge = float(edge)
                rights = Counter(round(name.box[2]) for name in names)
                lefts = Counter(round(name.box[0]) for name in names)
                right, right_count = rights.most_common(1)[0]
                left, left_count = lefts.most_common(1)[0]
                # Names set against the values (AXIOM), or against the margin.
                self.name_right = float(right) if right_count >= left_count else None
                self.name_left = None if right_count >= left_count else float(left)
                return True
        if self.edge is None:
            return False
        # A page that carries the table on: text starts where its values do.
        return any(abs(segment.box[0] - self.edge) <= 2 for segment in segments)

    def is_name(self, segment: _Segment) -> bool:
        if self.edge is None or segment.box[2] > self.edge - 2:
            return False
        if self.name_right is not None:
            return abs(segment.box[2] - self.name_right) <= 3
        return self.name_left is not None and abs(segment.box[0] - self.name_left) <= 3

    def is_value(self, segment: _Segment) -> bool:
        return self.edge is not None and segment.box[0] >= self.edge - 2

    def _names(self, segments: Sequence[_Segment]) -> List[Tuple[str, float, float]]:
        """The field names on a page, top down: (name, its top, its bottom).

        A name set on two lines ("Created Date/Time -" over "UTC+00:00
        (M/d/yyyy)") is one name: its second line has no value beside it and
        is not the name of a field itself.
        """
        values = [segment for segment in segments if self.is_value(segment)]
        names: List[Tuple[str, float, float]] = []
        for segment in sorted(
            (s for s in segments if self.is_name(s)), key=lambda s: -s.box[3]
        ):
            _, bottom, _, top = segment.box
            middle = (bottom + top) / 2
            beside = any(v.box[1] <= middle <= v.box[3] for v in values)
            if (
                names
                and not beside
                and not is_field_name(segment.text)
                and names[-1][2] - top <= _LINE_GAP * segment.size
            ):
                text, first_top, _ = names[-1]
                names[-1] = (f"{text} {segment.text}", first_top, bottom)
            else:
                names.append((segment.text, top, bottom))
        return names

    def row_tops(self, segments: Sequence[_Segment]) -> List[float]:
        return [top + 2 for _, top, _ in self._names(segments)]

    def lines(self, segments: Sequence[_Segment]) -> List[str]:
        """The page as lines to read: "Name: value", then the value's other lines.

        A record's heading ("Record 3") becomes "#: 3". A note after a dash
        in a name goes with the value: "Submitted Date/Time: 3/2/2026
        9:15 AM, UTC+00:00 (M/d/yyyy)". A value carried over from the page
        before comes without its name again.
        """
        names = self._names(segments)
        rows: List[List[_Segment]] = [[] for _ in names]
        # (height on the page, column, a field's name or None, its lines).
        found: List[Tuple[float, float, Optional[str], List[str]]] = []
        for segment in segments:
            if self.is_name(segment):
                continue
            top = segment.box[3]
            place = -1
            for number, (_, name_top, _) in enumerate(names):
                if top <= name_top + 2:
                    place = number
            if self.is_value(segment) and place >= 0:
                rows[place].append(segment)
                continue
            record = _RECORD.match(segment.text)
            text = f"#: {record.group(1)}" if record else segment.text
            found.append((top, segment.box[0], None, [text]))
        for (label, top, _), row in zip(names, rows):
            # Cells on one line are one line of the value.
            by_line: Dict[int, List[_Segment]] = {}
            for segment in sorted(row, key=lambda s: (-round(s.box[3]), s.box[0])):
                height = round(segment.box[3])
                key = next((k for k in by_line if abs(k - height) <= 2), height)
                by_line.setdefault(key, []).append(segment)
            value = [" ".join(s.text for s in line) for line in by_line.values()]
            name, _, note = label.partition(" - ")
            if note and value:
                value[0] = f"{value[0]}, {note.strip()}"
            found.append((top + 2, -1.0, name.strip(" :："), value))
        found.sort(key=lambda item: (-item[0], item[1]))
        out: List[str] = []
        first = True
        for _, _, field_name, lines in found:
            if field_name is None:
                if lines[0].startswith("#: "):
                    self.last_name = None
                out += lines
                continue
            if first and field_name == self.last_name:
                out += lines  # the field the page before ended in, carried on
            else:
                out.append(f"{field_name}: {lines[0] if lines else ''}".rstrip())
                out += lines[1:]
            self.last_name = field_name
            first = False
        return out


def _page_box(page) -> Box:
    """The part of ``page`` that is shown: its crop box within its media box."""
    get = getattr(page, "get_bbox", None)
    if get is not None:
        left, bottom, right, top = get()
        return (left, bottom, right, top)
    media, crop = page.get_mediabox(), page.get_cropbox()
    return (
        max(media[0], crop[0]),
        max(media[1], crop[1]),
        min(media[2], crop[2]),
        min(media[3], crop[3]),
    )


def _segments(
    chars: Iterable[Tuple[str, Optional[Box], float]],
) -> List[_Segment]:
    """Lines of characters cut into column segments.

    ``chars`` is the page's characters in pdfium's reading order, each with
    its box and font size; a box of None is a space or line break pdfium
    put in. pdfium orders a right-to-left line from the right, so a gap is
    measured whichever way the line runs.
    """
    out: List[_Segment] = []
    text = ""
    box: Optional[Box] = None
    size = 0.0
    last: Optional[Box] = None

    def close() -> None:
        nonlocal text, box, size, last
        stripped = clean(text).strip()
        if stripped and box is not None:
            out.append(_Segment(stripped, box, size or 10.0))
        text, box, size, last = "", None, 0.0, None

    for ch, char_box, char_size in chars:
        if ch in "\r\n":
            close()
            continue
        if char_box is None or ch.isspace():
            if text and not text.endswith(" "):
                text += " "
            continue
        if last is not None:
            gap = max(char_box[0] - last[2], last[0] - char_box[2])
            if gap > _COLUMN_GAP * max(char_size, size, 4.0):
                close()
        text += ch
        box = char_box if box is None else _union(box, char_box)
        size = max(size, char_size)
        last = char_box
    close()
    return out


@dataclass
class _Block:
    segments: List[_Segment]
    box: Box
    script: Optional[str]

    @property
    def size(self) -> float:
        return max(s.size for s in self.segments)

    def continues(self, segment: _Segment, breaks: Sequence[float] = ()) -> bool:
        """Whether ``segment`` is the next line of this passage.

        ``breaks`` are heights on the page a passage does not run across:
        the tops of a table's rows.
        """
        top = self.segments[-1].box[3]
        if any(segment.box[3] <= height < top for height in breaks):
            return False
        if self.segments[0].who or segment.who:
            # A line that says who a message is from is not part of what it
            # says. With an account number and a name in Chinese, the line
            # reads as Chinese, and joined to the message under it the two
            # were translated as one: every message began with its sender.
            return False
        script = segment.script
        if script is not None and script != self.script:
            return False
        if self.script is None:
            # Numbers and dates do not gather text under them.
            return False
        above = self.segments[-1].box
        size = max(self.size, segment.size)
        gap = above[1] - segment.box[3]
        if not -0.3 * size <= gap <= _LINE_GAP * size:
            return False
        left, _, right, _ = self.box
        if segment.box[0] > right or segment.box[2] < left:
            return False
        return (
            abs(segment.box[0] - left) <= _ALIGNED * size
            or abs(segment.box[2] - right) <= _ALIGNED * size
        )


def group(
    segments: Sequence[_Segment], page: int, breaks: Sequence[float] = ()
) -> List[Passage]:
    """Segments gathered into passages, in reading order (top down, then across).

    No passage runs across one of ``breaks`` (see :meth:`_Block.continues`).
    """
    blocks: List[_Block] = []
    for segment in segments:
        # Only the last few passages are open: a cell's next line comes soon
        # after its first in pdfium's order.
        for block in reversed(blocks[-12:]):
            if block.continues(segment, breaks):
                block.segments.append(segment)
                block.box = _union(block.box, segment.box)
                break
        else:
            blocks.append(_Block([segment], segment.box, segment.script))
    passages = []
    for block in blocks:
        text = ""
        for segment in block.segments:
            text = join_wrapped(text, segment.text) if text else segment.text
        passages.append(
            Passage(
                page,
                text,
                block.box,
                dominant_script(text),
                block.size,
                who=block.segments[0].who,
            )
        )
    passages.sort(key=lambda p: (-round(p.box[3]), p.box[0]))
    return passages


def _page_chars(page) -> List[Tuple[str, Optional[Box], float]]:
    """The characters of ``page`` with their boxes as the page is shown."""
    import pypdfium2.raw as raw

    page_box, rotation = _page_box(page), page.get_rotation()
    textpage = page.get_textpage()
    try:
        handle = textpage.raw
        chars: List[Tuple[str, Optional[Box], float]] = []
        for i in range(textpage.count_chars()):
            ch = chr(raw.FPDFText_GetUnicode(handle, i))
            if ch in "\r\n" or raw.FPDFText_IsGenerated(handle, i) == 1:
                chars.append((ch, None, 0.0))
                continue
            box = shown(textpage.get_charbox(i, loose=True), page_box, rotation)
            chars.append((ch, box, raw.FPDFText_GetFontSize(handle, i)))
        return chars
    finally:
        textpage.close()


def _on_page(obj) -> Box:
    """Where ``obj`` is in its page's own coordinates.

    A report generator often draws a page, or part of one, as a group with
    a scale and an offset of its own, and a picture in the group is placed
    within it. pdfium gives the picture's place within the group; the
    group's scale and offset, and those of any group that one is in, are
    applied here. Without them a picture's text was looked for, and marked,
    in the wrong part of the page.
    """
    bounds = getattr(obj, "get_bounds", None) or obj.get_pos
    left, bottom, right, top = bounds()
    corners = [(left, bottom), (right, bottom), (right, top), (left, top)]
    group = getattr(obj, "container", None)
    while group is not None:
        matrix = group.get_matrix()
        corners = [matrix.on_point(x, y) for x, y in corners]
        group = getattr(group, "container", None)
    xs, ys = [x for x, _ in corners], [y for _, y in corners]
    return (min(xs), min(ys), max(xs), max(ys))


def _pictures(page, width: float, height: float) -> List[Box]:
    """Where the pictures big enough to hold text are, as the page is shown."""
    import pypdfium2.raw as raw

    page_box, rotation = _page_box(page), page.get_rotation()
    boxes: List[Box] = []
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=4):
        try:
            left, bottom, right, top = shown(_on_page(obj), page_box, rotation)
        except Exception:  # noqa: BLE001 - a picture pdfium cannot place
            continue
        left, bottom = max(0.0, left), max(0.0, bottom)
        right, top = min(width, right), min(height, top)
        if (
            min(right - left, top - bottom) < _PICTURE_MIN_SIDE
            or (right - left) * (top - bottom) < _PICTURE_MIN_AREA
        ):
            continue
        if (right - left) * (top - bottom) >= _SCAN_SHARE * width * height:
            continue
        boxes.append((left, bottom, right, top))
    return boxes


def _page_text(page) -> str:
    textpage = page.get_textpage()
    try:
        return clean(textpage.get_text_range()).strip()
    finally:
        textpage.close()


def ocr_passages(
    paragraphs: Sequence[Tuple[str, Tuple[int, int, int, int]]],
    page: int,
    *,
    height: float,
    dpi: float,
    origin: Tuple[float, float] = (0.0, 0.0),
) -> List[Passage]:
    """OCR paragraphs (pixel boxes from the top) as passages in PDF points.

    ``origin`` is where the image that was read starts on the page, in pixels
    from the page's top left: (0, 0) for a whole page, the corner of the
    picture for a picture cut out of one.
    """
    scale = 72.0 / dpi
    out = []
    for text, (left, top, right, bottom) in paragraphs:
        box = (
            (left + origin[0]) * scale,
            height - (bottom + origin[1]) * scale,
            (right + origin[0]) * scale,
            height - (top + origin[1]) * scale,
        )
        out.append(Passage(page, text, box, dominant_script(text), 10.0))
    out.sort(key=lambda p: (-round(p.box[3]), p.box[0]))
    return out


def _read_pictures(
    page, boxes: Sequence[Box], index: int, height: float, lang, found
) -> List[Passage]:
    """The text OCR finds in the pictures at ``boxes`` on ``page``."""
    from . import ocr

    dpi = ocr._PDF_RENDER_DPI
    scale = dpi / 72.0
    image = page.render(scale=scale).to_pil()
    passages: List[Passage] = []
    try:
        for left, bottom, right, top in boxes:
            origin = (int(left * scale), int((height - top) * scale))
            crop = image.crop(
                (
                    origin[0],
                    origin[1],
                    int(right * scale),
                    int((height - bottom) * scale),
                )
            )
            try:
                _, paragraphs = ocr.ocr_paragraphs(
                    crop, lang, found, min_confidence=_PICTURE_MIN_CONFIDENCE
                )
            finally:
                crop.close()
            passages += ocr_passages(
                paragraphs, index, height=height, dpi=dpi, origin=origin
            )
    finally:
        image.close()
    return passages


def read_pdf(
    path: PathLike,
    *,
    lang: Optional[str] = None,
    pictures: bool = False,
    progress: Optional[ProgressCallback] = None,
    cancelled: Optional[CancelCallback] = None,
) -> List[PageText]:
    """Every page of a PDF with its passages; scanned pages are read with OCR.

    ``lang`` is a Tesseract language for scanned pages (read alongside
    English), or None to detect each page's script. A page with text of its
    own can also hold pictures with text in them. The large ones are read
    with OCR: a report that shows each message as a picture of it has all it
    says in them. The small ones (a chat's thumbnails) are counted, and read
    too with ``pictures``, which takes a few seconds for each.
    """
    from . import ocr

    try:
        import pypdfium2 as pdfium
    except ImportError as exc:
        raise RuntimeError(
            "pypdfium2 is not installed. Install the OCR extra with:  "
            "pip install 'whispers[ocr]'"
        ) from exc
    pdf = pdfium.PdfDocument(str(path))
    found: List[str] = []
    pages: List[PageText] = []
    table = _Table()
    can_read = ocr.ocr_available()
    try:
        total = len(pdf)
        for index in range(total):
            if cancelled is not None and cancelled():
                raise CancelledError("Cancelled.")
            page = pdf[index]
            try:
                width, height = page.get_size()
                text = _page_text(page)
                if len(text) >= ocr._MIN_EMBEDDED_CHARS:
                    if progress is not None:
                        progress(f"Reading page {index + 1} of {total}…")
                    passages, lines = _page_passages(page, index, table)
                    boxes = _pictures(page, width, height)
                    to_read = [
                        box
                        for box in boxes
                        if can_read
                        and (pictures or box[2] - box[0] >= _LARGE_PICTURE * width)
                    ]
                    said: List[Passage] = []
                    if to_read:
                        if progress is not None:
                            progress(
                                f"Reading {len(to_read)} picture(s) on page "
                                f"{index + 1} of {total}…"
                            )
                        said = _read_pictures(page, to_read, index, height, lang, found)
                        passages += said
                        passages.sort(key=lambda p: (-round(p.box[3]), p.box[0]))
                    reading: Optional[str] = None
                    if lines:
                        # What a picture says goes where the picture is: under
                        # "Body", when that is the field it fills.
                        lines += [_Segment(p.text, p.box, p.size) for p in said]
                        reading = "\n".join(table.lines(lines))
                    elif said:
                        reading = "\n\n".join([text] + [p.text for p in said])
                    pages.append(
                        PageText(
                            index,
                            width,
                            height,
                            text,
                            passages,
                            pictures=boxes,
                            pictures_read=to_read,
                            reading=reading,
                        )
                    )
                    continue
                if not can_read:
                    pages.append(PageText(index, width, height, text))
                    continue
                if progress is not None:
                    progress(f"Reading page {index + 1} of {total} (scanned)…")
                dpi = ocr._PDF_RENDER_DPI
                image = page.render(scale=dpi / 72).to_pil()
                try:
                    used, paragraphs = ocr.ocr_paragraphs(image, lang, found)
                finally:
                    image.close()
                passages = ocr_passages(paragraphs, index, height=height, dpi=dpi)
                pages.append(
                    PageText(
                        index,
                        width,
                        height,
                        "\n\n".join(p.text for p in passages),
                        passages,
                        ocr=used,
                    )
                )
            finally:
                page.close()
        return pages
    finally:
        pdf.close()


def reading_pages(pages: Sequence[PageText]) -> List[str]:
    """Each page as text to read through (see :attr:`PageText.reading`)."""
    return [page.text if page.reading is None else page.reading for page in pages]
