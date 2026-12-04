"""The conversations of a chat export: found, listed, and written each on its own."""

import zipfile

import pytest
from conftest import FRENCH, SPANISH, detect_test_languages, make_chats

from litmus import conversations
from litmus.passages import Passage, read_pdf
from litmus.side_by_side import render_text, translate_pages, write_pdf

NAMES = {"es": "Spanish", "fr": "French"}
HANS = "+15550100 Hans Brandt, owner_01 Alex Morgan (owner)"
LENA = "+15550123 Lena Fischer, owner_01 Alex Morgan (owner)"


class Fake:
    def __init__(self, code):
        self.code = code

    def translate(self, text):
        return f"[{self.code}] the convoy left at six"


def _triage(path):
    """The report at ``path`` translated, its conversations found and given out."""
    pages = read_pdf(path)
    triage = translate_pages(
        path,
        pages,
        forced=None,
        installed={"es"},
        names=NAMES,
        detect=detect_test_languages,
        translator_for=Fake,
        software=[("LITMUS", "test build")],
    )
    found = conversations.find(pages, path)
    if found:
        conversations.assign(triage, found)
    return triage


def _page_text(path, index):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        page = pdf[index]
        textpage = page.get_textpage()
        try:
            return textpage.get_text_range()
        finally:
            textpage.close()
            page.close()
    finally:
        pdf.close()


def _pages(path):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        return len(pdf)
    finally:
        pdf.close()


def test_a_conversation_starts_where_its_members_are_named():
    names = conversations._names_members
    assert names("Participants: +15550100 Hans Brandt, owner_01 Alex Morgan (owner)")
    # With the other fields of its box, as lines close together are read.
    assert names(
        "Start Time: 3/2/2023 10:15:22 AM Participants: Hans Brandt Source: QQ"
    )
    assert not names("The participants: all of us.")
    assert not names("He asked who the Participants: were, and nobody answered.")
    assert not names("From: +15550100 Hans Brandt")


def test_each_conversation_is_found_with_its_box_and_its_pages(chats_pdf):
    found = conversations.find(read_pdf(chats_pdf), chats_pdf)
    assert [c.number for c in found] == [1, 2, 3, 4]
    assert [c.title for c in found] == [
        HANS,
        "karim.h Karim Haddad, owner_01 Alex Morgan (owner)",
        LENA,
        "=group_77 Hans Brandt, owner_01 Alex Morgan (owner)",
    ]
    # Two start on the first page; the third runs over a page break. The
    # fourth starts under the running head of its page, which is not taken
    # for the end of the third.
    assert [(c.page, c.last_page) for c in found] == [(0, 0), (0, 1), (1, 2), (3, 3)]
    assert [round(v) for v in found[0].box] == [54, 682, 558, 730]
    assert found[0].top == pytest.approx(730, abs=0.5)
    assert found[1].fields == {
        "Start Time": "3/3/2023 9:00:00 AM(UTC+8)",
        "Participants": "karim.h Karim Haddad, owner_01 Alex Morgan (owner)",
        "Source": "QQ",
    }
    assert conversations.field_names(found) == ["Start Time", "Source"]


def test_members_set_out_under_the_line_that_names_them_are_still_read():
    """A report can write "Participants:" on a line of its own, and each
    member under it beside a picture. The conversation was known by its
    number alone, in the list and in its bookmark."""
    from litmus.passages import PageText, Passage

    def passage(text, top, who=False):
        return Passage(0, text, (60, top - 12, 400, top), "Latn", who=who)

    page = PageText(
        index=0,
        width=612,
        height=792,
        text="",
        passages=[
            passage("Start Time: 3/2/2023 10:15:22 AM(UTC+0)", 740),
            passage("Participants:", 720),
            passage("20481375", 700),
            passage("山间明月清风", 686),
            passage("owner_01", 666),
            passage("Alex Morgan (owner)", 652),
            passage("Identifier: 0a1b2c3d", 630),
            passage("From: 20481375 山间明月清风", 600, who=True),
            passage("See you at nine.", 586),
            passage("Participants:", 500),
            passage("hans_b Hans Brandt", 480),
            passage("From: hans_b Hans Brandt", 450, who=True),
            passage("Bring the papers.", 436),
        ],
    )
    found = conversations.find([page])
    assert [c.title for c in found] == [
        "20481375, 山间明月清风, owner_01, Alex Morgan (owner)",
        "hans_b Hans Brandt",
    ]
    # Nothing a message says is taken for a member: the list stops at the
    # next field of the box, or at the line that says who a message is from.
    assert "Identifier" not in found[0].title and "nine" not in found[0].title
    # Where the line names its members itself, nothing after it is added.
    page.passages[9] = passage("Participants: karim.h Karim Haddad", 500)
    assert conversations.find([page])[1].title == "karim.h Karim Haddad"


def test_something_a_person_wrote_does_not_start_a_conversation(chats_pdf):
    pages = read_pdf(chats_pdf)
    wrote = [p.text for page in pages for p in page.passages if "usual place" in p.text]
    assert wrote == ["Participants: all of us, at the usual place."]
    # It reads like a start, and is not in a box as the others are.
    assert conversations._names_members(wrote[0])
    assert len(conversations.find(pages, chats_pdf)) == 4


def test_without_the_file_the_passages_still_say_where_each_starts(chats_pdf):
    found = conversations.find(read_pdf(chats_pdf))
    # No boxes to go by: the line a person wrote counts as a start too.
    assert len(found) == 5
    assert found[0].title == f"{HANS} Source: WeChat"
    assert found[0].fields == {}


def test_a_file_that_is_not_a_chat_export_has_no_conversations(report_pdf):
    assert conversations.find(read_pdf(report_pdf), report_pdf) == []
    one = [Passage(0, "Participants: the whole office", (72, 700, 300, 712), "latin")]
    pages = read_pdf(report_pdf)
    pages[0].passages += one
    assert conversations.find(pages, report_pdf) == []


def test_every_marked_passage_is_given_its_conversation(chats_pdf):
    triage = _triage(chats_pdf)
    first, second, third, fourth = triage.conversations
    assert [(m.passage.page, m.passage.text) for m in first.marked] == [(0, SPANISH)]
    assert second.marked == []
    assert [(m.passage.page, m.passage.text) for m in third.marked] == [
        (1, FRENCH),
        (2, SPANISH),
    ]
    assert [m.conversation for m in triage.all_marked()] == [1, 3, 3, 4]
    assert third.untranslated == 1
    assert third.languages(triage) == {"French": 1, "Spanish": 1}
    assert fourth.label == "Conversation 4"


def test_what_comes_before_the_first_conversation_is_kept_together(tmp_path):
    triage = _triage(make_chats(tmp_path, cover=True))
    before = triage.conversations[0]
    assert (before.number, before.label) == (0, "Before the first conversation")
    assert (before.page, before.last_page, before.box) == (0, 0, None)
    assert [m.passage.text for m in before.marked] == [FRENCH]
    assert [c.number for c in triage.conversations] == [0, 1, 2, 3, 4]
    text = render_text(triage)
    assert "Conversations: 4, each found by the box" in text
    assert (
        "  Before the first conversation (page 1) - 1 foreign passage(s): French 1\n"
        in text
    )
    assert "════ Before the first conversation ════" in text


def test_the_listing_says_where_each_conversation_is(chats_pdf):
    text = render_text(_triage(chats_pdf))
    assert "Conversations: 4, each found by the box that names its members" in text
    assert (
        "The conversations:\n"
        f"  Conversation 1 (page 1): {HANS} - 1 foreign passage(s): Spanish 1\n"
        "  Conversation 2 (pages 1-2): karim.h Karim Haddad, owner_01 Alex Morgan "
        "(owner) - no foreign-language text found\n"
        f"  Conversation 3 (pages 2-3): {LENA} - 2 foreign passage(s): French 1, "
        "Spanish 1\n"
    ) in text
    # A heading where the conversation changes, and none where it runs on.
    assert (
        f"──────── Page 2 ────────\n\n════ Conversation 3: {LENA} ════\n\n"
        "[1] French: not translated"
    ) in text
    assert "──────── Page 3 ────────\n\n[1] Spanish" in text


def test_the_pdf_lists_the_conversations_after_its_first_page(chats_pdf, tmp_path):
    triage = _triage(chats_pdf)
    out = write_pdf(triage, tmp_path / "chats.en.pdf")
    # The first page, the list, then the four pages of the original.
    assert _pages(out) == 6
    assert triage.placed == {0: 3, 1: 4, 2: 5, 3: 6}
    assert "listed on the next page(s)" in _page_text(out, 0)
    listed = _page_text(out, 1).replace("\r\n", "\n")
    assert listed.startswith("Conversations in this file\n4 conversation(s) were found")
    assert (
        f"1 Page 1 of the original\n{HANS}\n1 foreign passage(s): Spanish 1\n"
        "Starts on page 3 of this file.\n"
    ) in listed
    assert (
        "2 Pages 1-2 of the original\nkarim.h Karim Haddad, owner_01 Alex Morgan "
        "(owner)\nNo foreign-language text found\nNot in this file.\n"
    ) in listed
    assert (
        "Starts on page 4 of this file. 1 passage(s) not translated: no language "
        "pack in this copy.\n"
    ) in listed
    # The boxes are pictures: nothing of their pages is in the list as text.
    assert "Start Time" not in listed and "convoy" not in listed
    # Each page of the original says which conversation it is in.
    assert "Page 1 of 4 · Conversation 1" in _page_text(out, 2)
    assert "Page 3 of 4 · Conversation 3" in _page_text(out, 4)


def test_the_boxes_in_the_list_are_pictures_of_the_original(chats_pdf, tmp_path):
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    out = write_pdf(_triage(chats_pdf), tmp_path / "chats.en.pdf")
    pdf = pdfium.PdfDocument(str(out))
    try:
        page = pdf[1]
        pictures = list(page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE]))
        assert len(pictures) == 4
        left, bottom, right, top = pictures[0].get_bounds()
        # The size it was printed at, where it was across its page.
        assert (round(right - left), round(top - bottom)) == (504, 48)
        assert round(left) == 54
    finally:
        pdf.close()


def test_the_list_can_be_left_out_of_the_pdf(chats_pdf, tmp_path):
    triage = _triage(chats_pdf)
    out = write_pdf(triage, tmp_path / "chats.en.pdf", contents=False)
    assert _pages(out) == 5
    assert triage.placed == {0: 2, 1: 3, 2: 4, 3: 5}
    assert "Conversations in this file" not in _page_text(out, 1)


def test_a_long_list_runs_over_as_many_pages_as_it_needs(chats_pdf, tmp_path):
    triage = _triage(chats_pdf)
    many = [triage.conversations[n % 4] for n in range(30)]
    triage.conversations = many
    out = write_pdf(triage, tmp_path / "chats.en.pdf")
    # Twelve rows of this height fit a page: three pages of list.
    assert _pages(out) == 1 + 3 + 4
    assert triage.placed[0] == 5
    assert "Conversations in this file (continued)" in _page_text(out, 3)
    assert "Page 1 of 4" in _page_text(out, 4)


def test_each_conversation_is_written_on_its_own(chats_pdf, tmp_path):
    triage = _triage(chats_pdf)
    said = []
    files = conversations.write_folder(triage, tmp_path / "each", progress=said.append)
    # The one with nothing foreign in it gets no file.
    assert sorted(files) == [1, 3, 4]
    assert sorted(p.name for p in (tmp_path / "each").iterdir()) == [
        f"001 {HANS}.pdf",
        f"001 {HANS}.txt",
        f"003 {LENA}.pdf",
        f"003 {LENA}.txt",
        "004 =group_77 Hans Brandt, owner_01 Alex Morgan (owner).pdf",
        "004 =group_77 Hans Brandt, owner_01 Alex Morgan (owner).txt",
    ]
    assert said == [
        "Writing conversation 1 of 3 on its own…",
        "Writing conversation 3 of 3 on its own…",
    ]
    text = (tmp_path / "each" / f"003 {LENA}.txt").read_text(encoding="utf-8")
    assert f"Part of the file: Conversation 3 of 4: {LENA}" in text
    assert "Pages: 2-3 of 4" in text
    assert "Pages with foreign-language text: 2-3" in text
    assert "French: 1 passage(s) NOT translated" in text
    assert "Spanish: 1 passage(s) translated, on page(s) 3" in text
    # Nothing of the other conversations, and no list of them.
    assert "Conversation 1" not in text and "The conversations:" not in text
    # Its two pages after a first page of its own; the whole file is untouched.
    assert _pages(files[3]) == 3
    assert "Page 2 of 4 · Conversation 3" in _page_text(files[3], 1)
    assert triage.placed == {} and len(triage.conversations) == 4


def test_writing_each_on_its_own_can_be_stopped(chats_pdf, tmp_path):
    from litmus.transcription import CancelledError

    triage = _triage(chats_pdf)
    with pytest.raises(CancelledError):
        conversations.write_folder(triage, tmp_path / "each", cancelled=lambda: True)
    assert list((tmp_path / "each").iterdir()) == []


def test_a_file_name_is_the_number_and_the_members_cut_to_fit():
    made = conversations.Conversation(
        7, 'a/b\\c: "Karim Haddad" <k@example.net> | x?*  张伟. ', page=0, top=0.0
    )
    assert (
        conversations.file_stem(made, 3)
        == "007 a b c Karim Haddad k@example.net x 张伟"
    )
    assert conversations.file_stem(made, 4, room=9) == "0007 a b c Kar"
    long = conversations.Conversation(12, "member, " * 400, page=0, top=0.0)
    assert conversations.file_stem(long, 3) == "012 " + ("member, " * 8)[:60]


def test_the_list_is_a_workbook_with_a_row_for_each_conversation(chats_pdf, tmp_path):
    from test_xlsx import cells

    triage = _triage(chats_pdf)
    write_pdf(triage, tmp_path / "chats.en.pdf")
    files = conversations.write_folder(triage, tmp_path / "each")
    path = conversations.write_list(triage, tmp_path / "list.xlsx", files)
    head, *rows = cells(path)
    assert [value for _, value in head.values()] == [
        "No.",
        "Participants",
        "Start Time",
        "Source",
        "First page",
        "Last page",
        "Foreign passages",
        "Not translated",
        "Languages",
        "Page in the side-by-side PDF",
        "File",
    ]
    # A telephone number and a name that starts like a formula, as text.
    assert rows[0]["B"] == ("inlineStr", HANS)
    assert rows[3]["B"][0] == "inlineStr" and rows[3]["B"][1].startswith("=group_77")
    assert [row["D"][1] for row in rows] == ["WeChat", "QQ", "WeChat", "WeChat"]
    # Pages and counts are numbers; the third starts on page 4 of the PDF.
    assert (rows[2]["E"], rows[2]["F"], rows[2]["G"], rows[2]["H"]) == (
        (None, "2"),
        (None, "3"),
        (None, "2"),
        (None, "1"),
    )
    assert rows[2]["I"] == ("inlineStr", "French 1, Spanish 1")
    assert rows[2]["J"] == (None, "4")
    assert rows[2]["K"] == ("inlineStr", f"003 {LENA}.pdf")
    # The one with nothing foreign: no page in the PDF, no file.
    assert "J" not in rows[1] and "K" not in rows[1]
    with zipfile.ZipFile(path) as book:
        assert "<f>" not in book.read("xl/worksheets/sheet1.xml").decode()
    # Without the files, the list has no column for them.
    plain = conversations.write_list(triage, tmp_path / "plain.xlsx")
    assert "K" not in cells(plain)[0]
