import random as rand

import numpy
import pytest


def pytest_configure(config):
    config.addinivalue_line("markers", "requires_cuda")


@pytest.fixture
def random():
    rand.seed(42)
    numpy.random.seed(42)


SPANISH = "El convoy salió de la base a las seis y llegó al río al mediodía."
FRENCH = "Le convoi a quitté la base à six heures et il est arrivé à midi."


def detect_test_languages(text, among=None):
    """A stand-in for langdetect that knows the test sentences."""
    if "convoy" in text:
        return [("es", 0.99)]
    if "convoi" in text:
        return [("fr", 0.99)]
    return [("en", 0.99)]


@pytest.fixture
def report_pdf(tmp_path):
    """A three-page PDF: Spanish beside English, English only, then French.

    Drawn with pdfium's standard font, so only Latin-script languages can be
    in it; detect_test_languages tells them apart.
    """
    pytest.importorskip("pypdfium2")
    from whispers.side_by_side import _Pdf

    pdf = _Pdf()

    def page(lines):
        p = pdf.doc.new_page(612, 792)
        for text, x, y in lines:
            pdf.text(p, text, x, y, pdf.regular, 10)
        p.gen_content()
        p.close()

    page(
        [
            ("Extraction Report - Chats", 72, 740),
            ("1", 60, 700),
            ("3/12/2023 10:15", 90, 700),
            (SPANISH, 200, 700),
            ("2", 60, 670),
            ("3/12/2023 10:16", 90, 670),
            ("OK, see you there.", 200, 670),
        ]
    )
    page([("Examiner notes: nothing further on this page of the report.", 72, 700)])
    page([(FRENCH, 72, 700)])
    path = tmp_path / "report.pdf"
    pdf.save(path)
    return path


def make_chats(folder, cover=False):
    """A made-up report of four chats, each starting with a grey box of fields.

    The first two share a page, the third runs over a page break, and the
    fourth starts at the top of a page. The second has nothing foreign in
    it. With ``cover``, a page with foreign text comes before the first.
    """
    pytest.importorskip("pypdfium2")
    from whispers.side_by_side import _Pdf

    pdf = _Pdf()

    def page(items):
        p = pdf.doc.new_page(612, 792)
        pdf.text(p, "Extraction Report - Chats", 72, 760, pdf.regular, 8)
        for item in items:
            if isinstance(item[0], str):
                text, y = item
                pdf.text(p, text, 66, y, pdf.regular, 10)
                continue
            top, started, members, source = item
            pdf.rect(p, (54, top - 48, 558, top), (217, 217, 217, 255))
            lines = (
                f"Start Time: {started}",
                f"Participants: {members}, owner_01 Alex Morgan (owner)",
                f"Source: {source}",
            )
            for number, line in enumerate(lines, 1):
                pdf.text(p, line, 60, top - 14 * number, pdf.regular, 9)
        p.gen_content()
        p.close()

    if cover:
        page([(FRENCH, 700)])
    page(
        [
            (730, "3/2/2023 10:15:22 AM(UTC+8)", "+15550100 Hans Brandt", "WeChat"),
            ("From: +15550100 Hans Brandt", 650),
            (SPANISH, 626),
            # Something a person wrote, not the start of a conversation.
            ("Participants: all of us, at the usual place.", 596),
            ("OK, see you there.", 566),
            (520, "3/3/2023 9:00:00 AM(UTC+8)", "karim.h Karim Haddad", "QQ"),
            ("Running late, ten minutes.", 440),
        ]
    )
    page(
        [
            ("Thanks, received.", 700),
            (640, "3/4/2023 8:30:00 PM(UTC+8)", "+15550123 Lena Fischer", "WeChat"),
            (FRENCH, 560),
        ]
    )
    page([(SPANISH, 700)])
    page(
        [
            (730, "3/5/2023 7:45:00 AM(UTC+8)", "=group_77 Hans Brandt", "WeChat"),
            (SPANISH, 650),
        ]
    )
    path = folder / "chats.pdf"
    pdf.save(path)
    return path


@pytest.fixture
def chats_pdf(tmp_path):
    return make_chats(tmp_path)
