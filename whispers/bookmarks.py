"""Bookmarks for a side-by-side PDF, and links from its list of conversations.

The library that writes the PDF (pdfium) can give it neither a bookmark nor a
link from one page to another. pypdf can, and adds them to the finished file:
what was written stays as it is, byte for byte, and the bookmarks and links
are appended after it, as a PDF allows.

A bookmark's name is shown by the reader in a font of its own, so the members
of a conversation appear there in whatever script they were written in.

pypdf is optional. Without it the PDF is the same but for these.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import TYPE_CHECKING, Union

if TYPE_CHECKING:
    from .side_by_side import Triage

PathLike = Union[str, Path]

# The most of a conversation's members a bookmark names: a group's can run
# to hundreds.
_LONGEST_NAME = 120


def available() -> bool:
    """Whether bookmarks can be written in this copy."""
    return importlib.util.find_spec("pypdf") is not None


def add(path: PathLike, triage: "Triage", *, listed: bool = True) -> int:
    """Give the side-by-side PDF at ``path`` a bookmark for each conversation.

    ``triage`` is what the PDF was written from, just before (see
    :func:`whispers.side_by_side.write_pdf`). With the list of conversations
    in the PDF (``listed``), each of its rows also leads to its conversation.
    Returns how many conversations were given a bookmark: those with a page
    in the file.
    """
    from pypdf import PdfWriter
    from pypdf.annotations import Link
    from pypdf.generic import Fit

    from .side_by_side import list_places

    target = Path(path)
    writer = PdfWriter(str(target), incremental=True)
    height = float(writer.pages[0].mediabox.height)

    def top_of(page_number: int):
        # The top of the page, at whatever size the reader is showing pages.
        return {"page_number": page_number, "fit": Fit.xyz(left=0, top=height)}

    writer.add_outline_item(title="About this translation", **top_of(0))
    parent = None
    if listed:
        parent = writer.add_outline_item(title="Conversations", **top_of(1))
    count = 0
    for conversation in triage.conversations:
        if not conversation.marked:
            continue
        place = triage.placed.get(conversation.marked[0].passage.page)
        if place is None:
            continue
        name = conversation.label
        if conversation.number:
            members = conversation.title
            if len(members) > _LONGEST_NAME:
                members = members[:_LONGEST_NAME].rstrip() + "…"
            name = f"{conversation.number}. {members}"
        writer.add_outline_item(title=name, parent=parent, **top_of(place - 1))
        count += 1
    if listed:
        for list_page, box, conversation in list_places(triage):
            if not conversation.marked:
                continue
            place = triage.placed.get(conversation.marked[0].passage.page)
            if place is None:
                continue
            writer.add_annotation(
                page_number=1 + list_page,
                annotation=Link(
                    rect=box,
                    target_page_index=place - 1,
                    fit=Fit.xyz(left=0, top=height),
                ),
            )
    # A reader opens the file with its bookmarks showing.
    writer.page_mode = "/UseOutlines"
    unfinished = target.with_name(target.name + ".part")
    try:
        with open(unfinished, "wb") as stream:
            writer.write(stream)
        os.replace(unfinished, target)
    finally:
        writer.close()
        unfinished.unlink(missing_ok=True)
    return count
