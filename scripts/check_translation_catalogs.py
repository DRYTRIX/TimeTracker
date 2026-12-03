#!/usr/bin/env python3
"""Fail CI when gettext catalogs look wiped (nearly empty / mostly obsolete).

Guards against a repeat of the September 2026 incident where ``pybabel update``
ran against a nearly empty extraction and marked ~5,500 strings obsolete.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRANSLATIONS = ROOT / "translations"

# English source catalog must stay large; wiped state had ~22 active msgids.
MIN_EN_ACTIVE = 1000
# Any locale with more obsolete than active entries is treated as wiped.
MAX_OBSOLETE_RATIO = 1.0  # obsolete > active fails


def count_po(path: Path) -> tuple[int, int]:
    text = path.read_text(encoding="utf-8")
    active = len(re.findall(r"(?m)^msgid ", text))
    obsolete = len(re.findall(r"(?m)^#~ msgid ", text))
    # Header msgid "" counts as one active; that is fine for thresholds.
    return active, obsolete


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--min-en", type=int, default=MIN_EN_ACTIVE)
    args = parser.parse_args()

    errors: list[str] = []
    en_path = TRANSLATIONS / "en" / "LC_MESSAGES" / "messages.po"
    if not en_path.is_file():
        errors.append(f"missing English catalog: {en_path}")
    else:
        active, obsolete = count_po(en_path)
        if active < args.min_en:
            errors.append(
                f"English catalog has only {active} active msgid(s) (need >= {args.min_en}). "
                "Re-run scripts/extract_translations.py with Babel keywords and Jinja2 installed."
            )
        if obsolete > active:
            errors.append(
                f"English catalog looks wiped: {obsolete} obsolete > {active} active msgids."
            )

    for po in sorted(TRANSLATIONS.glob("*/LC_MESSAGES/messages.po")):
        if po == en_path:
            continue
        active, obsolete = count_po(po)
        locale = po.parent.parent.name
        if active < 100:
            errors.append(f"{locale}: only {active} active msgid(s)")
        if obsolete > active * MAX_OBSOLETE_RATIO:
            errors.append(f"{locale}: obsolete ({obsolete}) exceeds active ({active}) — catalog wiped?")

    if errors:
        print("Translation catalog check FAILED:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    active, obsolete = count_po(en_path)
    print(f"OK: en active={active} obsolete={obsolete}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
