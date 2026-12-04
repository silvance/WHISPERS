"""Conversations exported one at a time, put together as one report."""

import datetime
import hashlib
import re

import pytest
from test_webreport import ARABIC, CHINESE, PNG, report, translated

from litmus import combined, webreport

WHEN = datetime.datetime(2026, 3, 4, 9, 15, tzinfo=datetime.timezone.utc)


def exports(folder, names=("Chat 1", "Chat 2", "Chat 10")):
    """A folder of made-up exports: each a folder of its own, with a report
    saved as a web page and what the report shows."""
    for name in names:
        report(folder / name, boxes=2 if name == "Chat 2" else 1)
    return folder


def test_a_report_is_found_in_the_folder_of_its_export(tmp_path):
    folder = exports(tmp_path / "Exports")
    # Something an export attaches, which is a web page too.
    (folder / "Chat 1" / "attachments" / "saved.html").write_text("<p>x</p>", "utf-8")
    # An export that keeps its report one folder further down.
    report(folder / "Chat 3" / "Report")
    # What LITMUS wrote on an earlier run.
    report(folder / "Chat 2 translation")
    (folder / "Chat 2" / "Report.en.html").write_text("<p>English</p>", "utf-8")
    found = combined.contents(folder)
    assert found.kind == combined.PAGES and not found.others
    # In the order a person counts them in, not the order of their letters.
    assert [p.relative_to(folder).as_posix() for p in found.files] == [
        "Chat 1/Report.html",
        "Chat 2/Report.html",
        "Chat 3/Report/Report.html",
        "Chat 10/Report.html",
    ]
    # One export's own folder, added by itself, is its one report.
    assert combined.contents(folder / "Chat 1").files == [
        folder / "Chat 1" / "Report.html"
    ]
    assert combined.contents(tmp_path / "not there").kind == ""


def test_reports_saved_as_web_pages_become_one_page(tmp_path):
    folder = exports(tmp_path / "Exports")
    before = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*"))
    kind, together = combined.combine(
        folder, tmp_path / "Exports translation" / "Exports", produced=WHEN
    )
    assert kind == combined.PAGES and not together.unread
    assert together.page == tmp_path / "Exports translation" / "Exports.html"
    assert [p.parent.name for p in together.files] == ["Chat 1", "Chat 2", "Chat 10"]
    # Nothing is copied, and nothing in the exports is changed.
    assert sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")) == before
    assert [p.name for p in together.page.parent.iterdir()] == ["Exports.html"]
    text = together.page.read_text(encoding="utf-8-sig")
    # One page: one head (the first report's), one body, every report's text.
    assert text.count("<body") == text.count("</body>") == text.count("<head>") == 1
    assert text.count(CHINESE) == 3 and text.count(ARABIC) == 1
    assert (
        '3 report(s) of the folder "Exports", put together as one page by LITMUS '
        "on 2026-03-04 09:15 UTC."
    ) in text
    # Each starts under a line that names its file and gives its hash.
    digest = hashlib.sha256((folder / "Chat 2" / "Report.html").read_bytes())
    assert f"Report 2 of 3 · Chat 2/Report.html · SHA-256 {digest.hexdigest()}" in text
    assert text.index("Report 2 of 3") < text.index(ARABIC) < text.index("Report 3 of")
    # What a report shows is still where its export keeps it.
    assert "src='attachments/" not in text and 'src="attachments/' not in text
    assert '<img src="../Exports/Chat%2010/attachments/thumb_21.jpg">' in text
    assert '<a href="../Exports/Chat%202/attachments/21.pic">' in text
    assert "url('../Exports/Chat%201/resources/top.png')" in text
    assert 'href="../Exports/Chat%201/resources/style.css"' in text
    # A place in the page, and an address out of it, are as they were.
    assert "<a href='#end'>" in text and "https://example.org/a b" in text


def test_the_page_is_read_as_one_report_with_every_conversation(tmp_path):
    folder = exports(tmp_path / "Exports")
    (tmp_path / "beyond.png").write_bytes(PNG)
    page = folder / "Chat 1" / "Report.html"
    page.write_text(
        page.read_text("utf-8").replace(
            "<p id='end'>", "<img src='../../beyond.png'><p id='end'>"
        ),
        "utf-8",
    )
    _, together = combined.combine(folder, tmp_path / "Exports translation" / "Exports")
    read = webreport.read(together.page, without_sources=True, pictures_in=folder)
    assert [(c.number, c.title) for c in read.conversations] == [
        (1, "owner_01, Alex Morgan (owner), 20481375, 山间明月清风"),
        (2, "owner_01, Alex Morgan (owner), 20481375, 山间明月清风"),
        (3, "周末爬山小组"),
        (4, "owner_01, Alex Morgan (owner), 20481375, 山间明月清风"),
    ]
    # The pictures of every export are found, in the folder that was added
    # and no further out, whatever a report leads to.
    pictures = [p.path.relative_to(tmp_path).as_posix() for p in read.pictures]
    assert "Exports/Chat 1/attachments/21.pic" in pictures
    assert "Exports/Chat 10/attachments/21.pic" in pictures
    assert not any("beyond" in name for name in pictures)
    # Without being told, a page keeps to its own folder as any page does.
    assert webreport.read(together.page).pictures == []
    copy = webreport.write(
        translated(read), together.page.with_name("Exports.en.html")
    )[0].read_text(encoding="utf-8-sig")
    assert re.findall(r"<b>(Conversation \d of 4: [^<,]*)", copy) == [
        "Conversation 1 of 4: owner_01",
        "Conversation 2 of 4: owner_01",
        "Conversation 3 of 4: 周末爬山小组",
        "Conversation 4 of 4: owner_01",
    ]
    assert '<img src="../Exports/Chat%2010/attachments/thumb_21.jpg">' in copy


def _pdf(path, pages):
    pypdf = pytest.importorskip("pypdf")
    writer = pypdf.PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    writer.add_outline_item(title="Its own bookmark", page_number=0)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as stream:
        writer.write(stream)


def test_pdfs_exported_one_at_a_time_become_one_pdf(tmp_path):
    pypdf = pytest.importorskip("pypdf")
    folder = tmp_path / "Exports"
    _pdf(folder / "Chat 1" / "Report.pdf", 2)
    _pdf(folder / "Chat 2" / "Report.pdf", 1)
    _pdf(folder / "Chat 10" / "Report.pdf", 3)
    # What an export attaches is not a report, and a file that is not a PDF
    # whatever its name stops nothing.
    _pdf(folder / "Chat 1" / "files" / "attached.pdf", 5)
    (folder / "Chat 3").mkdir()
    (folder / "Chat 3" / "Report.pdf").write_bytes(b"not a PDF at all")
    kind, together = combined.combine(
        folder, tmp_path / "Exports translation" / "Exports", produced=WHEN
    )
    assert kind == combined.PDFS
    assert together.page == tmp_path / "Exports translation" / "Exports.pdf"
    assert [p.parent.name for p in together.files] == ["Chat 1", "Chat 2", "Chat 10"]
    (unread,) = together.unread
    assert unread[0] == "Chat 3/Report.pdf" and unread[1]
    reader = pypdf.PdfReader(str(together.page))
    assert len(reader.pages) == 6
    # A bookmark where each begins, and none of their own to confuse them.
    assert [
        (item.title, reader.get_destination_page_number(item))
        for item in reader.outline
    ] == [
        ("Chat 1/Report.pdf", 0),
        ("Chat 2/Report.pdf", 2),
        ("Chat 10/Report.pdf", 3),
    ]
    digest = hashlib.sha256((folder / "Chat 10" / "Report.pdf").read_bytes())
    listed = combined.sources_list(together.page)
    assert listed.name == "Exports.sources.txt"
    assert listed.read_text(encoding="utf-8") == (
        'Exports.pdf: 3 PDF(s) of the folder "Exports", put together page for '
        "page by LITMUS on 2026-03-04 09:15 UTC.\nThe PDFs themselves are "
        "unchanged.\n\n"
        "Pages 1-2: Chat 1/Report.pdf\n  SHA-256 "
        + hashlib.sha256((folder / "Chat 1" / "Report.pdf").read_bytes()).hexdigest()
        + "\nPages 3-3: Chat 2/Report.pdf\n  SHA-256 "
        + hashlib.sha256((folder / "Chat 2" / "Report.pdf").read_bytes()).hexdigest()
        + f"\nPages 4-6: Chat 10/Report.pdf\n  SHA-256 {digest.hexdigest()}\n"
    )


def test_a_report_of_the_other_kind_is_named_and_not_put_in(tmp_path):
    pytest.importorskip("pypdf")
    folder = exports(tmp_path / "Exports", names=("Chat 1", "Chat 2"))
    _pdf(folder / "Chat 3" / "Report.pdf", 1)
    found = combined.contents(folder)
    assert found.kind == combined.PAGES
    assert found.others == [folder / "Chat 3" / "Report.pdf"]
    _, together = combined.combine(folder, tmp_path / "out" / "Exports")
    assert len(together.files) == 2
    assert together.unread == [
        (
            "Chat 3/Report.pdf",
            "not put together with the others, which are reports saved as web "
            "pages. Add it on its own.",
        )
    ]


def test_text_files_and_a_folder_with_nothing_in_it(tmp_path):
    folder = tmp_path / "chats"
    folder.mkdir()
    (folder / "chat-1.txt").write_text("From: hans_b Hans Brandt\nHallo\n", "utf-8")
    kind, together = combined.combine(folder, tmp_path / "chats translation" / "chats")
    assert kind == combined.TEXT and together.page.name == "chats.html"
    empty = tmp_path / "pictures only"
    empty.mkdir()
    (empty / "21.jpg").write_bytes(PNG)
    with pytest.raises(ValueError, match='The folder "pictures only" has no reports'):
        combined.combine(empty, tmp_path / "out" / "pictures only")
    assert not (tmp_path / "out").exists()
    # Every page of a folder unreadable: said, and nothing written.
    (empty / "Report.html").mkdir()
    assert combined.contents(empty).kind == ""
