"""A web page from a report: as pages, or as text.

A forensic tool can write a report as a web page (Cellebrite: HTML) as well as
a PDF, and now and then the PDF is the poorer copy: one export drew every chat
bubble with its sender and its time and left out what was said, because the
machine that made it had no font for the language.

A page is turned into a PDF by the browser that is already on the machine
(Microsoft Edge on Windows), run without a window. The result is the page as
a reader of it sees it, with its text in it, and goes through everything a
PDF does. Nothing is added to LITMUS for this, and nothing leaves the
machine: the browser is started with its own network use off and with every
address pointed at nothing, so neither it nor the page can fetch or send
anything (see :func:`print_command`).

Where no browser can be used, the page's text is still read, in the order
the page gives it (:func:`page_text`).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import List, Optional, Sequence, Tuple, Union

from .resources import env_setting
from .transcription import CancelCallback, CancelledError

PathLike = Union[str, Path]

EXTENSIONS = (".html", ".htm")
# Names another browser, for a machine where the usual ones are elsewhere.
ENV_BROWSER = "LITMUS_BROWSER"
# A page of thousands of messages takes a while to lay out; one that has not
# printed after this long is not going to.
PRINT_TIMEOUT = 1800.0

# Where the browsers that can print without a window are installed on Windows,
# under Program Files or a user's own programs. Edge first: it is on every
# Windows machine.
_WINDOWS_BROWSERS = (
    ("Microsoft Edge", ("Microsoft", "Edge", "Application", "msedge.exe")),
    ("Google Chrome", ("Google", "Chrome", "Application", "chrome.exe")),
)
_WINDOWS_ROOTS = ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")
_OTHER_BROWSERS = (
    ("Microsoft Edge", "microsoft-edge"),
    ("Google Chrome", "google-chrome"),
    ("Chromium", "chromium"),
    ("Chromium", "chromium-browser"),
)
_VERSION = re.compile(r"^\d+(?:\.\d+){2,3}$")


def is_webpage(path: PathLike) -> bool:
    return Path(path).suffix.lower() in EXTENSIONS


@dataclass
class Printed:
    """A page as the browser printed it: the PDF, and what printed it."""

    pdf: Path
    by: str


def find_browser() -> Optional[Path]:
    """A browser on this machine that can print a page without a window."""
    # Under the name an earlier version gave it too (WHISPERS_BROWSER).
    named = (env_setting(ENV_BROWSER) or "").strip()
    if named:
        return Path(named) if Path(named).is_file() else None
    for root in _WINDOWS_ROOTS:
        base = os.environ.get(root, "").strip()
        if not base:
            continue
        for _, parts in _WINDOWS_BROWSERS:
            candidate = Path(base).joinpath(*parts)
            if candidate.is_file():
                return candidate
    if os.name != "nt":
        for _, command in _OTHER_BROWSERS:
            found = shutil.which(command)
            if found:
                return Path(found)
    return None


def browser_name(browser: PathLike) -> str:
    """What to call a browser in a record of what was done: its name and version.

    The version is the browser's own: Edge and Chrome keep their files in a
    folder named for it, beside the program. Where it cannot be had that
    way, the name stands alone and says so.
    """
    path = Path(browser)
    name = path.stem
    for known, parts in _WINDOWS_BROWSERS:
        if path.name.lower() == parts[-1]:
            name = known
    for known, command in _OTHER_BROWSERS:
        if path.name == command:
            name = known
    try:
        versions = sorted(
            (
                child.name
                for child in path.parent.iterdir()
                if _VERSION.match(child.name)
            ),
            key=lambda text: [int(part) for part in text.split(".")],
        )
    except OSError:
        versions = []
    if versions:
        return f"{name} {versions[-1]}"
    return f"{name} (version not recorded)"


def print_command(
    browser: PathLike,
    page: PathLike,
    out: PathLike,
    profile: PathLike,
    extra: Sequence[str] = (),
) -> List[str]:
    """The command that has ``browser`` print ``page`` to the PDF ``out``.

    Run plainly, a browser looks for updates and reports to its maker as
    soon as it starts, and a page can ask for anything it names. Here it is
    given a proxy where nothing listens and told that no name resolves, so
    every request it or the page makes fails at once; a page read from disk
    is not a request. It also gets a profile of its own, in ``profile``,
    which the caller deletes: it must not share the one a person has open,
    and what it keeps of the page must not stay behind.
    """
    return [
        str(browser),
        "--headless",
        "--disable-gpu",
        "--no-pdf-header-footer",
        f"--print-to-pdf={out}",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-sync",
        "--disable-background-networking",
        "--disable-component-update",
        "--proxy-server=http://127.0.0.1:9",
        "--host-resolver-rules=MAP * ~NOTFOUND",
        *extra,
        Path(page).resolve().as_uri(),
    ]


def print_to_pdf(
    page: PathLike,
    out: PathLike,
    *,
    browser: Optional[PathLike] = None,
    timeout: float = PRINT_TIMEOUT,
    cancelled: Optional[CancelCallback] = None,
    extra: Sequence[str] = (),
) -> Printed:
    """Have a browser on this machine print ``page`` to the PDF ``out``.

    Raises RuntimeError, in words an operator can act on, when there is no
    browser, when it does not finish, or when it leaves no PDF. The file
    appears under its name only once it is whole.
    """
    program = Path(browser) if browser is not None else find_browser()
    if program is None:
        raise RuntimeError(
            "No browser was found to print the page with (Microsoft Edge or "
            "Google Chrome)."
        )
    target = Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    unfinished = target.with_name(target.stem + ".part.pdf")
    unfinished.unlink(missing_ok=True)
    name = browser_name(program)
    profile = Path(tempfile.mkdtemp(prefix="litmus-browser-"))
    said = profile / "said.txt"
    try:
        with open(said, "wb") as stream:
            process = subprocess.Popen(
                print_command(program, page, unfinished, profile / "profile", extra),
                stdin=subprocess.DEVNULL,
                stdout=stream,
                stderr=stream,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            deadline = time.monotonic() + timeout
            try:
                while process.poll() is None:
                    if cancelled is not None and cancelled():
                        raise CancelledError("Cancelled.")
                    if time.monotonic() > deadline:
                        raise RuntimeError(
                            f"{name} had not printed {Path(page).name} after "
                            f"{round(timeout / 60)} minute(s), and was stopped."
                        )
                    time.sleep(0.2)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=30)
        if not unfinished.is_file() or not unfinished.stat().st_size:
            reason = _last_words(said)
            raise RuntimeError(
                f"{name} did not print {Path(page).name} (it ended with code "
                f"{process.returncode})." + (f" It said: {reason}" if reason else "")
            )
        unfinished.replace(target)
    finally:
        unfinished.unlink(missing_ok=True)
        _remove(profile)
    return Printed(target, name)


def _last_words(said: Path) -> str:
    """The last line a browser wrote before it ended, if it wrote any."""
    try:
        lines = said.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    lines = [line.strip() for line in lines if line.strip()]
    return lines[-1][:300] if lines else ""


def _remove(folder: Path) -> None:
    """Delete the browser's profile; it can hold what the page said.

    Windows lets go of a program's files a moment after the program ends.
    """
    for _ in range(10):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(0.3)


# -- The page as text ------------------------------------------------------------

# Where one piece of text ends and the next begins.
_BLOCKS = frozenset(
    "address article aside blockquote br caption dd div dl dt figcaption figure "
    "footer form h1 h2 h3 h4 h5 h6 header hr li main nav ol p pre section table "
    "tbody td tfoot th thead title tr ul".split()
)
# What is not for reading.
_UNSEEN = frozenset("script style head noscript template svg".split())
_CHARSET = re.compile(
    rb"<meta[^>]+charset\s*=\s*[\"']?\s*([A-Za-z0-9_.:-]+)", re.IGNORECASE
)


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: List[str] = []
        self._line: List[str] = []
        self._unseen = 0

    def _end_line(self) -> None:
        text = " ".join("".join(self._line).split())
        if text:
            self.lines.append(text)
        self._line = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if tag in _UNSEEN:
            self._unseen += 1
        if tag in _BLOCKS:
            self._end_line()

    def handle_endtag(self, tag: str) -> None:
        if tag in _UNSEEN and self._unseen:
            self._unseen -= 1
        if tag in _BLOCKS:
            self._end_line()

    def handle_data(self, data: str) -> None:
        if not self._unseen:
            self._line.append(data)

    def close(self) -> None:
        super().close()
        self._end_line()


def decoded(data: bytes) -> str:
    """A page's bytes as text, by the character set it names for itself."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    named = _CHARSET.search(data[:4096])
    for charset in ([named.group(1).decode("ascii")] if named else []) + ["utf-8-sig"]:
        try:
            # The mark a UTF-8 file can start with is not part of the page.
            return data.decode(charset).lstrip("\ufeff")
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("utf-8", errors="replace").lstrip("\ufeff")


def page_text(path: PathLike) -> str:
    """The text of a web page, a line for each piece of it, in its own order.

    A message, its sender and its time are each a piece of their own where
    the page sets them apart, which a report does. Scripts and styles are
    not text. A page that builds what it shows with a script has little to
    read this way; it has to be printed (:func:`print_to_pdf`).
    """
    reader = _Reader()
    reader.feed(decoded(Path(path).read_bytes()))
    reader.close()
    return "\n".join(reader.lines)
