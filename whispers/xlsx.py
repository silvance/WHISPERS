"""Write a table as an Excel workbook, with nothing but the standard library.

A list that holds what was on a seized device should not go out as CSV. A
spreadsheet program reads a CSV cell that starts with ``=``, ``+``, ``-`` or
``@`` as a formula, and a contact can be named anything; it also drops the
``+`` from a telephone number and turns a long account number into
``8.61E+12``. In a workbook every piece of text is stored as text: it is shown
as it was written and is never worked out.

Only what a plain list needs is written: one sheet, a bold first row that
stays in view, column widths, text and whole numbers.
"""

from __future__ import annotations

import os
import re
import tempfile
import zipfile
from pathlib import Path
from typing import List, Optional, Sequence, Union
from xml.sax.saxutils import escape

PathLike = Union[str, Path]
Cell = Union[str, int, None]

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE = "http://schemas.openxmlformats.org/package/2006"
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
# Characters XML 1.0 cannot hold; a chat can contain any of them.
_NOT_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿]")
# The most characters Excel keeps in one cell.
_CELL_LIMIT = 32767

_CONTENT_TYPES = (
    f'{_HEAD}<Types xmlns="{_PACKAGE}/content-types">'
    '<Default Extension="rels" '
    'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.'
    'openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.'
    'openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    '<Override PartName="/xl/styles.xml" ContentType="application/vnd.'
    'openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
    "</Types>"
)
_ROOT_RELS = (
    f'{_HEAD}<Relationships xmlns="{_PACKAGE}/relationships">'
    f'<Relationship Id="rId1" Type="{_RELS}/officeDocument" '
    'Target="xl/workbook.xml"/></Relationships>'
)
_WORKBOOK_RELS = (
    f'{_HEAD}<Relationships xmlns="{_PACKAGE}/relationships">'
    f'<Relationship Id="rId1" Type="{_RELS}/worksheet" '
    'Target="worksheets/sheet1.xml"/>'
    f'<Relationship Id="rId2" Type="{_RELS}/styles" Target="styles.xml"/>'
    "</Relationships>"
)
# Style 1 is the bold first row; style 2 is text, kept as text, wrapped.
_STYLES = (
    f'{_HEAD}<styleSheet xmlns="{_MAIN}">'
    '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border>'
    "</borders>"
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>'
    "</cellStyleXfs>"
    '<cellXfs count="3">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="49" fontId="1" fillId="0" borderId="0" xfId="0" '
    'applyNumberFormat="1" applyFont="1"/>'
    '<xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" '
    'applyNumberFormat="1" applyAlignment="1">'
    '<alignment vertical="top" wrapText="1"/></xf>'
    "</cellXfs></styleSheet>"
)


def _column(index: int) -> str:
    """The letters of column ``index`` (0 is A, 26 is AA)."""
    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _cell(ref: str, value: Cell, style: int) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, int) and not isinstance(value, bool):
        return f'<c r="{ref}"><v>{value}</v></c>'
    text = escape(_NOT_XML.sub(" ", str(value))[:_CELL_LIMIT])
    return (
        f'<c r="{ref}" t="inlineStr" s="{style}"><is>'
        f'<t xml:space="preserve">{text}</t></is></c>'
    )


def _sheet(
    header: Sequence[str], rows: Sequence[Sequence[Cell]], widths: Sequence[float]
) -> str:
    parts: List[str] = [
        f'{_HEAD}<worksheet xmlns="{_MAIN}"><sheetViews>'
        '<sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
        'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
    ]
    if widths:
        parts.append("<cols>")
        for number, width in enumerate(widths, 1):
            parts.append(
                f'<col min="{number}" max="{number}" width="{width:g}" customWidth="1"/>'
            )
        parts.append("</cols>")
    parts.append("<sheetData>")
    for number, row in enumerate([header, *rows], 1):
        style = 1 if number == 1 else 2
        cells = "".join(
            _cell(f"{_column(index)}{number}", value, style)
            for index, value in enumerate(row)
        )
        parts.append(f'<row r="{number}">{cells}</row>')
    parts.append("</sheetData>")
    if header:
        last = f"{_column(len(header) - 1)}{len(rows) + 1}"
        parts.append(f'<autoFilter ref="A1:{last}"/>')
    parts.append("</worksheet>")
    return "".join(parts)


def write_sheet(
    path: PathLike,
    name: str,
    header: Sequence[str],
    rows: Sequence[Sequence[Cell]],
    widths: Optional[Sequence[float]] = None,
) -> Path:
    """Write ``rows`` under ``header`` as the one sheet of a workbook at ``path``.

    Text is stored as text and whole numbers as numbers. ``widths`` are the
    columns' widths in characters. The file appears under its name only once
    it is whole.
    """
    out = Path(path)
    # A sheet's name cannot hold these, nor be longer than 31 characters.
    title = re.sub(r"[\[\]:*?/\\]", " ", name)[:31] or "Sheet1"
    workbook = (
        f'{_HEAD}<workbook xmlns="{_MAIN}" xmlns:r="{_RELS}">'
        "<bookViews><workbookView/></bookViews><sheets>"
        f'<sheet name="{escape(title, {chr(34): "&quot;"})}" sheetId="1" r:id="rId1"/>'
        "</sheets></workbook>"
    )
    handle, tmp_name = tempfile.mkstemp(
        dir=str(out.parent), prefix=out.name, suffix=".tmp"
    )
    tmp = Path(tmp_name)
    try:
        with os.fdopen(handle, "wb") as stream:
            with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as book:
                book.writestr("[Content_Types].xml", _CONTENT_TYPES)
                book.writestr("_rels/.rels", _ROOT_RELS)
                book.writestr("xl/workbook.xml", workbook)
                book.writestr("xl/_rels/workbook.xml.rels", _WORKBOOK_RELS)
                book.writestr("xl/styles.xml", _STYLES)
                book.writestr(
                    "xl/worksheets/sheet1.xml", _sheet(header, rows, widths or ())
                )
        os.replace(tmp, out)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return out
