"""The Translate page: mixed-language text, extracted PDFs, Word export.

Builds the real page, so it needs a display; skipped without one. Argos and
Tesseract are stand-ins: no language pack or OCR data is needed.
"""

import functools
import os
import time

import pytest

tk = pytest.importorskip("tkinter")

pytestmark = pytest.mark.skipif(
    os.name != "nt" and not os.environ.get("DISPLAY"),
    reason="needs a display",
)

BANNER = "CUI // Exported from A365 eDiscovery - Case 2025-0117"
PAGES = [
    f"{BANNER}\nFrom: Ali <a@example.com>\nSent: Tuesday\nSubject: جدول الاجتماع\n\n"
    "مرحبا\nPage 1 of 3",
    f"{BANNER}\nFrom: Sara <s@example.com>\nSent: Wednesday\nSubject: تأجيل\n\n"
    "Please confirm receipt.\nPage 2 of 3",
    f"{BANNER}\nFrom: Ali <a@example.com>\nSent: Thursday\nSubject: شكرا\n\n"
    "تم\nPage 3 of 3",
]


class Fake:
    def __init__(self, code):
        self.code = code

    def translate(self, text):
        return f"<{self.code}: {text}>"


class InlineThread:
    def __init__(self, target, daemon=None, args=()):
        self._target, self._args = target, args

    def start(self):
        self._target(*self._args)


@pytest.fixture
def page(tmp_path, monkeypatch):
    from litmus.gui import translate_tab
    from litmus.gui.theme import init_theme
    from litmus.translation import translate_document

    monkeypatch.setattr(
        translate_tab,
        "translate_document",
        functools.partial(
            translate_document, translator_for=Fake, detect=lambda _: [("en", 0.99)]
        ),
    )
    monkeypatch.setattr(translate_tab, "_pages_to_read", lambda *a, **k: list(PAGES))
    # Workers hand back through root.after, which Tk allows from another
    # thread only inside a running main loop; run them in line here.
    monkeypatch.setattr(translate_tab.threading, "Thread", InlineThread)
    root = tk.Tk()
    init_theme(root)
    try:
        frame = tk.Frame(root)
        frame.pack(fill="both", expand=True)
        tab = translate_tab.TranslateTab(
            frame, root, ocr_available=True, detect_available=True, dnd_ok=False
        )
        _settle(root)
        tab._translate_lang_codes = {
            translate_tab.AUTO_DETECT_LABEL: translate_tab.AUTO_DETECT_CODE,
            "Arabic": "ar",
            "Chinese": "zh",
        }
        tab.translate_from_var.set(translate_tab.AUTO_DETECT_LABEL)
        # Every copy a test can look for; a new copy of LITMUS writes fewer
        # (see test_a_new_copy_writes_the_translation_and_little_else).
        assert not tab.word_copy_var.get() and not tab.extracted_text_var.get()
        tab.word_copy_var.set(True)
        tab.extracted_text_var.set(True)
        yield tab, root, tmp_path, translate_tab
    finally:
        root.destroy()


def _settle(root, seconds=0.2):
    deadline = time.time() + seconds
    while time.time() < deadline:
        root.update()
        time.sleep(0.02)


def _output(tab):
    return tab.translate_output.get("1.0", "end-1c")


def test_only_the_foreign_text_of_a_mixed_paste_is_translated(page):
    tab, root, _, _ = page
    tab.translate_input.insert(
        "end",
        "Meeting notes, prepared by the liaison officer.\n\n会议定于下周三举行。",
    )
    tab._translate_paste_in_thread()
    _settle(root)
    out = _output(tab)
    assert "Meeting notes, prepared by the liaison officer." in out
    assert "<zh: 会议定于下周三举行。>" in out
    assert tab.translate_status_var.get().startswith(
        "Translated 1 passage(s) from Chinese; left 1"
    )


def test_an_email_export_comes_out_as_emails_without_its_page_furniture(
    page, monkeypatch
):
    tab, root, tmp_path, module = page
    tab._extract_to_paste_worker(tmp_path / "export.pdf", None)
    _settle(root)
    pasted = tab.translate_input.get("1.0", "end-1c")
    assert BANNER not in pasted and "Page 2 of 3" not in pasted
    assert "leaving out 6 repeated header" in tab.translate_status_var.get()

    tab._translate_paste_in_thread()
    _settle(root)
    out = _output(tab)
    assert "──────── Email 3 of 3 ────────" in out
    assert "From: Sara <s@example.com>" in out
    assert "Subject: <ar: جدول الاجتماع>" in out
    assert "Please confirm receipt." in out
    assert out.rstrip().endswith(BANNER)

    saved = tmp_path / "translation.docx"
    monkeypatch.setattr(module.filedialog, "asksaveasfilename", lambda **_: str(saved))
    tab._save_translation_docx()
    import docx

    headings = [
        p.text
        for p in docx.Document(str(saved)).paragraphs
        if p.style.name.startswith("Heading")
    ]
    assert headings[1:5] == [
        "The 3 emails",
        "Email 1 of 3: <ar: جدول الاجتماع>",
        "Email 2 of 3: <ar: تأجيل>",
        "Email 3 of 3: <ar: شكرا>",
    ]


def test_left_out_lines_are_not_reported_for_a_different_paste(page):
    tab, root, tmp_path, _ = page
    tab._extract_to_paste_worker(tmp_path / "export.pdf", None)
    _settle(root)
    tab.translate_input.delete("1.0", "end")
    tab.translate_input.insert("end", "مرحبا بكم")
    tab._translate_paste_in_thread()
    _settle(root)
    assert "Left out" not in _output(tab)


def test_a_batch_pdf_gets_a_text_and_a_word_reading_copy(page):
    tab, root, tmp_path, module = page
    tab.pdf_output_var.set(module.READING_COPY)
    src = tmp_path / "export.pdf"
    src.write_bytes(b"%PDF-1.4 stand-in")
    tab._add_translate_paths([src])
    tab._translate_files_in_thread()
    _settle(root)
    # Everything written for the file is in a folder of its own beside it.
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "export translation",
        "export.pdf",
    ]
    folder = tmp_path / "export translation"
    assert (folder / "export.ocr.txt").read_text(encoding="utf-8").startswith(BANNER)
    assert "Email 1 of 3" in (folder / "export.en.txt").read_text(encoding="utf-8")
    assert (folder / "export.en.docx").exists()
    assert tab.translate_status_var.get() == "Done: translated 1, extracted 1"


def test_a_reading_copy_without_the_copies_that_were_not_asked_for(page):
    tab, root, tmp_path, module = page
    tab.pdf_output_var.set(module.READING_COPY)
    tab.word_copy_var.set(False)
    tab.extracted_text_var.set(False)
    src = tmp_path / "export.pdf"
    src.write_bytes(b"%PDF-1.4 stand-in")
    tab._translate_files_worker([src], set())
    _settle(root)
    # The reading copy is the text itself, so that is always written.
    folder = tmp_path / "export translation"
    assert [p.name for p in folder.iterdir()] == ["export.en.txt"]
    assert tab.translate_status_var.get() == "Done: translated 1"


def test_nothing_is_left_behind_for_a_file_with_nothing_to_translate(page, monkeypatch):
    tab, root, tmp_path, module = page
    monkeypatch.setattr(
        module, "_pages_to_read", lambda *a, **k: ["Nothing but English here."]
    )
    tab.pdf_output_var.set(module.READING_COPY)
    tab.extracted_text_var.set(False)
    src = tmp_path / "export.pdf"
    src.write_bytes(b"%PDF-1.4 stand-in")
    tab._translate_files_worker([src], set())
    _settle(root)
    assert [p.name for p in tmp_path.iterdir()] == ["export.pdf"]
    assert tab.translate_status_var.get() == "Done: skipped 1 (see Result)"
    assert "export.pdf: " in _output(tab)
    # With the text as it was read asked for, that is what there is.
    tab.extracted_text_var.set(True)
    tab._translate_files_worker([src], set())
    _settle(root)
    folder = tmp_path / "export translation"
    assert [p.name for p in folder.iterdir()] == ["export.ocr.txt"]
    assert tab.translate_status_var.get() == "Done: extracted 1"


def test_the_text_as_read_is_always_written_when_only_reading_english(page):
    tab, root, tmp_path, module = page
    tab._translate_lang_codes[module.ENGLISH_LABEL] = "en"
    tab.translate_from_var.set(module.ENGLISH_LABEL)
    tab.pdf_output_var.set(module.READING_COPY)
    tab.extracted_text_var.set(False)
    src = tmp_path / "export.pdf"
    src.write_bytes(b"%PDF-1.4 stand-in")
    tab._translate_files_worker([src], set())
    _settle(root)
    # There is nothing to translate from English: the text is the result.
    assert (tmp_path / "export translation" / "export.ocr.txt").exists()


def test_what_a_file_would_write_follows_what_was_asked_for(page):
    from pathlib import Path

    _, _, _, module = page
    src = Path("case") / "report.pdf"
    folder = Path("case") / "report translation"
    assert module._outputs(src, True) == [
        folder / "report.ocr.txt",
        folder / "report.en.docx",
        folder / "report.en.pdf",
        folder / "report.en.txt",
    ]
    assert module._outputs(src, True, word=False, text=False, extracted=False) == [
        folder / "report.en.pdf"
    ]
    assert module._outputs(src, True, listing=True, splitting=True)[-2:] == [
        folder / "report.en.conversations.xlsx",
        folder / "conversations",
    ]
    # A reading copy is text, whether or not a listing was asked for.
    assert module._outputs(src, text=False, extracted=False) == [
        folder / "report.en.docx",
        folder / "report.en.txt",
    ]
    # A text file has one translation, which stays beside it.
    assert module._outputs(Path("case") / "notes.txt") == [
        Path("case") / "notes.en.txt"
    ]


def test_a_batch_pdf_is_written_side_by_side(page, report_pdf, monkeypatch):
    from conftest import detect_test_languages

    from litmus.side_by_side import translate_pages

    tab, root, _, module = page
    monkeypatch.setattr(
        module,
        "translate_pages",
        functools.partial(
            translate_pages,
            detect=detect_test_languages,
            translator_for=Fake,
            software=[("LITMUS", "test")],
        ),
    )
    tab._translate_lang_codes["Spanish"] = "es"
    assert tab.pdf_output_var.get() == module.SIDE_BY_SIDE
    tab._add_translate_paths([report_pdf])
    tab._translate_files_in_thread()
    _settle(root)
    # One folder beside the original holds everything written for it.
    assert sorted(p.name for p in report_pdf.parent.iterdir()) == [
        "report translation",
        "report.pdf",
    ]
    folder = report_pdf.parent / "report translation"
    assert sorted(p.name for p in folder.iterdir()) == [
        "report.en.docx",
        "report.en.pdf",
        "report.en.txt",
        "report.ocr.txt",
    ]
    assert "[1] Spanish" in (folder / "report.en.txt").read_text(encoding="utf-8")
    assert tab.translate_status_var.get() == (
        "Done: translated 1, extracted 1 (see Result)"
    )
    assert _output(tab) == (
        "Found:\n\nreport.pdf: Foreign-language text on 2 of 3 page(s). "
        "Translated 1 passage(s) of Spanish. No language pack for French: "
        'marked, not translated. Written to report.en.pdf, in the folder "report '
        'translation".'
    )


def test_only_the_copies_asked_for_are_written_beside_the_pdf(
    page, report_pdf, monkeypatch
):
    tab, root, _, module = page
    _stand_in_translation(module, monkeypatch)
    tab._translate_lang_codes["Spanish"] = "es"
    for box in (
        tab.word_copy_var,
        tab.text_listing_var,
        tab.extracted_text_var,
        tab.list_conversations_var,
    ):
        box.set(False)
    tab._translate_files_worker([report_pdf], set())
    _settle(root)
    folder = report_pdf.parent / "report translation"
    assert [p.name for p in folder.iterdir()] == ["report.en.pdf"]
    assert tab.translate_status_var.get() == "Done: translated 1 (see Result)"
    assert [p.name for p in tab._outputs_of(report_pdf)] == ["report.en.pdf"]


def test_the_listing_is_written_unasked_when_the_pdf_cannot_be(
    page, report_pdf, monkeypatch
):
    tab, root, _, module = page
    _stand_in_translation(module, monkeypatch)
    tab._translate_lang_codes["Spanish"] = "es"

    def fails(*args, **kwargs):
        raise RuntimeError("Could not copy the pages of the original.")

    monkeypatch.setattr(module, "write_pdf", fails)
    for box in (tab.word_copy_var, tab.text_listing_var, tab.extracted_text_var):
        box.set(False)
    tab._translate_files_worker([report_pdf], set())
    _settle(root)
    # A translation that took hours is not lost with the one copy asked for.
    folder = report_pdf.parent / "report translation"
    assert [p.name for p in folder.iterdir()] == ["report.en.txt"]
    assert "[1] Spanish" in (folder / "report.en.txt").read_text(encoding="utf-8")
    assert _output(tab).endswith(
        'Every passage is in report.en.txt, in the folder "report translation".'
    )


def test_the_other_copies_are_written_when_the_pdf_cannot_be(
    page, report_pdf, monkeypatch
):
    from conftest import detect_test_languages

    from litmus.side_by_side import translate_pages

    tab, root, _, module = page
    monkeypatch.setattr(
        module,
        "translate_pages",
        functools.partial(
            translate_pages,
            detect=detect_test_languages,
            translator_for=Fake,
            software=[("LITMUS", "test")],
        ),
    )

    def fails(*args, **kwargs):
        raise RuntimeError("Could not copy the pages of the original.")

    monkeypatch.setattr(module, "write_pdf", fails)
    tab._translate_lang_codes["Spanish"] = "es"
    folder = report_pdf.parent / "report translation"
    folder.mkdir()
    (folder / "report.en.pdf").write_bytes(b"an earlier run's copy")
    tab._add_translate_paths([report_pdf])
    tab._translate_files_worker([report_pdf], set())
    _settle(root)
    # The translation is not lost with the copy that failed, and an earlier
    # run's PDF is not left to pass for this one's.
    assert not (folder / "report.en.pdf").exists()
    assert "[1] Spanish" in (folder / "report.en.txt").read_text(encoding="utf-8")
    assert (folder / "report.en.docx").exists()
    assert "report.en.pdf could not be written" in _output(tab)
    assert _output(tab).endswith(
        "Every passage is in report.en.txt and report.en.docx, in the folder "
        '"report translation".'
    )


def _stand_in_translation(module, monkeypatch):
    from conftest import detect_test_languages

    from litmus.side_by_side import translate_pages

    monkeypatch.setattr(
        module,
        "translate_pages",
        functools.partial(
            translate_pages,
            detect=detect_test_languages,
            translator_for=Fake,
            software=[("LITMUS", "test")],
        ),
    )


def test_the_conversations_of_a_chat_export_are_listed_and_written_out(
    page, chats_pdf, monkeypatch
):
    tab, root, _, module = page
    _stand_in_translation(module, monkeypatch)
    tab._translate_lang_codes["Spanish"] = "es"
    # The list is made unless it is turned off; each on its own when asked.
    assert tab.list_conversations_var.get() and not tab.split_conversations_var.get()
    tab.split_conversations_var.set(True)
    tab._add_translate_paths([chats_pdf])
    tab._translate_files_in_thread()
    _settle(root)
    folder = chats_pdf.parent / "chats translation"
    assert (folder / "chats.en.pdf").exists()
    assert (folder / "chats.en.conversations.xlsx").exists()
    each = folder / "conversations"
    names = sorted(p.name for p in each.iterdir())
    assert names[0] == "001 +15550100 Hans Brandt, owner_01 Alex Morgan (owner).pdf"
    assert names[-1] == "conversations.xlsx" and len(names) == 7
    listing = (folder / "chats.en.txt").read_text(encoding="utf-8")
    assert "════ Conversation 3: +15550123 Lena Fischer" in listing
    marks = " (with bookmarks)" if module.bookmarks.available() else ""
    assert (
        f" 4 conversations found: listed at the front of chats.en.pdf{marks} and "
        "in chats.en.conversations.xlsx; the 3 with foreign-language text are "
        "each written on their own in the folder conversations ("
    ) in _output(tab)
    # Run again, what it wrote is asked about before it is replaced.
    assert {p.name for p in tab._outputs_of(chats_pdf)} >= {
        "chats.en.conversations.xlsx",
        "conversations",
    }


def test_the_pdf_is_kept_when_its_bookmarks_cannot_be_added(
    page, chats_pdf, monkeypatch
):
    tab, root, _, module = page
    _stand_in_translation(module, monkeypatch)
    tab._translate_lang_codes["Spanish"] = "es"

    def fails(*args, **kwargs):
        raise RuntimeError("The file has more parts than can be read.")

    monkeypatch.setattr(module.bookmarks, "available", lambda: True)
    monkeypatch.setattr(module.bookmarks, "add", fails)
    tab._translate_files_worker([chats_pdf], set())
    _settle(root)
    folder = chats_pdf.parent / "chats translation"
    assert (folder / "chats.en.pdf").exists()
    assert (folder / "chats.en.conversations.xlsx").exists()
    said = _output(tab)
    assert (
        'Written to chats.en.pdf, in the folder "chats translation". Its '
        "bookmarks could not be added ("
    ) in said
    assert "The file has more parts than can be read.)." in said
    # And the list is not said to have bookmarks.
    assert said.endswith(
        " 4 conversations found: listed at the front of chats.en.pdf and in "
        "chats.en.conversations.xlsx."
    )


def test_a_chat_export_is_written_as_before_with_both_boxes_cleared(
    page, chats_pdf, monkeypatch
):
    tab, root, _, module = page
    _stand_in_translation(module, monkeypatch)
    tab._translate_lang_codes["Spanish"] = "es"
    tab.list_conversations_var.set(False)
    tab._add_translate_paths([chats_pdf])
    tab._translate_files_worker([chats_pdf], set())
    _settle(root)
    folder = chats_pdf.parent / "chats translation"
    assert (folder / "chats.en.pdf").exists()
    assert not (folder / "chats.en.conversations.xlsx").exists()
    assert not (folder / "conversations").exists()
    assert "Conversation" not in (folder / "chats.en.txt").read_text(encoding="utf-8")
    assert "conversations" not in _output(tab)


def test_a_file_with_no_conversations_says_so_when_asked_to_write_them_out(
    page, report_pdf, monkeypatch
):
    tab, root, _, module = page
    _stand_in_translation(module, monkeypatch)
    tab._translate_lang_codes["Spanish"] = "es"
    tab.split_conversations_var.set(True)
    tab._add_translate_paths([report_pdf])
    tab._translate_files_worker([report_pdf], set())
    _settle(root)
    folder = report_pdf.parent / "report translation"
    assert (folder / "report.en.pdf").exists()
    assert not (folder / "conversations").exists()
    assert not (folder / "report.en.conversations.xlsx").exists()
    assert _output(tab).endswith(
        'Written to report.en.pdf, in the folder "report translation". No '
        "conversations were found in it to write on their own: nothing in it "
        "starts with a line naming the participants."
    )


def _web_box(number, member):
    return (
        f"<table><tr><td>{number}</td><td><div><b>Start Time:</b> 3/{number}/2021 "
        "9:15:07 AM(UTC+0)</div><div><b>Participants:</b></div>"
        f"<div>owner_01</div><div>{member}</div></td></tr></table>"
    )


WEB_PAGE = (
    "<html><head><meta charset='utf-8'><style>p { color: red }</style></head><body>"
    "<img src='logo.png'>"
    + _web_box(1, "Karim Haddad")
    + "<div>From: 20481375 Karim Haddad</div><div>مرحبا</div>"
    "<div>3/4/2021 9:15:07 AM(UTC+0)</div>"
    "<div class='src'><b>Source Info:</b><br>made-up.zip/data/chats.db : 0x1A2B3</div>"
    + _web_box(2, "Hans Brandt")
    + "<div>From: hans_b Hans Brandt</div><div>OK, see you there.</div></body></html>"
)


def _stand_in_web_translation(module, monkeypatch):
    from litmus import webreport

    monkeypatch.setattr(
        module.webreport,
        "translate",
        functools.partial(
            webreport.translate,
            translator_for=Fake,
            detect=lambda *_, **__: [("en", 0.99)],
        ),
    )


def _stand_in_browser(module, monkeypatch, pdf=None, fails=None):
    """A browser for the page to find: it "prints" by handing over ``pdf``."""
    import shutil
    from pathlib import Path

    monkeypatch.setattr(module.webpage, "find_browser", lambda: Path("a-browser"))

    def print_to_pdf(page, out, **_):
        if fails is not None:
            raise RuntimeError(fails)
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pdf, out)
        return module.webpage.Printed(Path(out), "Stand-in Browser 1.0")

    monkeypatch.setattr(module.webpage, "print_to_pdf", print_to_pdf)


def test_a_report_saved_as_a_web_page_is_copied_with_its_english_in_it(
    page, monkeypatch
):
    tab, root, tmp_path, module = page
    _stand_in_web_translation(module, monkeypatch)

    def no_browser():
        raise AssertionError("no browser is looked for unless a PDF is asked for")

    monkeypatch.setattr(module.webpage, "find_browser", no_browser)
    src = tmp_path / "chat.html"
    src.write_text(WEB_PAGE, encoding="utf-8")
    assert {p.name for p in tab._outputs_of(src)} == {
        "chat.ocr.txt",
        "chat.en.docx",
        "chat.en.html",
        "pictures",
        "chat.en.txt",
        "chat.en.conversations.xlsx",
    }
    tab._translate_files_worker([src], set())
    _settle(root)
    folder = tmp_path / "chat translation"
    assert sorted(p.name for p in folder.iterdir()) == [
        "chat.en.conversations.xlsx",
        "chat.en.docx",
        "chat.en.html",
        "chat.en.txt",
        "chat.ocr.txt",
    ]
    copy = (folder / "chat.en.html").read_text(encoding="utf-8-sig")
    # The page as it was, the English under what it translates, and every
    # address in it leading back to where the page is.
    assert '<span class="litmus-n">1</span>&lt;ar: مرحبا&gt;</span></div>' in copy
    assert "<div>From: 20481375 Karim Haddad</div>" in copy
    assert '<img src="../logo.png">' in copy
    assert 'id="litmus-c2"' in copy and "Conversations (2)" in copy
    # Without the files the message was read from, which the box is ticked for.
    assert "chats.db" not in copy and "<div class='src'>" not in copy
    listing = (folder / "chat.en.txt").read_text(encoding="utf-8")
    assert "File: chat.html\nSHA-256: " in listing
    assert "Left out: the Source Info block of 1 message(s) (the files" in listing
    assert "[1] Arabic\n    Original: مرحبا\n    English:  <ar: مرحبا>" in listing
    # The text as it was read: no markup, no styles.
    read = (folder / "chat.ocr.txt").read_text(encoding="utf-8").splitlines()
    assert read[:3] == ["1", "Start Time: 3/1/2021 9:15:07 AM(UTC+0)", "Participants:"]
    assert "p { color: red }" not in read and "Source Info:" not in read
    assert _output(tab) == (
        "Found:\n\nchat.html: 1 foreign-language passage(s) in 1 of 2 "
        "conversation(s). Translated 1 of Arabic. Written to chat.en.html, in the "
        'folder "chat translation". Left out of it: the Source Info block of 1 '
        "message(s). It starts with a list of its 2 conversations, which is also "
        "in chat.en.conversations.xlsx."
    )
    assert tab.translate_status_var.get().startswith("Done: translated 1, extracted 1")
    # With every extra copy cleared, the copy of the page is all there is.
    for variable in (
        tab.word_copy_var,
        tab.text_listing_var,
        tab.extracted_text_var,
        tab.list_conversations_var,
    ):
        variable.set(False)
    assert {p.name for p in tab._outputs_of(src)} == {"chat.en.html", "pictures"}
    # With its box cleared, the copy has every Source Info block of the page.
    tab.web_without_sources_var.set(False)
    tab._translate_files_worker([src], set())
    _settle(root)
    copy = (folder / "chat.en.html").read_text(encoding="utf-8-sig")
    assert "<br>made-up.zip/data/chats.db : 0x1A2B3</div>" in copy
    assert "Left out" not in _output(tab)


def test_a_web_page_is_printed_as_a_pdf_when_that_is_asked_for(
    page, report_pdf, monkeypatch
):
    from litmus.side_by_side import sha256_of

    tab, root, tmp_path, module = page
    _stand_in_translation(module, monkeypatch)
    _stand_in_browser(module, monkeypatch, pdf=report_pdf)
    tab._translate_lang_codes["Spanish"] = "es"
    tab.web_as_pdf_var.set(True)
    src = tmp_path / "chat.html"
    src.write_text(WEB_PAGE, encoding="utf-8")
    # Asked about before a second run replaces it.
    assert "chat.printed.pdf" in {p.name for p in tab._outputs_of(src)}
    assert "chat.en.html" not in {p.name for p in tab._outputs_of(src)}
    tab._translate_files_worker([src], set())
    _settle(root)
    folder = tmp_path / "chat translation"
    assert sorted(p.name for p in folder.iterdir()) == [
        "chat.en.docx",
        "chat.en.pdf",
        "chat.en.txt",
        "chat.ocr.txt",
        "chat.printed.pdf",
    ]
    # What is recorded is the file that was handed over, and what printed it.
    listing = (folder / "chat.en.txt").read_text(encoding="utf-8")
    assert f"File: chat.html\nSHA-256: {sha256_of(src)}\n" in listing
    assert (
        "Printed as pages by Stand-in Browser 1.0: chat.printed.pdf, SHA-256 "
        f"{sha256_of(folder / 'chat.printed.pdf')}"
    ) in listing
    assert "[1] Spanish" in listing
    assert _output(tab).endswith(
        "Printed as pages by Stand-in Browser 1.0 (chat.printed.pdf). Written to "
        'chat.en.pdf, in the folder "chat translation".'
    )
    assert _output(tab).startswith("Found:\n\nchat.html: Foreign-language text on")


def test_a_web_page_that_cannot_be_printed_is_copied_instead(page, monkeypatch):
    tab, root, tmp_path, module = page
    _stand_in_web_translation(module, monkeypatch)
    _stand_in_browser(module, monkeypatch, fails="Policy does not allow this.")
    tab.web_as_pdf_var.set(True)
    src = tmp_path / "chat.html"
    src.write_text(WEB_PAGE, encoding="utf-8")
    tab._translate_files_worker([src], set())
    _settle(root)
    folder = tmp_path / "chat translation"
    assert (folder / "chat.en.html").exists() and not (folder / "chat.en.pdf").exists()
    said = _output(tab)
    assert "It is a copy of the page and not a PDF: it could not be printed as" in said
    assert "Policy does not allow this.)." in said
    # With no browser at all it says so, and still writes the copy.
    monkeypatch.setattr(module.webpage, "find_browser", lambda: None)
    assert "chat.en.html" in {p.name for p in tab._outputs_of(src)}
    tab._translate_files_worker([src], set())
    _settle(root)
    assert _output(tab).endswith(
        "It is a copy of the page and not a PDF: no browser was found to print it "
        "as pages (Microsoft Edge or Google Chrome)."
    )


def test_a_web_page_can_be_written_as_a_reading_copy(page):
    tab, root, tmp_path, module = page
    tab.pdf_output_var.set(module.READING_COPY)
    src = tmp_path / "chat.html"
    src.write_text(WEB_PAGE, encoding="utf-8")
    tab._translate_files_worker([src], set())
    _settle(root)
    folder = tmp_path / "chat translation"
    assert sorted(p.name for p in folder.iterdir()) == [
        "chat.en.docx",
        "chat.en.txt",
        "chat.ocr.txt",
    ]
    assert "<ar: مرحبا>" in (folder / "chat.en.txt").read_text(encoding="utf-8")
    assert tab.translate_status_var.get().startswith("Done: translated 1")


def test_a_folder_of_chat_text_files_is_translated_as_one_page(page, monkeypatch):
    tab, root, tmp_path, module = page
    _stand_in_web_translation(module, monkeypatch)
    folder = tmp_path / "chats"
    folder.mkdir()
    (folder / "chat-1.txt").write_text(
        "Participants: 20481375 Karim Haddad, owner_01\n\n"
        "From: 20481375 Karim Haddad\nمرحبا\n",
        encoding="utf-8",
    )
    (folder / "chat-2.txt").write_text(
        "From: hans_b Hans Brandt\nOK, see you there.\n", encoding="utf-8"
    )
    (folder / "chat-3.txt").write_bytes("старая кодировка".encode("cp1251"))
    before = sorted(p.name for p in folder.iterdir())
    # The folder is one entry, and what it would write is known beforehand.
    tab._add_translate_paths([folder])
    assert tab.translate_files_var.get() == "1 file(s): chats (folder)"
    assert {p.name for p in tab._outputs_of(folder)} == {
        "chats.html",
        "chats.ocr.txt",
        "chats.en.docx",
        "chats.en.html",
        "pictures",
        "chats.en.txt",
        "chats.en.conversations.xlsx",
    }
    tab._translate_files_worker([folder], set())
    _settle(root)
    # Everything is in one folder beside the one that was added, which is
    # itself as it was.
    out = tmp_path / "chats translation"
    assert sorted(p.name for p in out.iterdir()) == [
        "chats.en.conversations.xlsx",
        "chats.en.docx",
        "chats.en.html",
        "chats.en.txt",
        "chats.html",
        "chats.ocr.txt",
    ]
    assert sorted(p.name for p in folder.iterdir()) == before
    together = (out / "chats.html").read_text(encoding="utf-8-sig")
    assert "<div><b>File:</b> chat-2.txt</div>" in together
    copy = (out / "chats.en.html").read_text(encoding="utf-8-sig")
    assert '<span class="litmus-n">1</span>&lt;ar: مرحبا&gt;</span></div>' in copy
    assert "Conversations (2)" in copy and "<td>chat-1.txt</td>" in copy
    assert _output(tab) == (
        "Found:\n\nchats: 2 text file(s) put together as chats.html. 1 "
        "foreign-language passage(s) in 1 of 2 conversation(s). Translated 1 of "
        'Arabic. Written to chats.en.html, in the folder "chats translation". It '
        "starts with a list of its 2 conversations, which is also in "
        "chats.en.conversations.xlsx.\n\nSkipped:\n\nchat-3.txt, in the folder "
        "chats: chat-3.txt is not saved as UTF-8 text, so its characters cannot "
        "be read reliably (it may be in an older Cyrillic, Arabic or Chinese "
        "encoding). Open it in Notepad, choose Save As with the encoding set to "
        "UTF-8, and add it again."
    )
    # A folder with nothing to put together is passed over, and says so.
    empty = tmp_path / "pictures only"
    empty.mkdir()
    assert tab._outputs_of(empty) == []
    tab._translate_files_worker([empty], set())
    _settle(root)
    assert _output(tab) == (
        'Skipped:\n\nThe folder "pictures only" has no reports to put together: '
        "no web pages or PDFs in it or in the folders inside it, and no text "
        "files."
    )
    assert not (tmp_path / "pictures only translation").exists()


def test_exports_made_one_at_a_time_are_translated_as_one_report(page, monkeypatch):
    tab, root, tmp_path, module = page
    _stand_in_web_translation(module, monkeypatch)
    handed = []
    monkeypatch.setattr(
        module.webreport,
        "read_pictures",
        lambda page, **_: handed.extend(p.path for p in page.pictures),
    )
    # Each export is a folder of its own: its report, and what the report shows.
    folder = tmp_path / "Exports"
    for name in ("Chat 1", "Chat 2"):
        (folder / name / "files").mkdir(parents=True)
        (folder / name / "files" / "21.png").write_bytes(
            b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
        )
        (folder / name / "Report.html").write_text(
            WEB_PAGE.replace("logo.png", "files/21.png"), encoding="utf-8"
        )
    before = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*"))
    tab._add_translate_paths([folder])
    assert tab.translate_files_var.get() == "1 file(s): Exports (folder)"
    assert {p.name for p in tab._outputs_of(folder)} == {
        "Exports.html",
        "Exports.ocr.txt",
        "Exports.en.docx",
        "Exports.en.html",
        "pictures",
        "Exports.en.txt",
        "Exports.en.conversations.xlsx",
    }
    tab._translate_files_worker([folder], set())
    _settle(root)
    out = tmp_path / "Exports translation"
    assert sorted(p.name for p in out.iterdir()) == [
        "Exports.en.conversations.xlsx",
        "Exports.en.docx",
        "Exports.en.html",
        "Exports.en.txt",
        "Exports.html",
        "Exports.ocr.txt",
    ]
    # The exports are as they were, and the pictures of each were found there.
    assert sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")) == before
    assert handed == [
        folder / "Chat 1" / "files" / "21.png",
        folder / "Chat 2" / "files" / "21.png",
    ]
    copy = (out / "Exports.en.html").read_text(encoding="utf-8-sig")
    # One list for the conversations of every export, each under its members.
    assert "Conversations (4)" in copy
    assert copy.count("&lt;ar: مرحبا&gt;") == 2
    assert "<b>Conversation 3 of 4: owner_01, Karim Haddad</b>" in copy
    assert '<img src="../Exports/Chat%202/files/21.png">' in copy
    assert "Report 2 of 2 · Chat 2/Report.html · SHA-256 " in copy
    assert _output(tab) == (
        "Found:\n\nExports: 2 report(s) saved as web pages put together as "
        "Exports.html. 2 foreign-language passage(s) in 2 of 4 conversation(s). "
        "Translated 2 of Arabic. Pictures: 2 in the report's folder, 0 read, 0 "
        "with foreign-language text. 2 small one(s) the page shows were not "
        'read. Written to Exports.en.html, in the folder "Exports translation". '
        "Left out of it: the Source Info block of 2 "
        "message(s). It starts with a list of its 4 conversations, which is also "
        "in Exports.en.conversations.xlsx."
    )


def test_pdfs_made_one_at_a_time_are_translated_as_one_pdf(
    page, report_pdf, monkeypatch
):
    import shutil

    from conftest import detect_test_languages

    from litmus.side_by_side import translate_pages

    pypdf = pytest.importorskip("pypdf")
    tab, root, tmp_path, module = page
    monkeypatch.setattr(
        module,
        "translate_pages",
        functools.partial(
            translate_pages,
            detect=detect_test_languages,
            translator_for=Fake,
            software=[("LITMUS", "test")],
        ),
    )
    tab._translate_lang_codes["Spanish"] = "es"
    folder = tmp_path / "case" / "Exports"
    for name in ("Chat 1", "Chat 2"):
        (folder / name).mkdir(parents=True)
        shutil.copyfile(report_pdf, folder / name / "Report.pdf")
    assert [p.name for p in tab._outputs_of(folder)][:2] == [
        "Exports.pdf",
        "Exports.sources.txt",
    ]
    tab._translate_files_worker([folder], set())
    _settle(root)
    out = tmp_path / "case" / "Exports translation"
    assert sorted(p.name for p in out.iterdir()) == [
        "Exports.en.docx",
        "Exports.en.pdf",
        "Exports.en.txt",
        "Exports.ocr.txt",
        "Exports.pdf",
        "Exports.sources.txt",
    ]
    assert sorted(p.name for p in folder.iterdir()) == ["Chat 1", "Chat 2"]
    assert len(pypdf.PdfReader(str(out / "Exports.pdf")).pages) == 6
    assert _output(tab) == (
        "Found:\n\nExports: 2 PDF report(s) put together as Exports.pdf (which "
        "pages are whose is in Exports.sources.txt). Foreign-language text on 4 "
        "of 6 page(s). Translated 2 passage(s) of Spanish. No language pack for "
        "French: marked, not translated. Written to Exports.en.pdf, in the folder "
        '"Exports translation".'
    )


def test_a_new_copy_writes_the_translation_and_little_else(page, monkeypatch):
    """What is ticked as LITMUS arrives, and where the rest is kept."""
    tab, root, tmp_path, module = page
    tab.apply_settings({})
    assert tab.get_settings() == {
        "keep_original": False,
        "pdf_output": module.SIDE_BY_SIDE,
        "read_pictures": False,
        "word_copy": False,
        "text_listing": True,
        "extracted_text": False,
        "list_conversations": True,
        "split_conversations": False,
        "web_as_pdf": False,
        "web_without_sources": True,
    }
    # The rest is out of the way until it is asked for.
    assert tab._advanced.expanded is False
    assert not tab._advanced.body.winfo_ismapped()
    tab._advanced.toggle()
    _settle(root)
    assert tab._advanced.body.winfo_ismapped()
    # A web page then leaves its copy, its listing and its list: no more.
    _stand_in_web_translation(module, monkeypatch)
    src = tmp_path / "chat.html"
    src.write_text(WEB_PAGE, encoding="utf-8")
    tab._translate_files_worker([src], set())
    _settle(root)
    assert sorted(p.name for p in (tmp_path / "chat translation").iterdir()) == [
        "chat.en.conversations.xlsx",
        "chat.en.html",
        "chat.en.txt",
    ]


def test_settings_are_remembered(page):
    tab, _, _, module = page
    tab.apply_settings(
        {
            "keep_original": True,
            "pdf_output": module.READING_COPY,
            "read_pictures": True,
            "word_copy": False,
            "text_listing": False,
            "extracted_text": False,
            "list_conversations": False,
            "split_conversations": True,
            "web_as_pdf": True,
            "web_without_sources": False,
        }
    )
    assert tab.get_settings() == {
        "keep_original": True,
        "pdf_output": module.READING_COPY,
        "read_pictures": True,
        "word_copy": False,
        "text_listing": False,
        "extracted_text": False,
        "list_conversations": False,
        "split_conversations": True,
        "web_as_pdf": True,
        "web_without_sources": False,
    }
    # A copy that has never saved the newer settings keeps the defaults.
    tab.apply_settings({})
    assert tab.get_settings()["web_as_pdf"] is False
    assert tab.get_settings()["web_without_sources"] is True
    assert tab.get_settings()["read_pictures"] is False
    assert tab.get_settings()["list_conversations"] is True
    assert tab.get_settings()["split_conversations"] is False
    # Of the extra copies, only the listing is written unless asked for.
    assert tab.get_settings()["text_listing"] is True
    assert tab.get_settings()["word_copy"] is False
    assert tab.get_settings()["extracted_text"] is False


def test_time_left_reads_in_words(page):
    _, _, _, module = page
    assert module._duration(40) == "about 40 sec"
    assert module._duration(720) == "about 12 min"
    assert module._duration(7500) == "about 2 h 5 min"
