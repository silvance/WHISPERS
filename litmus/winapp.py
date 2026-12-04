"""What makes LITMUS a program Windows knows, where it has been installed.

An installed copy is replaced by running a newer Setup over it, and Setup must
not do that under a transcription that is still running. The program holds a
named marker for as long as it is open; Setup and the uninstaller look for it
(``AppMutex`` in ``packaging/installer/litmus.iss``) and ask for the program
to be closed first.

The window also takes the program's own icon, which is what the taskbar shows.

None of this does anything on another system, or needs an installed copy.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Optional

# The names Setup looks for: one seen in this session, and one seen from every
# session on the machine. Setup's script names the same two.
RUNNING_NAMES = ("LITMUS.Running", "Global\\LITMUS.Running")
# The names a copy from before the program was renamed holds. Setup looks for
# these as well: it replaces such a copy, and must not do so while it is open.
EARLIER_RUNNING_NAMES = ("WHISPERS.Running", "Global\\WHISPERS.Running")

ICON = Path(__file__).resolve().parent / "gui" / "litmus.ico"

# Kept for the life of the process: the marker goes when its handle does.
_held: List[int] = []


def mark_running() -> bool:
    """Say the program is open, for as long as this process lives.

    Returns whether a marker is held. Failing to make one is not a reason not
    to start: Setup then cannot tell the program is open, as it could not
    before there was a Setup.
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        create = ctypes.windll.kernel32.CreateMutexW  # type: ignore[attr-defined]
        create.restype = ctypes.c_void_p
        create.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        for name in RUNNING_NAMES:
            handle = create(None, 0, name)
            if handle:
                _held.append(handle)
    except Exception:  # noqa: BLE001 - the program runs without it
        return bool(_held)
    return bool(_held)


def icon_path() -> Optional[Path]:
    """The program's icon, where this copy carries it."""
    return ICON if ICON.is_file() else None


def set_window_icon(root) -> bool:
    """Give ``root``, and every window opened from it, the program's icon."""
    path = icon_path()
    if sys.platform != "win32" or path is None:
        return False
    try:
        root.iconbitmap(default=str(path))
    except Exception:  # noqa: BLE001 - a window without it is still a window
        return False
    return True
