import json

import pytest

from whispers import app, bundle_check
from whispers.bundle_check import (
    INVENTORY_NAME,
    build_inventory,
    load_inventory,
    verify,
)


def _bundle(tmp_path):
    """A stand-in for a built one-dir bundle: an executable and its libraries."""
    root = tmp_path / "whispers"
    (root / "_internal").mkdir(parents=True)
    (root / "WHISPERS.exe").write_bytes(b"MZ" + b"\x00" * 60)
    (root / "_internal" / "_socket.pyd").write_bytes(b"socket-extension")
    (root / "_internal" / "python311.dll").write_bytes(b"python-runtime")
    (root / "_internal" / "tcl8.6").mkdir()
    (root / "_internal" / "tcl8.6" / "init.tcl").write_text("# tcl", encoding="utf-8")
    return root


def _write_inventory(root):
    (root / INVENTORY_NAME).write_text(
        json.dumps(build_inventory(root)), encoding="utf-8"
    )
    return root


# -- recording what was shipped --------------------------------------------


def test_inventory_covers_every_file_but_itself(tmp_path):
    root = _bundle(tmp_path)
    inventory = build_inventory(root)
    paths = {entry["path"] for entry in inventory["files"]}
    assert paths == {
        "WHISPERS.exe",
        "_internal/_socket.pyd",
        "_internal/python311.dll",
        "_internal/tcl8.6/init.tcl",
    }
    # A file cannot record its own digest.
    assert INVENTORY_NAME not in paths
    assert inventory["file_count"] == 4
    assert inventory["total_bytes"] > 0


def test_paths_are_recorded_platform_independently(tmp_path):
    """A bundle is built on one machine and checked on another."""
    inventory = build_inventory(_bundle(tmp_path))
    assert all("\\\\" not in entry["path"] for entry in inventory["files"])


# -- the failures this exists to name --------------------------------------


def test_an_intact_copy_passes(tmp_path):
    root = _write_inventory(_bundle(tmp_path))
    result = verify(root)
    assert result.intact
    assert result.usable
    assert result.checked == 4
    assert "matches the build" in "\n".join(result.summary_lines())


def test_a_missing_library_is_named(tmp_path):
    """The reported symptom: an extension present at build, gone on the desktop."""
    root = _write_inventory(_bundle(tmp_path))
    (root / "_internal" / "_socket.pyd").unlink()
    result = verify(root)
    assert not result.intact
    assert result.missing == ["_internal/_socket.pyd"]
    assert "_internal/_socket.pyd" in "\n".join(result.summary_lines())


def test_a_missing_data_directory_is_named(tmp_path):
    """The second symptom, from the same copy: Tcl's own files gone."""
    root = _write_inventory(_bundle(tmp_path))
    (root / "_internal" / "tcl8.6" / "init.tcl").unlink()
    result = verify(root)
    assert result.missing == ["_internal/tcl8.6/init.tcl"]


def test_a_truncated_file_is_caught_by_size_before_hashing(tmp_path):
    """A short file is the signature of a copy that stopped early."""
    root = _write_inventory(_bundle(tmp_path))
    (root / "_internal" / "python311.dll").write_bytes(b"pyth")
    result = verify(root)
    assert result.altered == ["_internal/python311.dll"]


def test_an_altered_file_of_the_same_size_is_still_caught(tmp_path):
    root = _write_inventory(_bundle(tmp_path))
    (root / "_internal" / "python311.dll").write_bytes(b"PYTHON-RUNTIME")
    result = verify(root)
    assert result.altered == ["_internal/python311.dll"]


def test_several_problems_are_all_reported_not_just_the_first(tmp_path):
    """The point of the check: a list, not whichever file happened to be first."""
    root = _write_inventory(_bundle(tmp_path))
    (root / "_internal" / "_socket.pyd").unlink()
    (root / "_internal" / "tcl8.6" / "init.tcl").unlink()
    (root / "_internal" / "python311.dll").write_bytes(b"short")
    result = verify(root)
    assert sorted(result.missing) == [
        "_internal/_socket.pyd",
        "_internal/tcl8.6/init.tcl",
    ]
    assert result.altered == ["_internal/python311.dll"]


def test_extra_files_are_reported_but_do_not_fail_the_check(tmp_path):
    """An operator may keep their own files beside the application."""
    root = _write_inventory(_bundle(tmp_path))
    (root / "notes.txt").write_text("case 12", encoding="utf-8")
    result = verify(root)
    assert result.intact
    assert result.extra == ["notes.txt"]


# -- when the check itself cannot run --------------------------------------


def test_no_inventory_is_reported_as_uncheckable_not_as_intact(tmp_path):
    """A copy that cannot be checked has not passed."""
    result = verify(_bundle(tmp_path))
    assert not result.usable
    assert "nothing to check this copy against" in result.reason


def test_a_newer_inventory_schema_is_refused(tmp_path):
    path = tmp_path / INVENTORY_NAME
    path.write_text(json.dumps({"schema_version": 99}), encoding="utf-8")
    with pytest.raises(ValueError, match="newer version"):
        load_inventory(path)


def test_running_from_source_says_there_is_nothing_to_check():
    result = verify()
    assert not result.usable
    assert "not an installed bundle" in result.reason


# -- the command an operator actually runs ---------------------------------


def test_verify_exit_codes_separate_broken_from_uncheckable(tmp_path, monkeypatch):
    root = _write_inventory(_bundle(tmp_path))
    monkeypatch.setattr(bundle_check, "install_root", lambda: root)

    with pytest.raises(SystemExit) as ok:
        app.main(["--verify"])
    assert ok.value.code == 0

    (root / "_internal" / "_socket.pyd").unlink()
    with pytest.raises(SystemExit) as broken:
        app.main(["--verify"])
    assert broken.value.code == 1

    (root / INVENTORY_NAME).unlink()
    with pytest.raises(SystemExit) as uncheckable:
        app.main(["--verify"])
    # Not 1: "could not be checked" is not "checked and found broken".
    assert uncheckable.value.code == 2


# -- Links -----------------------------------------------------------------------


def _link(target, link, folder=False):
    """Make a link, or skip the test where this account may not."""
    import os

    try:
        os.symlink(target, link, target_is_directory=folder)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"links cannot be made here: {exc}")


def test_links_in_a_bundle_are_replaced_by_the_files_they_point_to(tmp_path):
    from whispers.bundle_check import replace_links

    # A model cache as it is fetched where links are allowed: the data once,
    # and each file of a snapshot a link to it.
    blobs = tmp_path / "hub" / "blobs"
    snapshot = tmp_path / "hub" / "snapshots" / "abc123"
    blobs.mkdir(parents=True)
    snapshot.mkdir(parents=True)
    (blobs / "f00d").write_bytes(b"model weights")
    _link("../../blobs/f00d", snapshot / "pytorch_model.bin")
    (snapshot / "config.yaml").write_text("plain file", encoding="utf-8")

    assert replace_links(tmp_path) == ["hub/snapshots/abc123/pytorch_model.bin"]
    weights = snapshot / "pytorch_model.bin"
    assert not weights.is_symlink()
    assert weights.read_bytes() == b"model weights"
    # What it pointed to is still there, and a plain file is not touched.
    assert (blobs / "f00d").read_bytes() == b"model weights"
    assert (snapshot / "config.yaml").read_text(encoding="utf-8") == "plain file"
    # Nothing left to replace.
    assert replace_links(tmp_path) == []


def test_a_linked_folder_becomes_a_copy_and_links_inside_it_go_too(tmp_path):
    from whispers.bundle_check import replace_links

    real = tmp_path / "outside" / "data"
    real.mkdir(parents=True)
    (real / "a.txt").write_text("a", encoding="utf-8")
    _link("a.txt", real / "b.txt")
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    _link(real, bundle / "data", folder=True)

    assert sorted(replace_links(bundle)) == ["data", "data/b.txt"]
    assert not (bundle / "data").is_symlink()
    assert not (bundle / "data" / "b.txt").is_symlink()
    assert (bundle / "data" / "b.txt").read_text(encoding="utf-8") == "a"


def test_a_link_to_nothing_or_to_its_own_folder_is_left(tmp_path):
    from whispers.bundle_check import replace_links

    bundle = tmp_path / "bundle"
    (bundle / "inner").mkdir(parents=True)
    _link("gone.bin", bundle / "broken.bin")
    _link(bundle, bundle / "inner" / "back", folder=True)

    assert replace_links(bundle) == []
    assert (bundle / "broken.bin").is_symlink()
    assert (bundle / "inner" / "back").is_symlink()


def test_the_inventory_script_replaces_links_when_asked(tmp_path, capsys):
    import importlib.util
    import json
    from pathlib import Path

    path = Path(__file__).resolve().parent.parent / "packaging" / "write_inventory.py"
    spec = importlib.util.spec_from_file_location("write_inventory", path)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)

    (tmp_path / "blob").write_bytes(b"12345")
    _link("blob", tmp_path / "linked.bin")
    assert script.main([str(tmp_path), "--no-links"]) == 0
    assert "1 link(s) replaced by the files they pointed to" in capsys.readouterr().out
    assert not (tmp_path / "linked.bin").is_symlink()
    listed = json.loads(
        (tmp_path / "bundle-inventory.json").read_text(encoding="utf-8")
    )
    assert listed["file_count"] == 2 and listed["total_bytes"] == 10


def test_the_windows_build_records_a_bundle_without_links():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    workflow = (root / ".github" / "workflows" / "release-bundles.yml").read_text(
        encoding="utf-8"
    )
    assert (
        "write_inventory.py dist/WHISPERS "
        "${{ runner.os == 'Windows' && '--no-links' || '' }}"
    ) in workflow
    # And the cache the links came from is made of files where it is fetched.
    fetch = (root / "packaging" / "fetch_assets.py").read_text(encoding="utf-8")
    assert "bundle_check.replace_links(cache)" in fetch
