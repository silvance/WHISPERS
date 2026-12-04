"""LITMUS as an installed Windows program: what Setup and the build rely on.

Setup itself is built and exercised on a Windows runner (see
packaging/installer/test-install.ps1). These hold the parts together from
this side: the names Setup looks for, the identity it must keep from one
build to the next, and the files the build hands it.
"""

import re
import sys
from pathlib import Path

import pytest

from litmus import winapp
from litmus.version import __version__

ROOT = Path(__file__).resolve().parent.parent
ISS = (ROOT / "packaging" / "installer" / "litmus.iss").read_text(encoding="utf-8")
TEST_SCRIPT = (ROOT / "packaging" / "installer" / "test-install.ps1").read_text(
    encoding="utf-8"
)
WORKFLOW = (ROOT / ".github" / "workflows" / "release-bundles.yml").read_text(
    encoding="utf-8"
)
# Setup finds the copy to replace by this. Changing it would install a newer
# build beside the older one, as a different program. It must never change.
APP_ID = "8B2F6C1E-5D47-4A39-9E0B-7C3D1F4A6B25"

sys.path.insert(0, str(ROOT / "packaging"))


def _setting(name):
    (value,) = re.findall(rf"(?m)^{name}=(.*)$", ISS)
    return value.strip()


def test_setup_keeps_the_identity_it_finds_an_installed_copy_by():
    assert _setting("AppId") == "{{" + APP_ID + "}"
    # The same identity where Setup reads back what is installed, and where
    # the test on Windows looks for it.
    assert ISS.count(APP_ID) == 2
    assert f"{{{APP_ID}}}_is1" in TEST_SCRIPT


def test_setup_installs_for_the_machine_in_program_files():
    assert _setting("DefaultDirName") == r"{autopf}\LITMUS"
    assert _setting("PrivilegesRequired") == "admin"
    assert _setting("DisableDirPage") == "yes"
    assert _setting("ArchitecturesInstallIn64BitMode") == "x64compatible"
    # A Start menu entry for every user: what Windows search finds.
    assert r'Name: "{autoprograms}\LITMUS"; Filename: "{app}\LITMUS.exe"' in ISS


def test_an_update_clears_only_what_setup_itself_installed():
    section = ISS.split("[InstallDelete]")[1].split("[Files]")[0]
    removed = re.findall(r'Name: "([^"]+)"', section)
    # The models are inside _internal, beside the libraries. After them,
    # what a copy installed under the earlier name left: its program file
    # and the two shortcuts that started it.
    assert removed == [
        r"{app}\_internal",
        r"{app}\licenses",
        r"{app}\WHISPERS.exe",
        r"{autoprograms}\WHISPERS.lnk",
        r"{autodesktop}\WHISPERS.lnk",
    ]
    assert r'Source: "{#SourceDir}\_internal\litmus_assets\*"' in ISS
    # Never a pattern: the folder could be named on the command line.
    assert "*" not in "".join(removed)
    # And nothing of a user's: that is in their own AppData, which Setup
    # does not name anywhere but in what it tells them.
    for line in ISS.splitlines():
        if "userappdata" in line.lower() or "localappdata" in line.lower():
            raise AssertionError(f"Setup touches a user's data: {line}")


def test_the_program_holds_the_names_setup_looks_for():
    # Its own names, and the ones a copy from before the rename holds:
    # Setup replaces that copy too, and not while it is open.
    assert _setting("AppMutex").split(",") == list(
        winapp.RUNNING_NAMES + winapp.EARLIER_RUNNING_NAMES
    )
    assert winapp.EARLIER_RUNNING_NAMES == (
        "WHISPERS.Running",
        "Global\\WHISPERS.Running",
    )
    # Setup asks for the program to be closed; it does not close it itself.
    assert _setting("CloseApplications") == "no"
    assert '"LITMUS.Running"' in TEST_SCRIPT


def test_the_markers_are_only_made_on_windows():
    if sys.platform == "win32":
        assert winapp.mark_running() is True
    else:
        assert winapp.mark_running() is False
        assert winapp.set_window_icon(object()) is False


def test_the_window_icon_is_given_and_a_failure_is_not_fatal(monkeypatch):
    monkeypatch.setattr(winapp.sys, "platform", "win32")
    given = []

    class Window:
        def iconbitmap(self, default=None):
            given.append(default)

    assert winapp.set_window_icon(Window()) is True
    assert given == [str(winapp.ICON)]

    class Refuses:
        def iconbitmap(self, default=None):
            raise RuntimeError("no such bitmap")

    assert winapp.set_window_icon(Refuses()) is False
    monkeypatch.setattr(winapp, "ICON", winapp.ICON.with_name("not-there.ico"))
    assert winapp.icon_path() is None
    assert winapp.set_window_icon(Window()) is False


def test_the_icon_holds_every_size_windows_asks_for():
    image = pytest.importorskip("PIL.Image")
    assert winapp.icon_path() == winapp.ICON
    with image.open(winapp.ICON) as icon:
        assert icon.format == "ICO"
        sizes = {size[0] for size in icon.ico.sizes()}
    assert {16, 24, 32, 48, 256} <= sizes


def test_the_icon_goes_with_the_program_however_it_is_installed():
    spec = (ROOT / "packaging" / "litmus.spec").read_text(encoding="utf-8")
    assert 'datas.append((str(ICON), "litmus/gui"))' in spec
    assert "icon=str(ICON)" in spec and "version=EXE_VERSION" in spec
    assert 'litmus = [ "gui/*.ico" ]' in (ROOT / "pyproject.toml").read_text(
        encoding="utf-8"
    )
    assert r"SetupIconFile=..\..\litmus\gui\litmus.ico" in ISS


def test_the_version_windows_shows_for_the_executable():
    import version_info

    assert version_info.numbered("1.2.3") == (1, 2, 3, 0)
    assert version_info.numbered("2.0") == (2, 0, 0, 0)
    assert version_info.numbered("1.2.3.4.5") == (1, 2, 3, 4)
    text = version_info.version_file("1.2.3", build_id="456-1")

    # PyInstaller reads the file as an expression made of these names.
    class Part:
        def __init__(self, *args, **kwargs):
            self.args, self.kwargs = args, kwargs

    names = (
        "VSVersionInfo",
        "FixedFileInfo",
        "StringFileInfo",
        "StringTable",
        "StringStruct",
        "VarFileInfo",
        "VarStruct",
    )
    info = eval(text, {name: Part for name in names})  # noqa: S307 - our own text
    assert info.kwargs["ffi"].kwargs["filevers"] == (1, 2, 3, 0)
    (table,) = info.kwargs["kids"][0].args[0]
    strings = dict(entry.args for entry in table.args[1])
    assert strings["ProductName"] == "LITMUS"
    assert strings["FileVersion"] == "1.2.3"
    assert strings["ProductVersion"] == "1.2.3 (build 456-1)"
    assert strings["OriginalFilename"] == "LITMUS.exe"
    # The copyright line is the licence's own, not one written for this.
    assert strings["LegalCopyright"].startswith("Copyright")
    assert strings["LegalCopyright"] in (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "(build" not in version_info.version_file("1.2.3")
    assert version_info.version_file().count(repr(__version__)) == 2


def test_the_build_makes_setup_from_the_finished_bundle_and_tries_it():
    order = [
        "Write the executable's version details (Windows)",
        "name: Build bundle",
        "Record bundle inventory",
        "Verify the bundle starts (Windows)",
        "Build Setup (Windows)",
        "Test Setup - install, update, uninstall (Windows)",
        "Upload Setup (Windows)",
        "Publish to GitHub Release",
    ]
    places = [WORKFLOW.index(step) for step in order]
    assert places == sorted(places)
    # Setup goes out with a release, with the files that belong to it, and
    # the folder as one archive only where a release can carry it.
    publish = WORKFLOW[WORKFLOW.index("Publish to GitHub Release") :]
    assert "dist/installer/*" in publish and '"${FILES[@]}"' in publish
    assert "too large for one release asset" in WORKFLOW
    # A slice of Setup fits what a release can carry (2 GB).
    assert int(_setting("DiskSliceSize")) < 2_000_000_000
    assert "/DSpan" in WORKFLOW and "#ifdef Span" in ISS


def test_the_build_asks_for_an_optional_library_without_stopping():
    """A build without pyannote asked whether "pyannote.audio" was installed,
    and stopped: asking for a module inside a package that is not there
    raises instead of answering no."""
    import importlib

    spec = (ROOT / "packaging" / "litmus.spec").read_text(encoding="utf-8")
    start = spec.index("def _installed(name):")
    helper = spec[start : spec.index("# pyannote.audio (PyTorch)", start)]
    names = {"importlib": importlib}
    exec(helper, names)  # noqa: S102 - the spec's own helper
    assert names["_installed"]("not_a_package_anywhere.audio") is False
    assert names["_installed"]("json.decoder") is True
    assert 'PYANNOTE = _installed("pyannote.audio")' in spec
