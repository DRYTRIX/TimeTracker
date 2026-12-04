#!/usr/bin/env python3
"""
Fail if native browser alert()/confirm() call sites reappear in UI code.

Shared dialogs live in app/static/js/confirm-dialog.js (ttAlert / ttConfirm and
declarative data-confirm). New UI code must use those helpers; this script is the
hard gate so regressions are caught in CI.

Usage:
    python scripts/check_native_dialogs.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEARCH_DIRS = [
    ROOT / "app" / "templates",
    ROOT / "app" / "static" / "js",
]
EXCLUDE_FILES = {
    # Intentional native fallbacks inside the shared dialog helper.
    ROOT
    / "app"
    / "static"
    / "js"
    / "confirm-dialog.js",
}
EXCLUDE_NAME_PARTS = {"node_modules", "vendor", "dist", "__pycache__"}

# Match JS alert(/confirm( but not Jinja {{ alert( ... ) }} macro invocations
# or {% macro alert(...) %}.
CALL_RE = re.compile(r"(?<![\w.])(?:window\.)?(alert|confirm)\s*\(")
JINJA_ALERT_MACRO_RE = re.compile(r"\{\{\s*alert\s*\(|\{\%\s*macro\s+alert\s*\(")


def _iter_files():
    for base in SEARCH_DIRS:
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix not in {".html", ".js", ".mjs"}:
                continue
            if EXCLUDE_NAME_PARTS & set(path.parts):
                continue
            if path.resolve() in {p.resolve() for p in EXCLUDE_FILES}:
                continue
            yield path


def find_violations():
    findings = []
    for path in _iter_files():
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("//") or stripped.startswith("{#"):
                continue
            if JINJA_ALERT_MACRO_RE.search(line):
                continue
            if CALL_RE.search(line):
                findings.append((path.relative_to(ROOT).as_posix(), lineno, stripped[:160]))
    return findings


def main() -> int:
    findings = find_violations()
    if not findings:
        print("OK: no native alert()/confirm() call sites in templates/static JS")
        return 0
    print(
        f"Found {len(findings)} native alert()/confirm() call site(s). "
        "Use ttAlert/ttConfirm or data-confirm instead:\n",
        file=sys.stderr,
    )
    for rel, lineno, snippet in findings:
        print(f"  {rel}:{lineno}: {snippet}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
