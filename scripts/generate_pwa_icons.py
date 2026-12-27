#!/usr/bin/env python3
"""Generate the install icons for the web app: two normal ones and a maskable one."""

import os
import sys

try:
    from brand_mark import draw_mark
except ImportError:
    print("Pillow required: pip install Pillow", file=sys.stderr)
    sys.exit(1)


def main() -> int:
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = os.path.join(project_root, "app", "static", "images")
    os.makedirs(out_dir, exist_ok=True)
    icons = {
        "android-chrome-192x192.png": draw_mark(192),
        "android-chrome-512x512.png": draw_mark(512),
        # Launchers crop this one to their own shape, so the T stays inside the safe circle.
        "maskable-512x512.png": draw_mark(512, tile="square", scale=0.85).convert("RGB"),
    }
    for name, image in icons.items():
        path = os.path.join(out_dir, name)
        image.save(path, "PNG", optimize=True)
        print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
