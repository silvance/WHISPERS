"""Tkinter GUI for LITMUS, split into focused modules.

- :mod:`litmus.gui.app` - the application shell and ``main`` entry point
- :mod:`litmus.gui.transcribe_tab` - the Transcribe tab (settings + run)
- :mod:`litmus.gui.translate_tab` - the Translate tab (text/OCR translation)
- :mod:`litmus.gui.transcript_view` - the interactive transcript pane
- :mod:`litmus.gui.widgets` / :mod:`litmus.gui.errors` - shared helpers

``litmus.app`` re-exports :func:`main` for the console script, ``python -m
litmus`` and the PyInstaller bundle entry.
"""

from .app import LitmusApp, main

__all__ = ["LitmusApp", "main"]
