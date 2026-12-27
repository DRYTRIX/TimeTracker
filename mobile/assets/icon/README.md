# App icon source

The launcher icons are generated at build time by `flutter_launcher_icons`:

- `app_icon.png` (1024×1024, full bleed, no transparency): iOS and older Android versions
- `app_icon_foreground.png` (1024×1024, transparent): the T for Android adaptive icons, also used on the sign-in and splash screens

Both are drawn by a script, which CI runs before every build. Run it from the repo root after changing the logo (needs Pillow):

```bash
python3 scripts/generate-mobile-icon.py
```
