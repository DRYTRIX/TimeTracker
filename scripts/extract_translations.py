#!/usr/bin/env python3
"""Extract, update, and compile gettext catalogs.

Always pass Flask-Babel keywords (``_``, ``gettext``, …). Running extract
without ``-k _`` (or without Jinja2 installed) can produce a nearly empty
``.pot``; ``pybabel update`` then marks thousands of real strings obsolete —
that is what wiped the catalogs in September 2026.
"""

from __future__ import annotations

import os
import subprocess
import sys


KEYWORDS = [
    "-k",
    "_",
    "-k",
    "gettext",
    "-k",
    "ngettext",
    "-k",
    "lazy_gettext",
    "-k",
    "pgettext:1c,2",
    "-k",
    "npgettext:1c,2,3",
]


def run(cmd: list[str]) -> int:
    print("$", " ".join(cmd))
    # Prefer ``python -m babel…`` so the active venv is used (``pybabel`` may be system).
    if cmd[0] == "pybabel":
        cmd = [sys.executable, "-m", "babel.messages.frontend"] + cmd[1:]
    return subprocess.call(cmd)


def main() -> int:
    os.makedirs("translations", exist_ok=True)
    rc = run(
        [
            "pybabel",
            "extract",
            "-F",
            "babel.cfg",
            *KEYWORDS,
            "-o",
            "messages.pot",
            ".",
        ]
    )
    if rc != 0:
        return rc

    languages = ["en", "nl", "de", "fr", "it", "fi", "es", "ar", "he", "nb", "no", "pt"]
    for lang in languages:
        po_path = os.path.join("translations", lang, "LC_MESSAGES", "messages.po")
        if not os.path.exists(po_path):
            rc = run(["pybabel", "init", "-i", "messages.pot", "-d", "translations", "-l", lang])
            if rc != 0:
                return rc

    rc = run(["pybabel", "update", "-i", "messages.pot", "-d", "translations", "--ignore-obsolete"])
    if rc != 0:
        return rc
    return run(["pybabel", "compile", "-d", "translations"])


if __name__ == "__main__":
    raise SystemExit(main())
