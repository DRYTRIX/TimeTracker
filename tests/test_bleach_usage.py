"""Keeps the reviewed exception for GHSA-g75f-g53v-794x (pip-audit-ignore.txt) true."""

import re
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit]


def test_bleach_linkify_is_not_used():
    app_dir = Path(__file__).resolve().parents[1] / "app"
    pattern = re.compile(r"\blinkify\b|\bLinker\b|\bLinkifyFilter\b|bleach\.linkifier")
    users = [str(p.relative_to(app_dir)) for p in app_dir.rglob("*.py") if pattern.search(p.read_text("utf-8"))]
    assert not users, f"bleach.linkify has an unfixed CPU problem (GHSA-g75f-g53v-794x): {users}"
