"""Conversations exported one at a time, put together as one report.

A forensic tool can be asked for one conversation at a time, and on an older
extraction that is sometimes the only way it will write them. Each export
makes a folder of its own: the report in it, and with a report saved as a
web page the pictures and attachments it shows. Translated one by one they
come back as as many translations again, and which conversation is in which
is anybody's guess.

Here the exports are put together first, into one file, and that file is
then translated as any report is. What is asked for is the folder that holds
the export folders:

- **Reports saved as web pages** become one page: the first report's head
  and styles, then the body of each report in turn under a line that names
  its file and gives its SHA-256. Every address in a body is rewritten to
  lead back into the export it came from, so its pictures and attachments
  still open. Nothing is copied.
- **PDFs** become one PDF, a page for a page, with a bookmark where each
  begins. A list beside it names each file, the pages it has in the whole,
  and its SHA-256.
- **Text files** directly in the folder (the ``chat-1.txt`` of an
  extraction) are :mod:`litmus.chatfiles`.

The exports themselves are not touched. What is put together is written in a
folder beside the one that holds them.
"""

from __future__ import annotations

import datetime
import html
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Sequence, Tuple, Union

from . import chatfiles, webpage, webreport
from .chatfiles import Combined
from .side_by_side import sha256_of

PathLike = Union[str, Path]

PAGES = "pages"
PDFS = "pdfs"
TEXT = "text"
# What each kind is put together as.
SUFFIXES = {PAGES: ".html", PDFS: ".pdf", TEXT: ".html"}
# What a kind is called, one of them and several, in what is said of it.
NAMES = {
    PAGES: "report(s) saved as web pages",
    PDFS: "PDF report(s)",
    TEXT: "text file(s)",
}

# A line of the page LITMUS adds, drawn the same whatever the report's styles.
_NOTE = (
    "all:initial;display:block;font:13px/1.45 'Segoe UI',Arial,sans-serif;"
    "color:#1b1b1b;background:#efefef;border-left:6px solid #777;"
    "padding:7px 12px;margin:26px 0 10px 0;word-break:break-word"
)


# How far below the folder that was asked for a report is looked for: in the
# folder of each export, and one further for an export that keeps its report
# in a folder of its own. Never as far as what a report attaches.
_DEEPEST = 2


@dataclass
class Found:
    """What a folder holds to put together."""

    # PAGES, PDFS or TEXT; "" for a folder with none of them.
    kind: str = ""
    files: List[Path] = field(default_factory=list)
    # Reports of the other kind, which are not put together with these.
    others: List[Path] = field(default_factory=list)


def _ours(path: Path) -> bool:
    """Whether a file is one LITMUS wrote: a translation, or a printed page."""
    return path.stem.endswith((".en", ".printed"))


def _reports(folder: Path, deeper: int) -> List[Tuple[str, Path]]:
    """The reports of ``folder``, each with its kind.

    Those directly in it: web pages if it has any, else PDFs. Where it has
    neither, those of each folder inside it, ``deeper`` levels at most. So a
    report is found in the folder of its export, and what the export keeps
    in folders beside the report (its attachments) is never taken for one.
    A folder LITMUS wrote its own work in is passed over.
    """
    try:
        entries = sorted(folder.iterdir(), key=chatfiles._counted)
    except OSError:
        return []
    files = [path for path in entries if path.is_file() and not _ours(path)]
    for kind, extensions in ((PAGES, webpage.EXTENSIONS), (PDFS, (".pdf",))):
        found = [(kind, path) for path in files if path.suffix.lower() in extensions]
        if found:
            return found
    if not deeper:
        return []
    return [
        report
        for inside in entries
        if inside.is_dir() and not inside.name.endswith(" translation")
        for report in _reports(inside, deeper - 1)
    ]


def contents(folder: PathLike) -> Found:
    """What ``folder`` holds to put together.

    The reports of the exports in it: those saved as web pages if any is,
    else the PDFs. With no report anywhere, the text files directly in it.
    """
    source = Path(folder)
    reports = _reports(source, _DEEPEST)
    for kind in (PAGES, PDFS):
        files = [path for found, path in reports if found == kind]
        if files:
            return Found(kind, files, [p for found, p in reports if found != kind])
    try:
        text = chatfiles.text_files(source)
    except OSError:
        return Found()
    return Found(TEXT, text) if text else Found()


def _relative_name(path: Path, folder: Path) -> str:
    try:
        return path.relative_to(folder).as_posix()
    except ValueError:
        return path.name


def _rewritten(
    text: str, start: int, end: int, reader: "webreport._Reader", prefix: str
) -> str:
    """``text[start:end]`` with its relative addresses led back by ``prefix``."""
    base = reader.base
    spans = [
        (tag.start, tag.end, webreport._tag_text(tag, prefix, base))
        for tag in reader.tags
        if start <= tag.start and tag.end <= end
    ]
    spans += [
        (a, b, webreport._css(text[a:b], prefix, base))
        for a, b in reader.styles
        if start <= a and b <= end
    ]
    out: List[str] = []
    at = start
    for a, b, new in sorted(spans):
        if a < at:
            continue
        out += [text[at:a], new]
        at = b
    out.append(text[at:end])
    return "".join(out)


def _note(text: str) -> str:
    return f'<div style="{_NOTE}" lang="en">{html.escape(text, quote=False)}</div>\n'


def combine_pages(
    folder: PathLike,
    pages: Sequence[Path],
    out: PathLike,
    *,
    produced: Optional[datetime.datetime] = None,
) -> Combined:
    """Write the report pages ``pages`` of ``folder`` as one page at ``out``.

    Raises ValueError when none of them can be read.
    """
    source = Path(folder)
    combined = Combined(Path(out))
    start_of_page = ""
    bodies: List[Tuple[str, str]] = []
    for path in pages:
        try:
            text = webpage.decoded(path.read_bytes())
            digest = sha256_of(path)
        except OSError as exc:
            combined.unread.append((_relative_name(path, source), type(exc).__name__))
            continue
        reader = webreport._Reader(text)
        reader.feed(text)
        reader.close()
        prefix = webreport._address(path.parent, combined.page.parent)
        prefix = "" if prefix == "." else prefix.rstrip("/") + "/"
        begins = reader.body if reader.body is not None else reader.before_body
        ends = text.lower().rfind("</body")
        if ends < begins:
            ends = text.lower().rfind("</html")
        if ends < begins:
            ends = len(text)
        if not combined.files:
            # The first report gives the page its head: its styles are the
            # styles of all of them, written by the same tool.
            start_of_page = _rewritten(text, 0, begins, reader, prefix)
        combined.files.append(path)
        bodies.append((digest, _rewritten(text, begins, ends, reader, prefix)))
    if not combined.files:
        raise ValueError(
            f'The folder "{source.name}" has no report page that can be read.'
        )
    when = (produced or datetime.datetime.now().astimezone()).strftime(
        "%Y-%m-%d %H:%M %Z"
    )
    count = len(combined.files)
    parts = [
        start_of_page,
        _note(
            f'{count} report(s) of the folder "{source.name}", put together as '
            f"one page by LITMUS on {when.strip()}. The reports themselves are "
            "unchanged. Each starts here under a line that names its file and "
            "gives its SHA-256."
        ),
    ]
    for number, (path, (digest, body)) in enumerate(zip(combined.files, bodies), 1):
        parts.append(
            _note(
                f"Report {number} of {count} · {_relative_name(path, source)} · "
                f"SHA-256 {digest}"
            )
        )
        parts.append(body)
        parts.append("\n")
    parts.append("</body></html>\n")
    webreport._write_page(combined.page, "".join(parts))
    return combined


def sources_list(combined_file: PathLike) -> Path:
    """Where the list of what a PDF was put together from is written."""
    path = Path(combined_file)
    return path.with_name(path.stem + ".sources.txt")


def combine_pdfs(
    folder: PathLike,
    pdfs: Sequence[Path],
    out: PathLike,
    *,
    produced: Optional[datetime.datetime] = None,
) -> Combined:
    """Write the PDFs ``pdfs`` of ``folder`` as one PDF at ``out``.

    Beside it goes a list of the files it holds (:func:`sources_list`), with
    the pages each has in the whole and its SHA-256. Raises RuntimeError
    where this copy cannot put PDFs together, and ValueError when none of
    them can be read.
    """
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError as exc:
        raise RuntimeError(
            "This copy cannot put PDFs together (pypdf is not in it)."
        ) from exc
    source = Path(folder)
    combined = Combined(Path(out))
    writer = PdfWriter()
    listed: List[str] = []
    for path in pdfs:
        name = _relative_name(path, source)
        try:
            reader = PdfReader(str(path))
            if reader.is_encrypted:
                raise ValueError("it is locked with a password")
            first = len(writer.pages) + 1
            writer.append(reader, outline_item=name, import_outline=False)
            digest = sha256_of(path)
        except Exception as exc:  # noqa: BLE001 - one file, not the folder
            combined.unread.append((name, str(exc) or type(exc).__name__))
            continue
        combined.files.append(path)
        listed.append(f"Pages {first}-{len(writer.pages)}: {name}\n  SHA-256 {digest}")
    if not combined.files:
        raise ValueError(f'The folder "{source.name}" has no PDF that can be read.')
    combined.page.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(
        dir=str(combined.page.parent), prefix=combined.page.name, suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "wb") as stream:
            writer.write(stream)
        os.replace(temporary, combined.page)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    finally:
        writer.close()
    when = (produced or datetime.datetime.now().astimezone()).strftime(
        "%Y-%m-%d %H:%M %Z"
    )
    sources_list(combined.page).write_text(
        f"{combined.page.name}: {len(combined.files)} PDF(s) of the folder "
        f'"{source.name}", put together page for page by LITMUS on '
        f"{when.strip()}.\nThe PDFs themselves are unchanged.\n\n"
        + "\n".join(listed)
        + "\n",
        encoding="utf-8",
    )
    return combined


def combine(
    folder: PathLike,
    out: PathLike,
    *,
    produced: Optional[datetime.datetime] = None,
) -> Tuple[str, Combined]:
    """Put together what ``folder`` holds, at ``out``: the kind, and the file.

    ``out`` is given the ending of the kind (see :data:`SUFFIXES`). Raises
    ValueError for a folder with nothing to put together.
    """
    source = Path(folder)
    found = contents(source)
    if not found.kind:
        raise ValueError(
            f'The folder "{source.name}" has no reports to put together: no '
            "web pages or PDFs in it or in the folders inside it, and no text "
            "files."
        )
    target = Path(out)
    target = target.with_name(target.name + SUFFIXES[found.kind])
    if found.kind == PAGES:
        together = combine_pages(source, found.files, target, produced=produced)
    elif found.kind == PDFS:
        together = combine_pdfs(source, found.files, target, produced=produced)
    else:
        together = chatfiles.combine(source, target, produced=produced)
    together.unread += [
        (
            _relative_name(path, source),
            "not put together with the others, which are reports saved as web "
            "pages. Add it on its own.",
        )
        for path in found.others
    ]
    return found.kind, together
