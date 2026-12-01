"""Write the details Windows shows for WHISPERS.exe: its name and version.

Without them the file's Properties are blank, Task Manager shows the file
name for a description, and the list of installed programs has no version to
show. PyInstaller reads them from a file in a format of its own
(``EXE(version=...)``); this writes that file.

    python packaging/version_info.py OUT.txt [--build-id ID]

The numbered version is the program's (``whispers.version``). The build is
named beside it in the product version, as it is everywhere else: two builds
of one version are different software.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from whispers.version import NAME, __version__  # noqa: E402

LICENCE = Path(__file__).resolve().parent.parent / "LICENSE"


def numbered(version: str) -> Tuple[int, int, int, int]:
    """``version`` as the four numbers Windows keeps: "1.2.3" is (1, 2, 3, 0)."""
    parts = [int(part) for part in re.findall(r"\d+", version)[:4]]
    first, second, third, fourth = (parts + [0, 0, 0, 0])[:4]
    return (first, second, third, fourth)


def copyright_line() -> str:
    """The copyright line of the licence this is published under, as it stands."""
    try:
        for line in LICENCE.read_text(encoding="utf-8").splitlines():
            if line.strip().lower().startswith("copyright"):
                return line.strip()
    except OSError:
        pass
    return ""


def version_file(version: str = __version__, build_id: Optional[str] = None) -> str:
    """The text of the version file for ``version``, built as ``build_id``."""
    quad = numbered(version)
    product = f"{version} (build {build_id})" if build_id else version
    strings = [
        ("FileDescription", NAME),
        ("FileVersion", version),
        ("InternalName", NAME),
        ("LegalCopyright", copyright_line()),
        ("OriginalFilename", f"{NAME}.exe"),
        ("ProductName", NAME),
        ("ProductVersion", product),
    ]
    rows = ",\n".join(
        f"        StringStruct({name!r}, {value!r})" for name, value in strings
    )
    return (
        "VSVersionInfo(\n"
        "  ffi=FixedFileInfo(\n"
        f"    filevers={quad},\n"
        f"    prodvers={quad},\n"
        "    mask=0x3f,\n"
        "    flags=0x0,\n"
        "    OS=0x40004,\n"
        "    fileType=0x1,\n"
        "    subtype=0x0,\n"
        "    date=(0, 0),\n"
        "  ),\n"
        "  kids=[\n"
        "    StringFileInfo([\n"
        "      StringTable('040904B0', [\n"
        f"{rows},\n"
        "      ]),\n"
        "    ]),\n"
        "    VarFileInfo([VarStruct('Translation', [1033, 1200])]),\n"
        "  ],\n"
        ")\n"
    )


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Write the exe's version details.")
    parser.add_argument("out")
    parser.add_argument("--build-id", default=None)
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(version_file(build_id=args.build_id), encoding="utf-8")
    print(f"version details -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
