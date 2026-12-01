"""A table written as an Excel workbook: text stays text."""

import zipfile
from xml.etree import ElementTree

from whispers.xlsx import write_sheet

MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def cells(path):
    """Each row of the sheet as {column letter: (type, value)}."""
    with zipfile.ZipFile(path) as book:
        sheet = ElementTree.fromstring(book.read("xl/worksheets/sheet1.xml"))
    rows = []
    for row in sheet.iter(f"{MAIN}row"):
        found = {}
        for cell in row.iter(f"{MAIN}c"):
            text = cell.find(f"{MAIN}is/{MAIN}t")
            number = cell.find(f"{MAIN}v")
            value = text.text if text is not None else number.text
            found[cell.get("r").rstrip("0123456789")] = (cell.get("t"), value)
        rows.append(found)
    return rows


def test_a_workbook_holds_the_rows_under_their_headings(tmp_path):
    path = write_sheet(
        tmp_path / "list.xlsx",
        "Conversations",
        ["No.", "Participants", "Pages"],
        [[1, "Hans Brandt, 张伟", 12], [2, "Karim Haddad", None]],
        widths=[6, 40, 8],
    )
    with zipfile.ZipFile(path) as book:
        assert {
            "[Content_Types].xml",
            "_rels/.rels",
            "xl/workbook.xml",
            "xl/_rels/workbook.xml.rels",
            "xl/styles.xml",
            "xl/worksheets/sheet1.xml",
        } <= set(book.namelist())
        assert 'name="Conversations"' in book.read("xl/workbook.xml").decode()
    head, first, second = cells(path)
    assert head == {
        "A": ("inlineStr", "No."),
        "B": ("inlineStr", "Participants"),
        "C": ("inlineStr", "Pages"),
    }
    # Whole numbers are numbers, to sort by; an empty cell is left out.
    assert first == {
        "A": (None, "1"),
        "B": ("inlineStr", "Hans Brandt, 张伟"),
        "C": (None, "12"),
    }
    assert second == {"A": (None, "2"), "B": ("inlineStr", "Karim Haddad")}
    assert not list(tmp_path.glob("*.tmp"))


def test_what_was_on_a_device_is_never_a_formula(tmp_path):
    # A contact can be named anything, and a telephone number starts with +.
    names = ['=HYPERLINK("http://example.net")', "+15550100", "-1+1", "@SUM(A1)"]
    path = write_sheet(tmp_path / "list.xlsx", "List", ["Name"], [[n] for n in names])
    with zipfile.ZipFile(path) as book:
        sheet = book.read("xl/worksheets/sheet1.xml").decode()
    assert "<f>" not in sheet
    assert [row["A"] for row in cells(path)[1:]] == [("inlineStr", n) for n in names]


def test_text_xml_cannot_hold_is_written_all_the_same(tmp_path):
    path = write_sheet(
        tmp_path / "list.xlsx",
        "A/B: [list]?" + "x" * 40,
        ["Said"],
        [["bell\x07 & <tag> \ud83d"], ["  kept as it was  "]],
    )
    said, spaced = cells(path)[1:]
    assert said["A"] == ("inlineStr", "bell  & <tag>  ")
    assert spaced["A"] == ("inlineStr", "  kept as it was  ")
    with zipfile.ZipFile(path) as book:
        workbook = ElementTree.fromstring(book.read("xl/workbook.xml"))
    name = workbook.find(f"{MAIN}sheets/{MAIN}sheet").get("name")
    assert len(name) == 31 and not set(name) & set("[]:*?/\\")
