"""A report saved as a web page: copied with its English in it."""

import functools
import re

import pytest
from conftest import SPANISH, detect_test_languages

from litmus import webreport

# The start of a PNG file; what follows does not matter to anything but a
# program that opens the picture.
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
CHINESE = "明天早上九点在车站见面，不要迟到。"
ARABIC = "سنلتقي غدا في الصباح عند المحطة"


class Fake:
    def __init__(self, code):
        self.code = code

    def translate(self, text):
        return f"<{self.code}: {text}>"


def box(number, name, members, table=True):
    """The box a conversation starts with, laid out as a report lays it out."""
    fields = "".join(
        f"<div><b>{label}:</b> {value}</div>"
        for label, value in (
            ("Name", name),
            ("Start Time", f"3/{number}/2021 9:15:07 AM(UTC+0)"),
            ("Source", "ChatApp"),
            ("Source file", "made-up.zip/data/chats.db : 0x1A2B3<br>made-up.zip/a.db"),
        )
        if value
    )
    who = "".join(
        f"<tr><td><img src='party_photos/{i}.png'></td><td>{a}<br>{b}</td></tr>"
        for i, (a, b) in enumerate(members)
    )
    inside = (
        f"{fields}<div><b>Participants:</b></div><hr><table>{who}</table>"
        f"<div><b>Identifier:</b> 0a1b2c3d{number}</div>"
    )
    if not table:
        return f"<div class='box'>{inside}</div>"
    return f"<table class='conv'><tr><td>{number}</td><td>{inside}</td></tr></table>"


def bubble(sender, body, extra=""):
    return (
        f"<div class='bubble'><div>From: {sender}</div><div>{body}</div>{extra}"
        "<div><b>3/4/2021 9:15:07 AM(UTC+0)</b></div></div>"
        "<div class='src'><b>Source Info:</b><br>made-up.zip/data/chats.db</div>"
    )


ATTACHED = (
    "<div><b>Attachments:</b></div><a href='attachments/21.pic'>"
    "<img src='attachments/thumb_21.jpg'></a><div><b>File name:</b> 21.pic</div>"
    "<div><a href='attachments/21.pic'>21.pic</a></div>"
)


def report(folder, table=True, boxes=2):
    """A made-up report in a folder of its own, with what it leads to."""
    for name in ("attachments", "party_photos", "resources"):
        (folder / name).mkdir(parents=True, exist_ok=True)
    (folder / "attachments" / "21.pic").write_bytes(PNG)
    (folder / "attachments" / "thumb_21.jpg").write_bytes(PNG)
    (folder / "attachments" / "notes.jpg").write_text("not a picture", "utf-8")
    (folder / "party_photos" / "0.png").write_bytes(PNG)
    (folder.parent / "outside.png").write_bytes(PNG)
    parts = [
        "<!DOCTYPE html>\n<html><head><meta charset='utf-8'><title>Made-up</title>",
        "<link rel='stylesheet' href='resources/style.css'>",
        "<style>h1 { background: url('resources/top.png') } p { color: red }</style>",
        "<script>var said = '<div>不是给人看的</div>';</script></head>\n",
        "<body class='report'><h1>Extraction Report - Made-up device</h1>",
        "<p><a href='#end'>To the end</a> <a href='https://example.org/a b'>Out</a>",
        " <img src='../outside.png'> <a href='attachments/notes.jpg'>notes</a></p>",
        box(
            1,
            "",
            [("owner_01", "Alex Morgan (owner)"), ("20481375", "山间明月清风")],
            table,
        ),
        bubble("20481375 山间明月清风", CHINESE),
        bubble("owner_01 Alex Morgan", "OK, see you there.", ATTACHED),
    ]
    if boxes > 1:
        parts += [
            box(
                2,
                "周末爬山小组",
                [("hans_b", "Hans Brandt"), ("karim.h", "Karim Haddad")],
                table,
            ),
            bubble("karim.h Karim Haddad", ARABIC),
            f'<div style="background: url(icons/x.png)">{SPANISH}</div>',
        ]
    parts.append("<p id='end'>End of report</p></body></html>\n")
    page = folder / "Report.html"
    page.write_text("".join(parts), encoding="utf-8")
    return page


def translated(page, **options):
    return webreport.translate(
        page,
        forced=None,
        installed={"zh", "ar", "es"},
        detect=detect_test_languages,
        translator_for=Fake,
        **options,
    )


def test_a_page_is_read_as_passages_conversations_and_pictures(tmp_path):
    page = webreport.read(report(tmp_path / "export"))
    texts = [line.text for line in page.lines]
    # A passage is what is between two breaks; a script is not for reading.
    assert "Start Time: 3/1/2021 9:15:07 AM(UTC+0)" in texts and CHINESE in texts
    assert not any("不是给人看的" in text for text in texts)
    # The line that says who is known for what it is.
    assert [line.text for line in page.lines if line.who] == [
        "From: 20481375 山间明月清风",
        "From: owner_01 Alex Morgan",
        "From: karim.h Karim Haddad",
    ]
    first, second = page.conversations
    assert (first.number, second.number) == (1, 2)
    assert first.members == [
        "owner_01",
        "Alex Morgan (owner)",
        "20481375",
        "山间明月清风",
    ]
    assert first.title == "owner_01, Alex Morgan (owner), 20481375, 山间明月清风"
    # A conversation with a name is called by it.
    assert second.title == "周末爬山小组"
    assert [name for name, _ in second.fields] == [
        "Name",
        "Start Time",
        "Source",
        "Source file",
        "Identifier",
    ]
    # A value over several lines is one value.
    assert second.value("Source file") == (
        "made-up.zip/data/chats.db : 0x1A2B3\nmade-up.zip/a.db"
    )
    # Each starts where its table does, and holds what follows it.
    assert page.text[first.at :].startswith("<table class='conv'>")
    chinese = next(line for line in page.lines if line.text == CHINESE)
    arabic = next(line for line in page.lines if line.text == ARABIC)
    assert page.conversation_at(chinese.end) == 1
    assert page.conversation_at(arabic.end) == 2
    assert page.conversation_at(page.lines[0].end) == 0


def test_a_picture_is_known_by_how_it_starts_and_only_in_the_reports_folder(tmp_path):
    page = webreport.read(report(tmp_path / "export"))
    # Named .pic and still a picture; named .jpg and not one. The thumbnail
    # inside the link to it is not another picture, and what is outside the
    # report's folder is not opened whatever the page says.
    assert [(p.number, p.href, p.linked) for p in page.pictures] == [
        (1, "party_photos/0.png", False),
        (2, "attachments/21.pic", True),
    ]
    attached = page.pictures[1]
    # What is said of it goes after the first link to it.
    assert page.text[: attached.at].endswith("thumb_21.jpg'></a>")


def test_members_in_a_table_after_the_one_that_names_them_are_still_read(tmp_path):
    """The box can hold "Participants:" in one table and the members in the
    next. The conversation was listed by its number alone."""

    def conversation(number, members, message):
        rows = "".join(f"<tr><td>{a}<br>{b}</td></tr>" for a, b in members)
        return (
            f"<table class='conv'><tr><td>{number}</td><td>"
            "<table><tr><td><b>Start Time:</b> 3/4/2021 9:15:07 AM(UTC+0)</td></tr>"
            "<tr><td><b>Participants:</b></td></tr></table>"
            f"<hr><table>{rows}</table>"
            f"<div><b>Identifier:</b> 0a1b2c3d{number}</div></td></tr></table>"
            f"<div class='bubble'><div>From: {members[0][0]} {members[0][1]}</div>"
            f"<div>{message}</div></div>"
        )

    folder = tmp_path / "export"
    folder.mkdir()
    source = folder / "Report.html"
    source.write_text(
        "<html><body>"
        + conversation(1, [("20481375", "山间明月清风"), ("owner_01", "Alex")], CHINESE)
        + conversation(2, [("hans_b", "Hans Brandt")], "OK")
        + "</body></html>",
        encoding="utf-8",
    )
    page = webreport.read(source)
    first, second = page.conversations
    assert first.members == ["20481375", "山间明月清风", "owner_01", "Alex"]
    assert second.members == ["hans_b", "Hans Brandt"]
    # Not the next field of the box, and nothing a message says.
    assert "Identifier" not in first.title and CHINESE not in first.title
    out = folder / "Report translation" / "Report.en.html"
    webreport.write(translated(page), out)
    copy = out.read_text(encoding="utf-8-sig")
    # Who is in it is in the list, and on the line above the conversation.
    assert '<a href="#litmus-c2">hans_b, Hans Brandt</a>' in copy
    assert "<b>Conversation 2 of 2: hans_b, Hans Brandt</b>" in copy


def test_one_box_is_not_a_set_of_conversations(tmp_path):
    page = webreport.read(report(tmp_path / "export", boxes=1))
    assert page.conversations == []
    assert page.conversation_at(len(page.text)) == 0


def test_a_box_that_is_not_a_table_is_found_by_its_fields(tmp_path):
    page = webreport.read(report(tmp_path / "export", table=False))
    first, second = page.conversations
    assert second.title == "周末爬山小组"
    assert [name for name, _ in first.fields][:2] == ["Start Time", "Source"]
    # It starts at the first of its fields, and ends where a message starts.
    assert page.text[second.at :].startswith("Name:")
    assert "Karim Haddad" in second.members and ARABIC not in second.members


def test_passages_are_numbered_down_the_page_and_names_are_left_alone(tmp_path):
    page = webreport.read(report(tmp_path / "export"))
    page.pictures[1].paragraphs = [
        ("会议改到星期五", (20, 10, 120, 40)),
        ("OK", (5, 5, 9, 9)),
    ]
    page.pictures[1].read, page.pictures[1].size = True, (200, 100)
    done = translated(page)
    said = [(m.number, m.conversation, m.piece.original) for m in done.marked]
    assert said == [
        (1, 1, "山间明月清风"),
        (2, 1, CHINESE),
        # What a picture says is numbered where the picture is.
        (3, 1, "会议改到星期五"),
        (4, 2, "Name: 周末爬山小组"),
        (5, 2, ARABIC),
        (6, 2, SPANISH),
    ]
    assert done.marked[2].picture == 2 and done.marked[2].paragraph == 0
    assert all("From:" not in m.piece.original for m in done.marked)
    assert done.summary() == (
        "6 foreign-language passage(s) in 2 of 2 conversation(s). Translated 4 of "
        "Chinese, 1 of Arabic, 1 of Spanish. Pictures: 2 in the report's folder, "
        "1 read, 1 with foreign-language text. 1 small one(s) the page shows "
        "were not read."
    )
    listing = webreport.render_text(done)
    assert "File: Report.html\nSHA-256: " in listing
    assert (
        "  Conversation 2: 周末爬山小组 - 3 passage(s): Chinese 1, Arabic 1" in listing
    )
    assert "════ Conversation 2: 周末爬山小组 ════" in listing
    assert (
        "[3] Chinese, in picture 2 (attachments/21.pic)\n"
        "    Original: 会议改到星期五\n    English:  <zh: 会议改到星期五>"
    ) in listing
    header, rows = webreport.list_rows(done, "Report.en.html")
    assert header[:4] == ["No.", "Participants", "Start Time", "Source"]
    assert (
        rows[1][0] == 2 and rows[1][1] == "hans_b, Hans Brandt, karim.h, Karim Haddad"
    )
    assert rows[1][-4:] == [
        3,
        None,
        "Chinese 1, Arabic 1, Spanish 1",
        "Report.en.html#litmus-c2",
    ]
    assert page.text_read().endswith(
        "[Picture 2: attachments/21.pic]\n会议改到星期五\nOK"
    )


def test_the_copy_is_the_page_with_the_english_under_each_passage(tmp_path):
    source = report(tmp_path / "export")
    page = webreport.read(source)
    page.pictures[1].paragraphs = [("会议改到星期五", (20, 10, 120, 40))]
    page.pictures[1].read, page.pictures[1].size = True, (200, 100)
    done = translated(page)
    out = tmp_path / "export" / "Report translation" / "Report.en.html"
    written = webreport.write(done, out)
    assert [p.relative_to(out.parent).as_posix() for p in written] == [
        "Report.en.html",
        "pictures/0002 21.pic.html",
    ]
    data = out.read_bytes()
    # Marked as UTF-8 at its first bytes, whatever the page says of itself.
    assert data.startswith(b"\xef\xbb\xbf")
    copy = data[3:].decode("utf-8")
    # The English is inside the bubble, straight after what it translates.
    assert re.search(
        re.escape(f"<div>{CHINESE}")
        + r'<br class="litmus-br"><span class="litmus-en" id="litmus-p2" '
        r'lang="en" title="Chinese: unreviewed machine translation">'
        r'<span class="litmus-n">2</span>&lt;zh: [^<]+&gt;</span></div>',
        copy,
    )
    # A line that says who is as it was.
    assert "<div>From: 20481375 山间明月清风</div>" in copy
    # Every address that was relative to the page leads back to its folder.
    assert '<link rel="stylesheet" href="../resources/style.css">' in copy
    assert "url('../resources/top.png')" in copy
    assert 'style="background: url(../icons/x.png)"' in copy
    assert '<img src="../attachments/thumb_21.jpg">' in copy
    assert '<a href="../attachments/21.pic">' in copy
    # One that was not is as it was: a place in the page, another site.
    assert "<a href='#end'>" in copy and "<a href='https://example.org/a b'>" in copy
    # Under the picture: what it says, and the way to its own page.
    assert re.search(
        r"thumb_21\.jpg\"></a><br class=\"litmus-br\"><span class=\"litmus-en\" "
        r"id=\"litmus-pic2\"[^>]*><span class=\"litmus-n\">Picture 2</span>"
        r"<span class=\"litmus-n\">3</span>&lt;zh: 会议改到星期五&gt; "
        r"<a href=\"pictures/0002%2021\.pic\.html\">Open the picture",
        copy,
    )
    # The list of conversations, and above each the way to the others.
    top = copy[copy.index("<body class='report'>") :]
    assert top.startswith("<body class='report'><style>")
    assert "<details open><summary>Conversations (2)</summary>" in copy
    assert '<a href="#litmus-c2">周末爬山小组</a>' in copy
    assert re.search(
        r'<span class="litmus-bar" id="litmus-c2"><b>Conversation 2 of 2: '
        r"周末爬山小组</b>"
        r'.*<a href="#litmus-c1">‹ Previous</a>.*List of conversations</a>'
        r".*3 passage\(s\): Chinese 1, Arabic 1, Spanish 1</span><table class='conv'>",
        copy,
    )
    # Nothing the page said is gone, and it is in the order it was in.
    again = [line.text for line in webreport.read(out).lines]
    kept = iter(again)
    assert all(
        any(text == other for other in kept)
        for text in (line.text for line in page.lines)
    )
    # The report itself is as it was.
    assert webreport.read(source).sha256 == page.sha256


def test_a_picture_with_text_gets_a_page_with_its_passages_marked(tmp_path):
    page = webreport.read(report(tmp_path / "export"))
    picture = page.pictures[1]
    picture.paragraphs = [
        ("Meeting room B", (0, 0, 50, 10)),
        ("会议改到星期五", (20, 10, 120, 40)),
    ]
    picture.read, picture.size = True, (200, 100)
    done = translated(page)
    folder = tmp_path / "export" / "Report translation"
    stale = folder / "pictures" / "0009 gone.pic.html"
    stale.parent.mkdir(parents=True)
    stale.write_text("from an earlier run", encoding="utf-8")
    (stale.parent / "kept.txt").write_text("not ours", encoding="utf-8")
    webreport.write(done, folder / "Report.en.html")
    said = (folder / "pictures" / "0002 21.pic.html").read_text(encoding="utf-8-sig")
    # The picture itself, from where the report keeps it.
    assert '<img src="../../attachments/21.pic" alt="">' in said
    # Marked where it was read, as a share of the picture's size.
    assert (
        '<div class="mark" style="left:10.00%;top:10.00%;width:50.00%;'
        'height:30.00%"><span>3</span></div>'
    ) in said
    assert (
        '<td>会议改到星期五</td><td class="en">&lt;zh: 会议改到星期五&gt;</td>' in said
    )
    assert '<a href="../Report.en.html#litmus-pic2">' in said
    # Everything read from it is there, English too.
    assert "<pre>Meeting room B\n\n会议改到星期五</pre>" in said
    assert "SHA-256: " in said and "200 × 100 pixels" in said
    # A page from an earlier run is gone; what is not a picture page stays.
    assert not stale.exists() and (stale.parent / "kept.txt").exists()


def test_a_language_with_no_pack_is_marked_and_not_translated(tmp_path):
    page = webreport.read(report(tmp_path / "export"))
    done = webreport.translate(
        page,
        forced=None,
        installed={"zh", "es"},
        names={"ar": "Arabic", "zh": "Chinese", "es": "Spanish"},
        detect=detect_test_languages,
        translator_for=Fake,
    )
    out = tmp_path / "export" / "Report translation" / "Report.en.html"
    webreport.write(done, out)
    copy = out.read_text(encoding="utf-8-sig")
    assert re.search(
        r'<span class="litmus-en litmus-missing" id="litmus-p\d+" lang="en" '
        r'title="Arabic \(no language pack\): unreviewed machine translation">'
        r'<span class="litmus-n">\d+</span>Arabic: not translated \(no language '
        r"pack\)</span>",
        copy,
    )
    assert "No language pack for Arabic: marked, not translated." in done.summary()


def test_a_page_in_another_character_set_and_with_a_base_of_its_own(tmp_path):
    folder = tmp_path / "export"
    (folder / "files").mkdir(parents=True)
    (folder / "files" / "a.png").write_bytes(PNG)
    source = folder / "old.htm"
    source.write_bytes(
        b'<html><head><meta http-equiv="Content-Type" content="text/html; '
        b'charset=gb2312"><base href="files/"></head><body><p>'
        + "明天见，不要迟到".encode("gb2312")
        + b'</p><a href="a.png">picture</a> <a href="#top">up</a></body></html>'
    )
    page = webreport.read(source)
    assert page.lines[0].text == "明天见，不要迟到"
    # What the page's addresses are relative to is taken into each of them.
    assert [p.path.name for p in page.pictures] == ["a.png"]
    out = folder / "old translation" / "old.en.html"
    webreport.write(translated(page), out)
    copy = out.read_bytes()
    assert copy.startswith(b"\xef\xbb\xbf")
    text = copy.decode("utf-8-sig")
    assert "明天见，不要迟到<br" in text and "&lt;zh: 明天见，不要迟到&gt;" in text
    assert "<base" not in text and '<a href="../files/a.png">' in text
    assert '<a href="#top">' in text


def test_pictures_are_read_at_their_own_size_and_one_bad_file_stops_nothing(
    tmp_path, monkeypatch
):
    Image = pytest.importorskip("PIL.Image")
    from litmus import ocr

    folder = tmp_path / "export"
    folder.mkdir()
    for name, size in (
        ("21.pic", (750, 1000)),
        ("thumb.jpg", (75, 100)),
        ("dot.png", (8, 8)),
    ):
        Image.new("RGB", size, "white").save(folder / name, "PNG")
    (folder / "broken.pic").write_bytes(PNG)
    (folder / "Report.html").write_text(
        "<body><a href='21.pic'>21.pic</a><img src='thumb.jpg'><img src='dot.png'>"
        "<a href='broken.pic'>broken</a></body>",
        encoding="utf-8",
    )
    read = []

    def paragraphs(image, lang, found, *, min_confidence, thorough):
        # Twice, prepared two ways: a picture of a screen needs it.
        assert thorough
        read.append((image.size, lang, min_confidence))
        return "chi_sim+eng", [("会议改到星期五", (10, 10, 60, 30))]

    monkeypatch.setattr(ocr, "ocr_paragraphs", paragraphs)
    page = webreport.read(folder / "Report.html")
    said = []
    webreport.read_pictures(page, lang="chi_sim", progress=said.append)
    by_name = {p.path.name: p for p in page.pictures}
    assert by_name["21.pic"].read and by_name["21.pic"].size == (750, 1000)
    # A thumbnail no link leads to is left, and a dot holds nothing to read.
    assert not by_name["thumb.jpg"].read and not by_name["dot.png"].read
    assert by_name["broken.pic"].problem and not by_name["broken.pic"].read
    assert read == [((750, 1000), "chi_sim", 45.0)]
    assert page.ocr == "chi_sim+eng" and said == ["Reading picture 1 of 4…"]
    done = translated(page)
    assert done.pictures_note() == (
        " Pictures: 4 in the report's folder, 1 read, 1 with foreign-language text."
        " 1 could not be read. 2 small one(s) the page shows were not read."
    )
    # On request the small ones are read too; never one too small for text.
    webreport.read_pictures(page, small=True)
    assert [size for size, _, _ in read[1:]] == [(750, 1000), (75, 100)]
    with pytest.raises(webreport.CancelledError):
        webreport.read_pictures(page, cancelled=lambda: True)


def test_a_picture_named_pic_is_read_with_ocr_and_translated(tmp_path, monkeypatch):
    """The whole way with the real OCR: needs Pillow and Tesseract."""
    # Another test's language data, left in the environment, is not this one's.
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    pytest.importorskip("PIL")
    from PIL import Image, ImageDraw, ImageFont

    from litmus import ocr

    if not ocr.ocr_available():
        pytest.skip("OCR is not available here")
    folder = tmp_path / "export"
    (folder / "attachments").mkdir(parents=True)
    image = Image.new("RGB", (1200, 400), "white")
    try:
        font = ImageFont.load_default(size=30)
    except TypeError:
        pytest.skip("this Pillow has no default font in a size to read")
    ImageDraw.Draw(image).text((40, 160), SPANISH, fill="black", font=font)
    image.save(folder / "attachments" / "34.pic", "JPEG", quality=92)
    (folder / "Report.html").write_text(
        "<body><div>From: hans_b Hans Brandt</div>"
        "<a href='attachments/34.pic'>34.pic</a></body>",
        encoding="utf-8",
    )
    page = webreport.read(folder / "Report.html")
    webreport.read_pictures(page)
    assert page.pictures[0].read and page.pictures[0].size == (1200, 400)
    done = translated(page)
    assert [m.picture for m in done.marked] == [1]
    assert "convoy" in done.marked[0].piece.original
    written = webreport.write(done, folder / "Report translation" / "Report.en.html")
    assert [p.name for p in written] == ["Report.en.html", "0001 34.pic.html"]


def test_the_word_table_says_where_each_passage_is(tmp_path):
    docx = pytest.importorskip("docx")
    from litmus.export import web_report_docx

    page = webreport.read(report(tmp_path / "export"))
    page.pictures[1].paragraphs = [("会议改到星期五", (20, 10, 120, 40))]
    page.pictures[1].read, page.pictures[1].size = True, (200, 100)
    out = web_report_docx(translated(page), tmp_path / "Report.en.docx")
    table = docx.Document(str(out)).tables[0]
    rows = [[cell.text for cell in row.cells] for row in table.rows]
    assert rows[0] == [
        "Where",
        "#",
        "Language",
        "Original",
        "English (machine translation)",
    ]
    assert rows[2] == ["Conversation 1", "2", "Chinese", CHINESE, f"<zh: {CHINESE}>"]
    assert rows[3][0] == "Conversation 1, picture 2 (attachments/21.pic)"


def test_the_list_of_conversations_is_a_workbook(tmp_path):
    page = webreport.read(report(tmp_path / "export"))
    done = translated(page)
    sheet = webreport.write_list(done, tmp_path / "list.xlsx", "Report.en.html")
    assert sheet.read_bytes().startswith(b"PK")


def test_translating_is_given_what_was_asked(tmp_path):
    page = webreport.read(report(tmp_path / "export"))
    seen = []
    partial = functools.partial(
        webreport.translate,
        page,
        installed={"zh", "ar", "es"},
        detect=detect_test_languages,
        translator_for=Fake,
        on_progress=lambda done, total, left: seen.append((done, total)),
    )
    # A language chosen under From decides for its script.
    done = partial(forced="es")
    assert seen and seen[-1][0] == seen[-1][1]
    assert {m.piece.language for m in done.marked} >= {"es"}
    with pytest.raises(webreport.CancelledError):
        partial(forced=None, cancelled=lambda: True)


# A file of the made-up extraction and where in it, as a report writes them.
PLACE = "made-up.zip/data/chats.db : 0x1A2B3 (Table: message, Size: 4096 bytes)"
LOG = "made-up.zip/data/chats.db-wal : 0x77F0 (Size: 512 bytes)"
FILE = "made-up.zip/media/34.pic"
# The Source Info block of a message, laid out one way and another.
SOURCES = {
    "a piece of its own": (
        f"<div class='src'><b>Source Info:</b><br>{PLACE}<br>{LOG}<br>{FILE}</div>"
    ),
    "a paragraph to a line": (
        f"<p><b>Source Info:</b></p><p>{PLACE}</p><p>{LOG}</p><p>{FILE}</p>"
    ),
    "a table": (
        "<div><table><tr><td>Source Info:</td></tr>"
        f"<tr><td>{PLACE}</td></tr><tr><td>{LOG}</td></tr><tr><td>{FILE}</td></tr>"
        "</table></div>"
    ),
    "lines among the messages": (
        f"<span>Source Info:</span><br>{PLACE}<br>{LOG}<br>{FILE}<br>"
    ),
    "on the line of its name": (
        f"<div><b>Source Info:</b> {PLACE}</div><div>{LOG}</div><div>{FILE}</div>"
    ),
    "a cell to each part": (
        "<table><tr><td>Source Info:</td></tr><tr><td>made-up.zip/data/chats.db"
        "</td><td>0x1A2B3</td><td>(Size: 4096 bytes)</td></tr></table>"
    ),
    "tags never closed": f"<p>Source Info:<p>{PLACE}<p>{LOG}<p>{FILE}",
}


def sourced(folder, sources, last=""):
    """A made-up page of three messages, each with ``sources`` under it."""
    folder.mkdir(parents=True, exist_ok=True)
    page = folder / "Report.html"
    page.write_text(
        "<html><head><meta charset='utf-8'></head><body><h2>Chats (1)</h2>"
        "<div class='bubble'><div>From: 20481375 Lena Fischer</div>"
        f"<div>{CHINESE}</div><div><b>3/4/2021 9:15:07 AM(UTC+0)</b></div></div>"
        f"{sources}"
        # A message that does not say who it is from, and holds slashes.
        "<div class='bubble'><div>3/4 works, see example.org/page and/or call"
        f"</div><div><b>3/4/2021 9:16:40 AM(UTC+0)</b></div></div>{sources}"
        "<div class='bubble'><div>From: owner_01 Alex Morgan</div><div>OK</div>"
        f"<div><b>3/4/2021 9:17:02 AM(UTC+0)</b></div></div>{last or sources}"
        "<h2>Contacts (2)</h2><p>docs/readme.txt</p>"
        "<p>made-up.zip/data/contacts.db</p></body></html>",
        encoding="utf-8",
    )
    return page


SAID = [
    "Chats (1)",
    "From: 20481375 Lena Fischer",
    CHINESE,
    "3/4/2021 9:15:07 AM(UTC+0)",
    "3/4 works, see example.org/page and/or call",
    "3/4/2021 9:16:40 AM(UTC+0)",
    "From: owner_01 Alex Morgan",
    "OK",
    "3/4/2021 9:17:02 AM(UTC+0)",
    "Contacts (2)",
    "docs/readme.txt",
    "made-up.zip/data/contacts.db",
]


@pytest.mark.parametrize("layout", sorted(SOURCES))
def test_the_source_info_under_each_message_is_left_out_on_request(tmp_path, layout):
    source = sourced(tmp_path / "export", SOURCES[layout])
    # Unasked, everything is read and nothing is cut.
    whole = webreport.read(source)
    assert whole.sources_left_out == 0 and not whole.cuts
    assert sum("Source Info" in line.text for line in whole.lines) == 3
    page = webreport.read(source, without_sources=True)
    assert page.sources_left_out == 3
    # Every passage that is not of a block stays, and only those: a message
    # with slashes in it is not a file, nor is a path in another part.
    assert [line.text for line in page.lines if not line.left_out] == SAID
    assert page.text_read().splitlines() == SAID
    done = translated(page)
    assert [m.piece.original for m in done.marked] == [CHINESE]
    assert (
        "Left out: the Source Info block of 3 message(s) (the files of the "
        "extraction each was read from; the report itself has them)"
    ) in webreport.header_lines(done)
    out = tmp_path / "export" / "Report translation" / "Report.en.html"
    webreport.write(done, out)
    copy = out.read_text(encoding="utf-8-sig")
    assert "Left out of this copy are the files of the extraction" in copy
    shown = copy[copy.index("<h2>Chats") :]
    # None of a block is in the copy, and no empty line stands where it was.
    assert "Source Info" not in shown and "chats.db" not in shown
    assert "<br><br>" not in shown
    # What is left reads as the page did without them, in the same order.
    again = [line.text for line in webreport.read(out).lines]
    assert again[again.index("Chats (1)") :] == SAID[:3] + [
        f"1<zh: {CHINESE}>",
        *SAID[3:],
    ]
    # The page that was read is as it was.
    assert source.read_text(encoding="utf-8").count("Source Info:") == 3


def test_what_is_not_surely_a_source_info_block_is_left_in(tmp_path):
    # Words after the name that are no file; the name with nothing after it;
    # and a block that is followed by a path of some other place.
    source = sourced(
        tmp_path / "a",
        "<div><b>Source Info:</b><br>see the appendix</div>",
        last=f"<span>Source Info:</span><br>{PLACE}<br>other.zip/data/x.db<br>",
    )
    page = webreport.read(source, without_sources=True)
    assert page.sources_left_out == 1
    assert [line.text for line in page.lines if line.left_out] == [
        "Source Info:",
        PLACE,
    ]
    out = tmp_path / "a" / "t" / "Report.en.html"
    webreport.write(translated(page), out)
    copy = out.read_text(encoding="utf-8-sig")
    assert copy.count("<div><b>Source Info:</b><br>see the appendix</div>") == 2
    assert "other.zip/data/x.db<br><h2>Contacts (2)</h2>" in copy
    # "Source file:" is a box's; under a message it is not what is looked for.
    stray = sourced(tmp_path / "b", f"<div><b>Source file:</b> {PLACE}</div>")
    assert webreport.read(stray, without_sources=True).cuts == []


@pytest.mark.parametrize("table", [True, False])
def test_the_files_named_in_a_conversations_box_are_left_out_with_them(tmp_path, table):
    source = report(tmp_path / "export", table=table)
    whole = webreport.read(source)
    assert whole.conversations[0].value("Source file") == (
        "made-up.zip/data/chats.db : 0x1A2B3\nmade-up.zip/a.db"
    )
    page = webreport.read(source, without_sources=True)
    assert (page.sources_left_out, page.source_files_left_out) == (3, 2)
    # The box is still the box: found, with every other thing it says.
    assert [c.number for c in page.conversations] == [1, 2]
    first = page.conversations[0]
    assert first.value("Source file") == "" and first.value("Source") == "ChatApp"
    assert first.members == whole.conversations[0].members
    assert "made-up.zip" not in page.text_read()
    done = translated(page)
    assert (
        "Left out: the Source Info block of 3 message(s) and the Source file "
        "lines of 2 conversation(s) (the files of the extraction each was read "
        "from; the report itself has them)"
    ) in webreport.header_lines(done)
    header, _ = webreport.list_rows(done, "Report.en.html")
    assert "Source file" not in header and "Source" in header
    out = tmp_path / "export" / "Report translation" / "Report.en.html"
    webreport.write(done, out)
    copy = out.read_text(encoding="utf-8-sig")
    shown = copy[copy.index("<h1>Extraction Report") :]
    assert "made-up.zip" not in shown and "Source file" not in shown
    assert "Source Info" not in shown
    # What stood before and after the files in the box is as it was.
    assert "<div><b>Source:</b> ChatApp</div><div><b>Participants:</b></div>" in shown
    assert shown.count("<b>Identifier:</b>") == 2
    assert source.read_text(encoding="utf-8").count("Source file:") == 2


def test_a_picture_with_nothing_to_translate_says_so_under_it(tmp_path):
    folder = tmp_path / "export"
    folder.mkdir()
    for name in ("21.pic", "22.pic", "23.pic", "24.pic", "shown.png"):
        (folder / name).write_bytes(PNG)
    source = folder / "Report.html"
    source.write_text(
        "<body><a href='21.pic'>21.pic</a><a href='22.pic'>22.pic</a>"
        "<a href='23.pic'>23.pic</a><a href='24.pic'>24.pic</a>"
        "<img src='shown.png'></body>",
        encoding="utf-8",
    )
    page = webreport.read(source)
    blank, english, broken, unread, shown = page.pictures
    blank.read = english.read = shown.read = True
    english.paragraphs = [("Meeting room B", (10, 10, 90, 30))]
    english.size = (200, 100)
    broken.problem = "OSError: cannot identify image file"
    out = folder / "Report translation" / "Report.en.html"
    written = webreport.write(translated(page), out)
    copy = out.read_text(encoding="utf-8-sig")

    def under(name):
        return copy.split(f">{name}</a>", 1)[1].split("<a href=", 1)[0]

    assert 'id="litmus-pic1"' in under("21.pic")
    assert "</span>no text was read from it.</span>" in under("21.pic")
    assert "the text read from it is not in another language." in under("22.pic")
    assert "</span>could not be read.</span>" in under("23.pic")
    # One that was not read at all, and one the page only shows, have none.
    assert "litmus" not in under("24.pic")
    assert copy.count("litmus-none") == 3 + 1  # three notes, and the style
    # What was read can be looked at beside the picture.
    assert '<a href="pictures/0002%2022.pic.html">Open the picture with what' in copy
    assert [p.name for p in written] == ["Report.en.html", "0002 22.pic.html"]
    page_of = written[1].read_text(encoding="utf-8-sig")
    assert "Nothing read from this picture is in another language." in page_of
    assert "<pre>Meeting room B</pre>" in page_of


def test_a_block_inside_its_message_goes_and_the_message_stays(tmp_path):
    folder = tmp_path / "export"
    folder.mkdir()
    source = folder / "Report.html"
    source.write_text(
        "<html><body><div class='bubble'>From: hans_b Hans Brandt<br>"
        f"{SPANISH}<br><b>3/4/2021 9:15:07 AM(UTC+0)</b><br><i>Source Info:</i>"
        f"<br><a href='files/chats.db'>{PLACE}</a><br>{FILE}</div>"
        "<p>End of report</p></body></html>",
        encoding="utf-8",
    )
    page = webreport.read(source, without_sources=True)
    assert page.sources_left_out == 1
    out = folder / "t" / "Report.en.html"
    webreport.write(translated(page), out)
    copy = out.read_text(encoding="utf-8-sig")
    assert "<b>3/4/2021 9:15:07 AM(UTC+0)</b><br></div><p>End of report</p>" in copy
    assert f"<es: {SPANISH}>".replace("<", "&lt;").replace(">", "&gt;") in copy
