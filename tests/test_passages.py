"""Passages: text grouped by where it sits on the page."""

import pytest

from whispers.passages import _segments, group, ocr_passages


def _line(text, x, y, size=8.0, step=None, rtl=False):
    """Characters of one line from ``x`` at baseline ``y``, as pdfium gives them."""
    step = step or size * 0.6
    chars = []
    for i, ch in enumerate(text):
        # Right to left: the text in reading order, each letter further left.
        left = x + (len(text) - 1 - i if rtl else i) * step
        box = None if ch == " " else (left, y, left + step * 0.9, y + size)
        chars.append((ch, box, size))
    chars.append(("\n", None, 0.0))
    return chars


def _row(*cells, y, size=8.0):
    """One table row: cells at their column x positions, read left to right."""
    chars = []
    for text, x in cells:
        chars += _line(text, x, y, size)[:-1]
    chars.append(("\n", None, 0.0))
    return chars


def test_a_table_row_is_cut_into_its_cells():
    chars = _row(
        ("1", 60), ("3/12/2023", 90), ("Zhang", 175), ("hello there", 270), y=700
    )
    segments = _segments(chars)
    assert [s.text for s in segments] == ["1", "3/12/2023", "Zhang", "hello there"]


def test_a_word_space_does_not_cut_a_line():
    (segment,) = _segments(_line("meet at nine", 100, 700))
    assert segment.text == "meet at nine"


def test_a_wrapped_cell_is_put_back_together_and_rows_stay_apart():
    cjk = 8.0
    chars = (
        _row(("1", 60), ("明天上午九点在老地方见面请把", 270), y=700)
        + _line("那份文件带上。", 270, 700 - 10, step=cjk)
        + _row(("2", 60), ("货已经到了一共三箱", 270), y=670)
    )
    passages = group(_segments(chars), page=0)
    texts = [p.text for p in passages if p.script == "han"]
    assert texts == ["明天上午九点在老地方见面请把那份文件带上。", "货已经到了一共三箱"]
    first = next(p for p in passages if p.text.startswith("明天"))
    assert first.box[1] == pytest.approx(690) and first.box[3] == pytest.approx(708)


def test_a_full_stop_wrapped_alone_joins_its_passage():
    chars = _line("不要告诉任何人", 270, 700) + _line("。", 270, 690)
    (passage,) = group(_segments(chars), page=0)
    assert passage.text == "不要告诉任何人。"


def test_lines_in_another_script_or_column_start_their_own_passage():
    chars = (
        _line("Meeting notes prepared by the officer", 72, 700)
        + _line("会议定于下周三上午九点举行", 72, 690)
        + _line("Read", 400, 680)
    )
    passages = group(_segments(chars), page=0)
    assert [p.script for p in passages] == ["latin", "han", "latin"]


def test_numbers_do_not_gather_the_text_below_them():
    chars = _line("3/12/2023", 90, 700) + _line("10:15", 90, 690)
    passages = group(_segments(chars), page=0)
    assert [p.text for p in passages] == ["3/12/2023", "10:15"]


def test_a_right_to_left_line_is_measured_from_the_right():
    # pdfium orders a mostly right-to-left line from its right end.
    chars = _line("مرحبا بكم في", 300, 700, rtl=True)
    (segment,) = _segments(chars)
    assert segment.text == "مرحبا بكم في"
    assert segment.box[0] == pytest.approx(300)


def test_passages_are_in_reading_order():
    chars = (
        _line("Lower", 72, 600)
        + _line("Upper right", 300, 700)
        + _line("Upper left", 72, 700)
    )
    passages = group(_segments(chars), page=0)
    assert [p.text for p in passages] == ["Upper left", "Upper right", "Lower"]


def test_ocr_boxes_become_pdf_points_from_the_bottom():
    (passage,) = ocr_passages(
        [("会议", (300, 600, 900, 660))], page=2, height=792, dpi=300
    )
    assert passage.page == 2 and passage.script == "han"
    assert passage.box == pytest.approx((72, 792 - 158.4, 216, 792 - 144))


# -- Where a box is shown ----------------------------------------------------

PORTRAIT = (0.0, 0.0, 612.0, 792.0)


def test_a_box_is_measured_from_the_corner_of_what_is_shown():
    from whispers.passages import shown

    # A page whose own coordinates start at (40, 60).
    assert shown((140, 160, 240, 172), (40, 60, 652, 852), 0) == (100, 100, 200, 112)


def test_a_box_follows_the_page_when_it_is_turned_for_showing():
    from whispers.passages import shown

    box = (100.0, 700.0, 300.0, 712.0)  # near the top left of an upright page
    # Turned a quarter clockwise, the top left goes to the top right.
    assert shown(box, PORTRAIT, 90) == (700.0, 312.0, 712.0, 512.0)
    assert shown(box, PORTRAIT, 180) == (312.0, 80.0, 512.0, 92.0)
    # Turned a quarter the other way, it goes to the bottom left.
    assert shown(box, PORTRAIT, 270) == (80.0, 100.0, 92.0, 300.0)


def test_text_set_sideways_is_read_along_its_lines():
    from whispers.passages import _text_turn, _turned

    across = _line("meet at nine", 100, 700)
    assert _text_turn(across) == 0
    # The same line running up the page, and down it.
    up = [
        (ch, None if b is None else (b[1], b[0], b[3], b[2]), s) for ch, b, s in across
    ]
    down = [
        (ch, None if b is None else (b[1], -b[2], b[3], -b[0]), s)
        for ch, b, s in across
    ]
    assert _text_turn(up) == 90 and _text_turn(down) == 270
    box = (10.0, 20.0, 110.0, 32.0)
    for turn in (90, 270):
        assert _turned(_turned(box, turn), turn, back=True) == box
        (segment,) = _segments(
            [
                (ch, None if b is None else _turned(b, turn), s)
                for ch, b, s in (up if turn == 90 else down)
            ]
        )
        assert segment.text == "meet at nine"


def test_a_picture_cut_out_of_a_page_keeps_its_place_on_it():
    # A paragraph 30 px into a picture whose corner is 600 px across, 300 down.
    (passage,) = ocr_passages(
        [("会议", (30, 60, 330, 120))], page=0, height=792, dpi=300, origin=(600, 300)
    )
    assert passage.box == pytest.approx(
        (630 * 0.24, 792 - 420 * 0.24, 930 * 0.24, 792 - 360 * 0.24)
    )


# -- A table of field names and values --------------------------------------------


def _cell(text, left, top, size=8.0, right=None):
    """A line of a table: its text, where it starts (or ends) and how high it is."""
    from whispers.passages import _Segment

    width = len(text) * size * 0.5
    if right is not None:
        left = right - width
    return _Segment(text, (left, top - size, left + width, top), size)


def _record_page():
    """A page as AXIOM sets a record out: names against the values, no colons."""
    names = [
        ("Tags", 700),
        ("Sender Name", 688),
        ("Subject", 676),
        ("Created Date/Time -", 664),
        ("UTC+00:00 (M/d/yyyy)", 655),
        ("Body", 640),
        ("Headers", 600),
    ]
    values = [
        ("Of interest", 700),
        ("Karim Haddad <k.haddad@example.net>", 688),
        ("Fwd: study notes", 676),
        ("3/9/2026 8:40:02.000 AM", 664),
        ("Nos vemos el jueves en la oficina.", 640),
        ("Trae todos los documentos.", 629),
        ("Received: from mail.example.net by mx.example.org;", 600),
        ("Mon, 2 Mar 2026 09:15:34 +0000", 590),
    ]
    return (
        [_cell("Outlook Emails", 72, 740), _cell("Record 1", 24, 715)]
        + [_cell(text, 0, top, right=165) for text, top in names]
        + [_cell(text, 178, top) for text, top in values]
        + [_cell("CASE-0000 | Examiner | Monday, November 16, 2026", 72, 40)]
    )


def test_a_table_of_field_names_and_values_is_read_as_name_and_value_lines():
    from whispers.passages import _Table

    table = _Table()
    page = _record_page()
    assert table.find(page)
    assert table.lines(page) == [
        "Outlook Emails",
        "#: 1",
        "Tags: Of interest",
        "Sender Name: Karim Haddad <k.haddad@example.net>",
        "Subject: Fwd: study notes",
        # A name set on two lines is one name; its note goes with the value.
        "Created Date/Time: 3/9/2026 8:40:02.000 AM, UTC+00:00 (M/d/yyyy)",
        "Body: Nos vemos el jueves en la oficina.",
        "Trae todos los documentos.",
        "Headers: Received: from mail.example.net by mx.example.org;",
        "Mon, 2 Mar 2026 09:15:34 +0000",
        "CASE-0000 | Examiner | Monday, November 16, 2026",
    ]
    # The next page carries the headers on under the same name, said again.
    more = [
        _cell("Headers", 0, 700, right=165),
        _cell("X-Mailer: Example Mail 1.0", 178, 700),
        _cell("Priority", 0, 680, right=165),
        _cell("Normal", 178, 680),
    ]
    assert table.find(more)
    assert table.lines(more) == ["X-Mailer: Example Mail 1.0", "Priority: Normal"]


def test_the_values_of_one_row_are_not_joined_to_the_next_rows():
    """Set one under another, aligned and in the same script, a report's
    values looked like the lines of one paragraph."""
    from whispers.passages import _Table

    page = _record_page()
    stacked = [p.text for p in group(page, page=0) if "Karim" in p.text]
    assert stacked != [
        "Karim Haddad <k.haddad@example.net>"
    ]  # joined to its neighbours
    table = _Table()
    assert table.find(page)
    apart = [p.text for p in group(page, page=0, breaks=table.row_tops(page))]
    assert "Karim Haddad <k.haddad@example.net>" in apart
    assert "Of interest" in apart and "Fwd: study notes" in apart
    # The lines of one value still are.
    assert "Nos vemos el jueves en la oficina. Trae todos los documentos." in apart


def test_a_page_of_ordinary_text_is_not_taken_for_a_table():
    from whispers.passages import _Table

    page = [
        _cell("Subject", 72, 700),
        _cell("The meeting is moved to Thursday at nine.", 72, 688),
        _cell("Bring the documents with you.", 72, 676),
    ]
    assert not _Table().find(page)


# -- Lines that only say who ---------------------------------------------------

NICKNAME = "From: 20481375 山间明月清风"
SAID = "你把地址发给我，我让司机过去接你。"


def test_a_sender_line_is_kept_apart_from_the_message_under_it():
    # An account number and a name in Chinese: the line reads as Chinese,
    # like the message, and sits right above it, aligned.
    lines = [_cell(NICKNAME, 66, 700, size=8), _cell(SAID, 66, 690, size=10)]
    assert lines[0].script == lines[1].script == "han"
    sender, said = group(lines, 0)
    assert (sender.text, sender.who) == (NICKNAME, True)
    assert (said.text, said.who) == (SAID, False)


def test_a_message_that_wraps_is_still_put_back_together_under_its_sender():
    lines = [
        _cell(NICKNAME, 66, 700, size=8),
        _cell(
            "明天上午九点在老地方见面，请把那份文件带上，不要告诉任何人",
            66,
            690,
            size=10,
        ),
        _cell("。下周再联系。", 66, 678, size=10),
    ]
    sender, said = group(lines, 0)
    assert sender.who and sender.text == NICKNAME
    assert said.text.endswith("不要告诉任何人。下周再联系。") and not said.who


def test_a_message_is_not_joined_to_the_sender_line_of_the_next():
    lines = [
        _cell(SAID, 66, 700, size=10),
        _cell("To: 71930264 夜雨声烦的小伙伴", 66, 689, size=8),
    ]
    said, to = group(lines, 0)
    assert (said.text, said.who) == (SAID, False)
    assert to.who
