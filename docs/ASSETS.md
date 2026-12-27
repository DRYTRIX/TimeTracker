# Asset Management Guide

This document provides an inventory of all branding assets and their usage in the TimeTracker application.

## Asset Inventory

### Logo Files

#### Primary Logos
- **`app/static/images/timetracker-logo.svg`** - Main logo (default)
  - Usage: Primary branding, headers, navigation
  - Format: SVG (vector)
  
- **`app/static/images/timetracker-logo-light.svg`** - Light background variant
  - Usage: Light mode interfaces
  - Format: SVG (vector)

- **`app/static/images/timetracker-logo-dark.svg`** - Dark background variant
  - Usage: Dark mode interfaces
  - Format: SVG (vector)

- **`app/static/images/timetracker-logo-icon.svg`** - Icon-only variant
  - Usage: Favicons, app icons, small spaces
  - Format: SVG (vector)

- **`app/static/images/timetracker-logo-horizontal.svg`** - Horizontal layout
  - Usage: Wide headers, marketing materials
  - Format: SVG (vector)

- **`desktop/assets/logo.svg`** - Desktop app logo
  - Usage: Desktop application branding
  - Format: SVG (vector)

### Favicon Files

#### Web Application Favicons
- **`app/static/images/favicon.ico`** - Traditional favicon
  - Status: ✅ Generated
  - Sizes: 16x16, 32x32, 48x48
  - Usage: Browser tabs, bookmarks

- **`app/static/images/apple-touch-icon.png`** - Apple Touch Icon
  - Status: ✅ Generated
  - Size: 180x180px
  - Usage: iOS home screen

- **`app/static/images/android-chrome-192x192.png`** - Android Chrome Icon (small)
  - Status: ✅ Generated
  - Size: 192x192px
  - Usage: Android home screen, PWA

- **`app/static/images/android-chrome-512x512.png`** - Android Chrome Icon (large)
  - Status: ✅ Generated
  - Size: 512x512px
  - Usage: Android home screen, PWA

### Desktop Application Icons

#### Windows
- **`desktop/assets/icon.ico`** - Windows application icon
  - Status: ✅ Generated
  - Sizes: 16x16, 32x32, 48x48, 256x256 (multi-resolution)
  - Usage: Windows taskbar, file explorer, installer

#### macOS
- **`desktop/assets/icon.icns`** - macOS application icon
  - Status: ✅ Generated
  - Size: 512x512px (multi-resolution)
  - Usage: macOS dock, Finder, installer

#### Linux
- **`desktop/assets/icon.png`** - Linux application icon
  - Status: ✅ Generated
  - Size: 512x512px
  - Usage: Linux launchers, AppImage

### Social Media Assets

#### Open Graph Image
- **`app/static/images/og-image.png`** - Open Graph social sharing image
  - Status: ✅ Generated
  - Size: 1200x630px
  - Format: PNG
  - Usage: Social media link previews (Twitter, Facebook, LinkedIn)

### Screenshots

- **`assets/screenshots/`** - Application screenshots
  - Status: ✅ Existing
  - Usage: Documentation, marketing, app stores

## Generation Instructions

### Automated Generation

Use the provided script to generate most icons:

```bash
cd TimeTracker
npm install sharp  # If not already installed
node scripts/generate-icons.js
```

This writes the favicons, the Apple touch icon, the desktop, tray and browser extension icons and the social image.

The install (PWA) and mobile icons need only Python with Pillow:

```bash
python3 scripts/generate_pwa_icons.py
python3 scripts/generate-mobile-icon.py
```

`scripts/brand_mark.py` holds the logo geometry for those two. Keep it in step with `timetracker-logo.svg`.

### Manual Generation Required

#### macOS .icns File
1. Use the generated `desktop/assets/icon-512x512.png`
2. On macOS, create icon set:
   ```bash
   mkdir icon.iconset
   # Copy PNG at various sizes into iconset
   iconutil -c icns icon.iconset -o icon.icns
   ```
3. Or use online converter: [iConvert Icons](https://iconverticons.com/)
4. Save as `desktop/assets/icon.icns`

#### Open Graph Image
1. Create 1200x630px image
2. Include:
   - TimeTracker logo
   - Tagline: "Professional Time Tracking"
   - Steel blue background (`#1B4D89`)
3. Save as `app/static/images/og-image.png`

### Recommended Tools

**Online Converters:**
- [CloudConvert](https://cloudconvert.com/) - Multi-format conversion
- [ConvertICO](https://convertio.co/) - ICO conversion
- [iConvert Icons](https://iconverticons.com/) - ICNS conversion
- [RealFaviconGenerator](https://realfavicongenerator.net/) - Complete favicon set

**Design Tools:**
- Figma - For creating OG images
- Adobe Illustrator - For logo variations
- Canva - For social media graphics

**Command Line:**
- ImageMagick - For batch processing
- Sharp (Node.js) - For programmatic generation

## File Size Guidelines

- **SVG logos:** Keep under 50KB
- **PNG icons:** Optimize, keep under 100KB each
- **ICO files:** Multi-resolution, typically 50-200KB
- **ICNS files:** Multi-resolution, typically 200-500KB
- **OG images:** Optimize, keep under 500KB

## Usage Locations

### Web Application
- **Base template:** `app/templates/base.html`
- **Login page:** `app/templates/auth/login.html`
- **About page:** `app/templates/main/about.html`
- **PWA manifest:** `app/static/manifest.json` (linked from `base.html`; `GET /manifest.webmanifest` redirects here for compatibility)
- **PWA service worker source:** `app/static/js/sw.js` (served at `GET /service-worker.js` for site-wide scope; registered from `base.html`)
- **PWA offline fallback page:** `app/templates/offline.html` (`GET /offline`, public, cache-friendly)
- **Install icons (PNG):** `app/static/images/android-chrome-192x192.png`, `android-chrome-512x512.png` — regenerate with `python3 scripts/generate_pwa_icons.py` after visual changes

### Desktop Application
- **Main window:** `desktop/src/main/window.js`
- **Splash screen:** `desktop/src/renderer/splash.html`
- **Login screen:** `desktop/src/renderer/index.html`
- **Package config:** `desktop/package.json`

## Maintenance

### Version Control
- All assets are tracked in git
- Document changes in commit messages
- Archive old versions when updating

### Updates
1. Update source SVG if logo changes
2. Regenerate all derived assets
3. Update references in code
4. Test on all platforms
5. Update documentation

### Quality Checks
- Verify all sizes render correctly
- Test on target platforms
- Check file sizes
- Validate formats
- Ensure accessibility (contrast, readability)

## Notes

- SVG is preferred for logos (scalable, small file size)
- PNG is used for raster icons and screenshots
- ICO/ICNS are platform-specific formats
- Always maintain aspect ratios
- Use high-quality source images
- Optimize for web delivery

---

**Last Updated:** 2024
**Maintainer:** Development Team
