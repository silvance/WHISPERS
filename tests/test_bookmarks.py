"""Bookmarks for a side-by-side PDF, and links from its list of conversations."""

import pytest
from conftest import make_chats
from test_conversations import HANS, LENA, _triage

from whispers import bookmarks
from whispers.side_by_side import list_places, write_pdf

pypdf = pytest.importorskip("pypdf")


def _outline(reader):
    """The bookmarks as (depth, name, page number from 1), in order."""
    found = []

    def walk(items, depth):
        for item in items:
            if isinstance(item, list):
                walk(item, depth + 1)
            else:
                page = reader.get_destination_page_number(item) + 1
                found.append((depth, item.title, page))

    walk(reader.outline, 0)
    return found


def test_each_conversation_in_the_pdf_gets_a_bookmark(chats_pdf, tmp_path):
    triage = _triage(chats_pdf)
    out = write_pdf(triage, tmp_path / "chats.en.pdf", links=True)
    written = out.read_bytes()
    # The one with nothing foreign in it has no page in the file to lead to.
    assert bookmarks.add(out, triage) == 3
    # What was written is still there as it was; the bookmarks come after it.
    assert out.read_bytes().startswith(written)
    assert not (tmp_path / "chats.en.pdf.part").exists()
    reader = pypdf.PdfReader(str(out))
    assert len(reader.pages) == 6
    assert _outline(reader) == [
        (0, "About this translation", 1),
        (0, "Conversations", 2),
        (1, f"1. {HANS}", 3),
        (1, f"3. {LENA}", 4),
        (1, "4. =group_77 Hans Brandt, owner_01 Alex Morgan (owner)", 6),
    ]
    assert reader.page_mode == "/UseOutlines"


def test_a_row_of_the_list_leads_to_its_conversation(chats_pdf, tmp_path):
    triage = _triage(chats_pdf)
    out = write_pdf(triage, tmp_path / "chats.en.pdf", links=True)
    bookmarks.add(out, triage)
    reader = pypdf.PdfReader(str(out))
    links = [note.get_object() for note in reader.pages[1]["/Annots"]]
    assert [link["/Subtype"] for link in links] == ["/Link"] * 3
    pages = [page.indirect_reference for page in reader.pages]
    assert [pages.index(link["/Dest"][0]) + 1 for link in links] == [3, 4, 6]
    # Each covers its row, both halves of the sheet across.
    rows = [box for _, box, c in list_places(triage) if c.marked]
    for link, row in zip(links, rows):
        assert [float(v) for v in link["/Rect"]] == pytest.approx(list(row))
    assert rows[0][0] == 0 and rows[0][2] == 1224
    # No other page has anything to click.
    assert "/Annots" not in reader.pages[2]


def test_the_members_of_a_bookmark_keep_their_own_script(tmp_path):
    triage = _triage(make_chats(tmp_path))
    triage.conversations[0].title = "wxid_a1b2c3 张伟, " + "member, " * 40
    out = write_pdf(triage, tmp_path / "chats.en.pdf")
    bookmarks.add(out, triage)
    name = _outline(pypdf.PdfReader(str(out)))[2][1]
    assert name.startswith("1. wxid_a1b2c3 张伟, member,") and name.endswith("…")
    assert len(name) <= 3 + 120 + 1


def test_bookmarks_without_the_list_in_the_pdf(chats_pdf, tmp_path):
    triage = _triage(chats_pdf)
    out = write_pdf(triage, tmp_path / "chats.en.pdf", contents=False)
    assert bookmarks.add(out, triage, listed=False) == 3
    reader = pypdf.PdfReader(str(out))
    assert _outline(reader) == [
        (0, "About this translation", 1),
        (0, f"1. {HANS}", 2),
        (0, f"3. {LENA}", 3),
        (0, "4. =group_77 Hans Brandt, owner_01 Alex Morgan (owner)", 5),
    ]
    assert all("/Annots" not in page for page in reader.pages)
