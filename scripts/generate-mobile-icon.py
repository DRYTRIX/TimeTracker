#!/usr/bin/env python3
"""
Generate the mobile app icon sources for flutter_launcher_icons.

app_icon.png: 1024x1024, full bleed and without transparency (iOS rounds it itself).
app_icon_foreground.png: the T alone, for Android adaptive icons.
Requires: pip install Pillow
"""

import os
import sys


def main():
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = os.path.join(project_root, "mobile", "assets", "icon")

    try:
        from brand_mark import draw_mark
    except ImportError:
        print("Pillow not installed. Run: pip install Pillow")
        return 1

    os.makedirs(out_dir, exist_ok=True)
    icons = {
        "app_icon.png": draw_mark(1024, tile="square").convert("RGB"),
        "app_icon_foreground.png": draw_mark(1024, tile="none"),
    }
    for name, image in icons.items():
        path = os.path.join(out_dir, name)
        image.save(path, optimize=True)
        print(f"Created {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
