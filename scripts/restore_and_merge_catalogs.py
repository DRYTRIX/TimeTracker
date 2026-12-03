#!/usr/bin/env python3
"""Restore locale catalogs from a git revision, then merge a fresh messages.pot.

Uses Babel's Catalog APIs so we keep existing translations and add new msgids
without the multi-minute ``pybabel update`` on huge obsolete-bloated files.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from babel.messages.catalog import Catalog
from babel.messages.pofile import read_po, write_po


ROOT = Path(__file__).resolve().parents[1]
LOCALES = ("ar", "de", "en", "es", "fi", "fr", "he", "it", "nb", "nl", "no", "pt")


def git_show(rev: str, path: str) -> bytes:
    return subprocess.check_output(["git", "show", f"{rev}:{path}"], cwd=ROOT)


def load_translations(po_bytes: bytes) -> dict[str, object]:
    """Map msgid -> Message (with msgstr filled) from a catalog blob."""
    from io import BytesIO

    cat = read_po(BytesIO(po_bytes))
    out: dict[str, object] = {}
    for msg in cat:
        if not msg.id:
            continue
        # Prefer non-empty translation; keep first filled if duplicates
        existing = out.get(msg.id)
        if existing is None:
            out[msg.id] = msg
        elif not existing.string and msg.string:
            out[msg.id] = msg
    return out


def merge(pot_path: Path, translations: dict[str, object], locale: str) -> Catalog:
    with pot_path.open("rb") as fh:
        pot = read_po(fh)
    out = Catalog(
        locale=locale,
        project=pot.project,
        version=pot.version,
        copyright_holder=pot.copyright_holder,
        msgid_bugs_address=pot.msgid_bugs_address,
        creation_date=pot.creation_date,
        revision_date=pot.revision_date,
        last_translator=pot.last_translator,
        language_team=pot.language_team,
        charset="utf-8",
        fuzzy=False,
    )
    for msg in pot:
        if not msg.id:
            continue
        new_msg = msg.clone()
        old = translations.get(msg.id)
        if old is not None and old.string:
            new_msg.string = old.string
            new_msg.flags.discard("fuzzy")
        else:
            new_msg.string = "" if isinstance(msg.id, str) else tuple("" for _ in msg.id)
        out[msg.id] = new_msg
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-rev", required=True, help="Git revision with good .po files")
    parser.add_argument("--pot", default="messages.pot", help="Path to messages.pot")
    parser.add_argument(
        "--ignore-obsolete",
        action="store_true",
        default=True,
        help="Do not carry obsolete (#~) entries into the new catalogs",
    )
    args = parser.parse_args()
    pot_path = (ROOT / args.pot).resolve()
    if not pot_path.is_file():
        print(f"missing pot: {pot_path}", file=sys.stderr)
        return 1

    for locale in LOCALES:
        rel = f"translations/{locale}/LC_MESSAGES/messages.po"
        dest = ROOT / rel
        print(f"merging {locale} …", flush=True)
        try:
            blob = git_show(args.from_rev, rel)
        except subprocess.CalledProcessError as exc:
            print(f"  skip {locale}: {exc}", file=sys.stderr)
            continue
        translations = load_translations(blob)
        catalog = merge(pot_path, translations, locale)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("wb") as fh:
            write_po(fh, catalog, ignore_obsolete=args.ignore_obsolete, include_previous=False, width=76)
        filled = sum(1 for m in catalog if m.id and m.string)
        total = sum(1 for m in catalog if m.id)
        print(f"  {locale}: {filled}/{total} translated", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
