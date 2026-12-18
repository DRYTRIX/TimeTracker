"""
Regression guard for native dialogs in the time entries inline editor (#1077).

scripts/check_native_dialogs.py only scans app/templates and app/static/js, so
this file in app/static needs its own check.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
INLINE_EDIT_JS = ROOT / "app" / "static" / "time-entries-inline-edit.js"

# Same call pattern as CALL_RE in scripts/check_native_dialogs.py.
NATIVE_DIALOG_RE = re.compile(r"(?<![\w.])(?:window\.)?(alert|confirm)\s*\(")

pytestmark = [pytest.mark.unit]


def test_inline_edit_has_no_native_dialogs():
    content = INLINE_EDIT_JS.read_text(encoding="utf-8")
    assert NATIVE_DIALOG_RE.findall(content) == []


def test_inline_edit_errors_fall_back_to_shared_alert():
    content = INLINE_EDIT_JS.read_text(encoding="utf-8")
    assert "window.toastManager.error(" in content
    assert "window.ttAlert(" in content
