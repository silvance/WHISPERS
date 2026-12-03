"""A web page from a report: printed as pages by a browser, or read as text."""

import os
import stat
import sys
from pathlib import Path

import pytest

from whispers import webpage
from whispers.transcription import CancelledError

# A made-up page set out as a chat report sets one out.
PAGE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Made-up report</title>
<style>
.bubble { background: #1e90e0; color: #fff; padding: 12px 24px; width: 430px; }
.bubble div { margin: 0 0 28px 0; }
.src { margin: 12px 0 28px 0; }
td { padding: 8px 60px 8px 0; }
</style>
<script>var hidden = "not for reading";</script></head>
<body><h2>Conversation - Instant Messages (2)</h2>
<div class="bubble"><div>From: +15550100 Hans Brandt</div>
<div>El convoy sali&oacute; de la base a las seis y lleg&oacute; al r&iacute;o al mediod&iacute;a.</div>
<div><b>3/4/2021</b> 9:15:07 AM(UTC+0)</div></div>
<div class="src">Source Info:<br>made-up.zip/data/chats.db : 0x1A2B3</div>
<table><tr><td>From: owner_01 Alex Morgan</td><td>OK, see you   there.</td></tr></table>
<noscript>needs a script</noscript>
</body></html>
"""
SPANISH = "El convoy salió de la base a las seis y llegó al río al mediodía."


def test_a_report_saved_as_a_web_page_is_known_by_its_name():
    assert webpage.is_webpage("Report.HTML") and webpage.is_webpage(Path("a/b.htm"))
    assert not webpage.is_webpage("report.pdf") and not webpage.is_webpage("notes.txt")


def test_the_text_of_a_page_comes_a_piece_to_a_line_in_its_own_order(tmp_path):
    page = tmp_path / "report.html"
    page.write_text(PAGE, encoding="utf-8")
    assert webpage.page_text(page).splitlines() == [
        "Conversation - Instant Messages (2)",
        "From: +15550100 Hans Brandt",
        SPANISH,
        "3/4/2021 9:15:07 AM(UTC+0)",
        "Source Info:",
        "made-up.zip/data/chats.db : 0x1A2B3",
        "From: owner_01 Alex Morgan",
        "OK, see you there.",
    ]


def test_a_page_is_read_in_the_character_set_it_names(tmp_path):
    page = tmp_path / "old.html"
    page.write_bytes(
        b'<html><head><meta http-equiv="Content-Type" content="text/html; '
        b'charset=gb2312"></head><body><p>'
        + "明天见".encode("gb2312")
        + b"</p></body></html>"
    )
    assert webpage.page_text(page) == "明天见"
    # The mark a UTF-8 file can start with is not a passage of the page.
    page.write_bytes(
        b"\xef\xbb\xbf<html><head><meta charset='utf-8'></head>"
        + "<body><p>明天见</p></body></html>".encode("utf-8")
    )
    assert webpage.page_text(page) == "明天见"
    assert webpage.decoded(page.read_bytes()).startswith("<html>")
    # One that names none is taken as UTF-8, and a wrong byte does not stop it.
    page.write_bytes("<p>明天见</p>".encode("utf-8") + b"<p>\xff ok</p>")
    assert webpage.page_text(page).splitlines()[0] == "明天见"


def test_the_browser_is_given_no_network_and_a_profile_of_its_own(tmp_path):
    page = tmp_path / "a report.html"
    page.write_text(PAGE, encoding="utf-8")
    command = webpage.print_command(
        "msedge.exe", page, tmp_path / "out.pdf", tmp_path / "profile", ["--extra"]
    )
    assert command[0] == "msedge.exe" and command[1] == "--headless"
    assert f"--print-to-pdf={tmp_path / 'out.pdf'}" in command
    assert f"--user-data-dir={tmp_path / 'profile'}" in command
    # Nothing it or the page asks for can be reached.
    assert "--proxy-server=http://127.0.0.1:9" in command
    assert "--host-resolver-rules=MAP * ~NOTFOUND" in command
    assert "--disable-background-networking" in command
    assert "--disable-component-update" in command
    # The page is named as a file on this machine, spaces and all.
    assert command[-1] == page.resolve().as_uri()
    assert command[-1].startswith("file://") and "a%20report.html" in command[-1]
    assert command[-2] == "--extra"


def test_edge_is_found_where_windows_keeps_it(tmp_path, monkeypatch):
    for name in (
        "ProgramFiles(x86)",
        "ProgramFiles",
        "LOCALAPPDATA",
        webpage.ENV_BROWSER,
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(webpage.shutil, "which", lambda name: None)
    assert webpage.find_browser() is None
    programs = tmp_path / "Program Files (x86)"
    chrome = programs / "Google" / "Chrome" / "Application" / "chrome.exe"
    chrome.parent.mkdir(parents=True)
    chrome.write_bytes(b"")
    monkeypatch.setenv("ProgramFiles(x86)", str(programs))
    assert webpage.find_browser() == chrome
    # Edge before Chrome: it is on every Windows machine.
    edge = programs / "Microsoft" / "Edge" / "Application" / "msedge.exe"
    edge.parent.mkdir(parents=True)
    edge.write_bytes(b"")
    assert webpage.find_browser() == edge
    # Its version is the name of the folder its files are in.
    assert webpage.browser_name(edge) == "Microsoft Edge (version not recorded)"
    (edge.parent / "131.0.2903.86").mkdir()
    (edge.parent / "99.0.1150.30").mkdir()
    (edge.parent / "SetupMetrics").mkdir()
    assert webpage.browser_name(edge) == "Microsoft Edge 131.0.2903.86"
    # Another can be named outright, and one that is not there is not used.
    monkeypatch.setenv(webpage.ENV_BROWSER, str(chrome))
    assert webpage.find_browser() == chrome
    monkeypatch.setenv(webpage.ENV_BROWSER, str(tmp_path / "gone.exe"))
    assert webpage.find_browser() is None


def test_with_no_browser_the_page_is_not_printed(tmp_path, monkeypatch):
    monkeypatch.setattr(webpage, "find_browser", lambda: None)
    with pytest.raises(RuntimeError, match="No browser was found"):
        webpage.print_to_pdf(tmp_path / "report.html", tmp_path / "out.pdf")


def _stand_in(tmp_path, body):
    """A program that takes a browser's place: ``body`` is what it does."""
    if os.name == "nt":
        pytest.skip("the stand-in browser is a script, which Windows will not start")
    program = tmp_path / "browser"
    program.write_text(
        f"#!{sys.executable}\nimport sys, time\n"
        "out = [a.split('=', 1)[1] for a in sys.argv if a.startswith('--print-to-pdf=')][0]\n"
        "profile = [a.split('=', 1)[1] for a in sys.argv if a.startswith('--user-data-dir=')][0]\n"
        f"{body}\n",
        encoding="utf-8",
    )
    program.chmod(program.stat().st_mode | stat.S_IXUSR)
    return program


def test_the_printed_page_appears_whole_and_the_profile_is_removed(tmp_path):
    page = tmp_path / "report.html"
    page.write_text(PAGE, encoding="utf-8")
    browser = _stand_in(
        tmp_path,
        "import os; os.makedirs(profile); open(profile + '/kept', 'w').write(sys.argv[-1])\n"
        "open(out, 'wb').write(b'%PDF-1.4 the page')\n"
        "open(profile + '/../../where.txt', 'w').write(profile)",
    )
    out = tmp_path / "folder" / "report.printed.pdf"
    printed = webpage.print_to_pdf(page, out, browser=browser)
    assert printed.pdf == out and out.read_bytes() == b"%PDF-1.4 the page"
    assert printed.by == "browser (version not recorded)"
    # Nothing unfinished beside it, and nothing of the page left in a profile.
    assert [p.name for p in out.parent.iterdir()] == ["report.printed.pdf"]
    assert not list(Path(out.parent.parent).glob("**/kept"))


def test_a_browser_that_prints_nothing_is_reported_with_what_it_said(tmp_path):
    page = tmp_path / "report.html"
    page.write_text(PAGE, encoding="utf-8")
    browser = _stand_in(tmp_path, "print('Policy does not allow this.'); sys.exit(3)")
    with pytest.raises(RuntimeError) as raised:
        webpage.print_to_pdf(page, tmp_path / "out.pdf", browser=browser)
    assert "did not print report.html (it ended with code 3)" in str(raised.value)
    assert "It said: Policy does not allow this." in str(raised.value)
    assert not (tmp_path / "out.pdf").exists()


def test_a_browser_that_does_not_finish_is_stopped(tmp_path):
    page = tmp_path / "report.html"
    page.write_text(PAGE, encoding="utf-8")
    browser = _stand_in(tmp_path, "time.sleep(60)")
    with pytest.raises(RuntimeError, match="had not printed report.html"):
        webpage.print_to_pdf(page, tmp_path / "out.pdf", browser=browser, timeout=0.5)
    with pytest.raises(CancelledError):
        webpage.print_to_pdf(
            page, tmp_path / "out.pdf", browser=browser, cancelled=lambda: True
        )
    assert not list(tmp_path.glob("*.pdf"))


@pytest.mark.skipif(
    not (
        os.environ.get("WHISPERS_REQUIRE_BROWSER")
        or os.environ.get(webpage.ENV_BROWSER)
    ),
    reason="needs a real browser: set WHISPERS_REQUIRE_BROWSER=1 or WHISPERS_BROWSER",
)
def test_a_real_browser_prints_a_page_that_reads_as_the_report_did(tmp_path):
    """Run where a browser is known to be: the Windows job, with Edge."""
    pytest.importorskip("pypdfium2")
    from whispers.passages import read_pdf

    page = tmp_path / "made-up chat.html"
    page.write_text(PAGE, encoding="utf-8")
    browser = webpage.find_browser()
    assert browser is not None, "no browser was found on this machine"
    # As root on Linux a browser will not start without this; nowhere else.
    extra = ["--no-sandbox"] if hasattr(os, "geteuid") and os.geteuid() == 0 else []
    printed = webpage.print_to_pdf(
        page,
        tmp_path / "out" / "chat.printed.pdf",
        browser=browser,
        timeout=180,
        extra=extra,
    )
    print(f"printed by {printed.by}: {printed.pdf.stat().st_size} bytes")
    assert printed.pdf.read_bytes().startswith(b"%PDF")
    said = [p for sheet in read_pdf(printed.pdf) for p in sheet.passages]
    texts = [p.text for p in said]
    assert "Conversation - Instant Messages (2)" in texts
    assert SPANISH in texts
    # The line that says who is a passage of its own, as in a report's PDF.
    sender = next(p for p in said if p.text == "From: +15550100 Hans Brandt")
    assert sender.who
    # No header or footer of the browser's own: no date, no path of the file.
    assert not any("made-up chat.html" in text or "file://" in text for text in texts)
