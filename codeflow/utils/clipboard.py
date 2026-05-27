"""Clipboard utilities for headless and REPL modes."""

import subprocess


def copy_to_clipboard(text: str) -> bool:
    """Try to copy *text* to the system clipboard.

    Attempts clipboard commands in priority order:
    macOS (pbcopy) → Wayland (wl-copy) → X11 (xclip, xsel).

    Returns ``True`` if a command succeeded, ``False`` otherwise.
    """
    for cmd in (
        ["pbcopy"],
        ["wl-copy"],
        ["xclip", "-selection", "clipboard"],
        ["xsel", "--clipboard", "--input"],
    ):
        try:
            proc = subprocess.run(
                cmd,
                input=text.encode("utf-8"),
                check=False,
                timeout=2,
            )
            if proc.returncode == 0:
                return True
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            continue
    return False
