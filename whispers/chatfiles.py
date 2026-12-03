"""The text files of a folder of chats, put together as one web page.

A forensic tool can write each conversation of an extraction as a text file
of its own (Cellebrite: ``chat-1.txt``, ``chat-2.txt`` and so on, the "Body
file" of each conversation). Now and then those files are all that is handed
over. Translated one at a time they come back as as many files again, with
nothing to say which is which.

Here the text files of a folder are put together as one page: a box for each
file that names it and gives its SHA-256, then the file's own lines, a line
of the file to a line of the page. Nothing in a file is left out, moved or
changed. The page is then a report saved as a web page like any other, and
goes the way one does (:mod:`whispers.webreport`): a copy with the English
under each passage and a list of its conversations at the top, or, on
request, a side-by-side PDF.

How such a file is laid out is not relied on. Where its first lines are
fields ("Start Time: ...", "Participants: ..."), they go in the box, which
is how the list comes to name who is in each conversation. A file with no
such lines is just as much a conversation of the page.
"""

from __future__ import annotations

import datetime
import html
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple, Union

from .conversations import _FIELD, _MEMBERS
from .documents import names_who
from .side_by_side import sha256_of
from .textfiles import UnreadableText, read_text
from .webreport import _write_page

PathLike = Union[str, Path]

EXTENSION = ".txt"
# The most first lines of a file that are taken for what it says of itself.
_MOST_FIELDS = 12
# A line that only rules one message off from the next.
_RULE = re.compile(r"^\s*[-=_*─━—]{5,}\s*$")
_DIGITS = re.compile(r"(\d+)")

_STYLE = """
body{font:15px/1.5 "Segoe UI",Arial,sans-serif;color:#1b1b1b;margin:18px 22px}
h1{font-size:22px;margin:6px 0;border-bottom:3px solid #d9661f;padding-bottom:4px}
.made{font-size:13px;color:#444;max-width:900px}
table.chat{border-collapse:collapse;width:100%;background:#e8e8e8;
border:1px solid #8a8a8a;margin:28px 0 10px 0}
table.chat td{padding:6px 10px;vertical-align:top}
table.chat td.n{width:40px;text-align:center;border-right:1px solid #8a8a8a}
.text{margin:0 0 0 54px;max-width:900px}
.text div{white-space:pre-wrap;word-break:break-word;min-height:.6em}
.text div.who{font-weight:600;margin-top:12px}
.text hr{border:0;border-top:1px solid #bbb;margin:10px 0}
.unread{color:#7a1010;background:#fbe9e7;border-left:4px solid #c62828;
padding:6px 10px;margin:28px 0 10px 0}
"""


@dataclass
class Combined:
    """The page the text files of a folder were put together as."""

    page: Path
    # The files that are in it, in the order they are in.
    files: List[Path] = field(default_factory=list)
    # The files that could not be read, and why not.
    unread: List[Tuple[str, str]] = field(default_factory=list)


def _counted(path: Path) -> List[object]:
    """What to sort a name by so that chat-2 comes before chat-10."""
    return [
        int(part) if part.isdigit() else part.lower()
        for part in _DIGITS.split(path.name)
    ]


def text_files(folder: PathLike) -> List[Path]:
    """The text files directly in ``folder``, in the order their names count."""
    found = [
        path
        for path in Path(folder).iterdir()
        if path.is_file() and path.suffix.lower() == EXTENSION
    ]
    return sorted(found, key=_counted)


def _field_line(text: str) -> str:
    """A line of a file's own fields, the name it starts with in bold."""
    text = text.strip()
    named = _FIELD.match(text)
    if named is None:
        return f"<div>{html.escape(text)}</div>"
    label = text[: named.start(2)].rstrip()
    return f"<div><b>{html.escape(label)}</b> {html.escape(named.group(2))}</div>"


def _own_fields(lines: List[str]) -> int:
    """How many of a file's first lines are what it says of itself.

    They are the lines before the first empty one, where the first of them
    is a field. A line that says who a message is from is a message's, and
    so is everything after it.
    """
    count = 0
    for text in lines[:_MOST_FIELDS]:
        if not text.strip() or names_who(text) or _RULE.match(text):
            break
        if count == 0 and _FIELD.match(text.strip()) is None:
            break
        count += 1
    return count


def _file_html(number: int, path: Path, text: str) -> str:
    """One file of the folder: its box, then its lines."""
    lines = text.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    own = _own_fields(lines)
    box = [
        f"<div><b>File:</b> {html.escape(path.name)}</div>",
        f"<div><b>File hash:</b> {sha256_of(path)} (SHA-256)</div>",
    ]
    box += [_field_line(text) for text in lines[:own]]
    if not any(_MEMBERS.search(text) for text in lines[:own]):
        # The line a conversation is known by, where the file has none.
        box.append("<div><b>Participants:</b> not named in the file</div>")
    out = [
        f'<table class="chat"><tr><td class="n">{number}</td><td>',
        *box,
        '</td></tr></table>\n<div class="text">',
    ]
    for text in lines[own:]:
        if _RULE.match(text):
            out.append("<hr>")
        elif names_who(text):
            out.append(f'<div class="who">{html.escape(text)}</div>')
        else:
            out.append(f"<div>{html.escape(text)}</div>")
    out.append("</div>\n")
    return "\n".join(out)


def combine(
    folder: PathLike,
    out: PathLike,
    *,
    produced: Optional[datetime.datetime] = None,
) -> Combined:
    """Write the text files of ``folder`` as one web page at ``out``.

    Raises ValueError when the folder has no text file that can be read.
    """
    source = Path(folder)
    combined = Combined(Path(out))
    parts: List[str] = []
    for path in text_files(source):
        try:
            text = read_text(path)
        except (UnreadableText, OSError) as exc:
            why = str(exc) if isinstance(exc, UnreadableText) else type(exc).__name__
            combined.unread.append((path.name, why))
            parts.append(
                f'<p class="unread">{html.escape(path.name)} is not in this '
                f"page: it could not be read as text.</p>\n"
            )
            continue
        combined.files.append(path)
        parts.append(_file_html(len(combined.files), path, text))
    if not combined.files:
        raise ValueError(
            f'The folder "{source.name}" has no text file ({EXTENSION}) that '
            "can be read."
        )
    when = (produced or datetime.datetime.now().astimezone()).strftime(
        "%Y-%m-%d %H:%M %Z"
    )
    name = html.escape(source.name)
    page = (
        '<!DOCTYPE html>\n<html><head><meta charset="utf-8">'
        f"<title>Chat text files: {name}</title>"
        f"<style>{_STYLE}</style></head>\n<body>"
        f"<h1>Chat text files: {name}</h1>\n"
        f'<p class="made">{len(combined.files)} text file(s) of the folder '
        f'"{name}", put together as one page by WHISPERS on {when.strip()}. The '
        "files themselves are unchanged. Each starts here with a box that names "
        "it and gives its SHA-256; under the box are the lines of the file, as "
        "they are in it.</p>\n" + "".join(parts) + "</body></html>\n"
    )
    _write_page(combined.page, page)
    return combined
