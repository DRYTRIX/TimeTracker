#!/usr/bin/env node

/**
 * Icon Generation Script for TimeTracker
 *
 * Generates the web, desktop and browser-extension icons from the SVG logo.
 * The mobile and install (PWA) icons come from generate-mobile-icon.py and
 * generate_pwa_icons.py, which need no Node.
 * Requires: sharp, png-to-ico (npm install sharp png-to-ico)
 *
 * Usage: node scripts/generate-icons.js
 *
 * For macOS .icns: run scripts/generate-macos-icon.sh on macOS (uses iconutil)
 */

const fs = require('fs');
const os = require('os');
const path = require('path');

// Check if sharp is available
let sharp;
try {
  sharp = require('sharp');
} catch (e) {
  console.error('Error: sharp package is required. Install it with: npm install sharp');
  process.exit(1);
}

const logoPath = path.join(__dirname, '../app/static/images/timetracker-logo.svg');
// Drawn on a 16-pixel grid, for sizes where the full logo would blur.
const smallLogoPath = path.join(__dirname, '../app/static/images/favicon.svg');
const wordmarkPath = path.join(__dirname, '../app/static/images/timetracker-logo-horizontal.svg');
const SMALL_MAX = 32;
const BRAND = '#1B4D89';
const RUNNING = '#C2410C';
const outputDir = path.join(__dirname, '../app/static/images');
const desktopAssetsDir = path.join(__dirname, '../desktop/assets');

const extensionIconsDir = path.join(__dirname, '../browser-extension/icons');

// Ensure output directories exist
[outputDir, desktopAssetsDir, extensionIconsDir].forEach(dir => {
  if (!fs.existsSync(dir)) {
    fs.mkdirSync(dir, { recursive: true });
  }
});

/**
 * Build a multi-size .ico from PNG buffers via png-to-ico (ESM-only).
 * Writes temporary PNGs because png-to-ico accepts file paths.
 */
async function buffersToIco(pngBuffers) {
  const pngToIco = (await import('png-to-ico')).default;
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'tt-ico-'));
  try {
    const files = pngBuffers.map((buf, i) => {
      const file = path.join(tmpDir, `${i}.png`);
      fs.writeFileSync(file, buf);
      return file;
    });
    return await pngToIco(files);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

/** The logo at a given size, from the small-size drawing where that is sharper. */
function render(size, transform = (svg) => svg) {
  const svg = transform(fs.readFileSync(size <= SMALL_MAX ? smallLogoPath : logoPath, 'utf8'));
  // Rasterise at the target size instead of scaling a bitmap down.
  const sized = svg.replace(/width="\d+" height="\d+"/, `width="${size}" height="${size}"`);
  return sharp(Buffer.from(sized)).resize(size, size).png();
}

/** Toolbar icon while a timer runs: copper tile, all blocks white. */
function asRunning(svg) {
  return svg.replace(/#F97316/gi, '#ffffff').replace(new RegExp(BRAND, 'gi'), RUNNING);
}

async function generateSocialImage() {
  const wordmark = /<path transform="[^"]*" fill="[^"]*" d="([^"]*)"/.exec(fs.readFileSync(wordmarkPath, 'utf8'))[1];
  const blocks = fs.readFileSync(logoPath, 'utf8').replace(/[\s\S]*?<rect width="512"[^>]*>/, '').replace('</svg>', '');
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">
    <rect width="1200" height="630" fill="${BRAND}"/>
    <g transform="translate(130 187) scale(0.72)"><g transform="translate(-96 -104)">${blocks}</g></g>
    <path transform="translate(440 332) scale(1.12)" fill="#ffffff" d="${wordmark}"/>
  </svg>`;
  await sharp(Buffer.from(svg)).png().toFile(path.join(outputDir, 'og-image.png'));
  console.log('  ✓ Created og-image.png (1200x630)');
}

async function generateIcons() {
  console.log('Generating icons from SVG logo...\n');

  if (!fs.existsSync(logoPath)) {
    console.error(`Error: Logo file not found at ${logoPath}`);
    process.exit(1);
  }

  try {
    // Generate favicon.ico (multi-size) + PNG fallback
    console.log('Generating favicon.ico...');
    const faviconSizes = [16, 32, 48];
    const faviconImages = await Promise.all(
      faviconSizes.map(size =>
        render(size)
          .toBuffer()
      )
    );
    const webIcoBuffer = await buffersToIco(faviconImages);
    fs.writeFileSync(path.join(outputDir, 'favicon.ico'), webIcoBuffer);
    console.log('  ✓ Created favicon.ico (16/32/48)');

    await render(32)
      .toFile(path.join(outputDir, 'favicon-32x32.png'));
    console.log('  ✓ Created favicon-32x32.png');

    // Generate Apple Touch Icon (180x180)
    console.log('Generating Apple Touch Icon...');
    await render(180)
      .flatten({ background: BRAND })
      .toFile(path.join(outputDir, 'apple-touch-icon.png'));
    console.log('  ✓ Created apple-touch-icon.png (180x180)');

    // Generate Desktop Icons
    console.log('\nGenerating Desktop Icons...');

    // Linux PNG (512x512)
    await render(512)
      .toFile(path.join(desktopAssetsDir, 'icon.png'));
    console.log('  ✓ Created desktop/assets/icon.png (512x512)');

    // Windows ICO (multi-size: 16, 32, 48, 256)
    const icoSizes = [16, 32, 48, 256];
    const icoBuffers = await Promise.all(
      icoSizes.map(size =>
        render(size)
          .toBuffer()
      )
    );
    const icoBuffer = await buffersToIco(icoBuffers);
    fs.writeFileSync(path.join(desktopAssetsDir, 'icon.ico'), icoBuffer);
    console.log('  ✓ Created desktop/assets/icon.ico (multi-size)');

    // System tray
    await render(22).toFile(path.join(desktopAssetsDir, 'tray-icon.png'));
    console.log('  ✓ Created desktop/assets/tray-icon.png (22x22)');

    console.log('\nGenerating browser extension icons...');
    for (const size of [16, 32, 48, 128]) {
      await render(size).toFile(path.join(extensionIconsDir, `idle-${size}.png`));
      await render(size, asRunning).toFile(path.join(extensionIconsDir, `running-${size}.png`));
    }
    console.log('  ✓ Created browser-extension/icons/ (idle and running)');

    await generateSocialImage();

    // macOS ICNS source: create icon.iconset for iconutil (macOS only)
    // The icon.icns must be created on macOS via: iconutil -c icns icon.iconset -o icon.icns
    const iconsetDir = path.join(desktopAssetsDir, 'icon.iconset');
    if (!fs.existsSync(iconsetDir)) {
      fs.mkdirSync(iconsetDir, { recursive: true });
    }
    const macSizes = [
      { size: 16, name: 'icon_16x16.png' },
      { size: 32, name: 'icon_16x16@2x.png' },
      { size: 32, name: 'icon_32x32.png' },
      { size: 64, name: 'icon_32x32@2x.png' },
      { size: 128, name: 'icon_128x128.png' },
      { size: 256, name: 'icon_128x128@2x.png' },
      { size: 256, name: 'icon_256x256.png' },
      { size: 512, name: 'icon_256x256@2x.png' },
      { size: 512, name: 'icon_512x512.png' },
      { size: 1024, name: 'icon_512x512@2x.png' },
    ];
    for (const { size, name } of macSizes) {
      await render(size)
        .toFile(path.join(iconsetDir, name));
    }
    console.log('  ✓ Created desktop/assets/icon.iconset/ (run iconutil on macOS to create icon.icns)');

    console.log('\n✓ Icon generation complete!');

  } catch (error) {
    console.error('Error generating icons:', error);
    process.exit(1);
  }
}

// Run the script
generateIcons();
