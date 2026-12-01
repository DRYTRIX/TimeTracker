import { chromium } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';

const BASE = process.env.E2E_BASE_URL || 'https://localhost';
const USER = process.env.E2E_USERNAME || 'admin';
const PASS = process.env.E2E_PASSWORD || '';
const OUT = '/home/drytrix/Documents/Git/TimeTracker/tests/e2e/artifacts/ui-audit';
fs.mkdirSync(OUT, { recursive: true });

const PAGES = [
  { name: 'login', path: '/login', auth: false },
  { name: 'dashboard', path: '/', auth: true },
  { name: 'timer', path: '/timer', auth: true },
  { name: 'projects', path: '/projects', auth: true },
  { name: 'clients', path: '/clients', auth: true },
  { name: 'invoices', path: '/invoices', auth: true },
  { name: 'about', path: '/about', auth: true },
  { name: 'donate', path: '/donate', auth: true },
  { name: 'reports', path: '/reports', auth: true },
];

async function auditPage(page, name) {
  const findings = await page.evaluate(() => {
    const issues = [];
    const cs = getComputedStyle(document.documentElement);
    const brand = cs.getPropertyValue('--brand-primary').trim();
    if (brand && brand.toLowerCase() !== '#1b4d89') {
      issues.push({ severity: 'high', kind: 'token', msg: `Unexpected --brand-primary: ${brand}` });
    }

    const faces = [...document.fonts].map((f) => f.family);
    if (!faces.some((f) => /IBM Plex Sans/i.test(f))) {
      issues.push({ severity: 'med', kind: 'font', msg: 'IBM Plex Sans not in document.fonts' });
    }
    if (!faces.some((f) => /Inter/i.test(f))) {
      issues.push({ severity: 'med', kind: 'font', msg: 'Inter not in document.fonts' });
    }

    const rainbow = [];
    document.querySelectorAll('a, button').forEach((el) => {
      const c = el.className?.toString?.() || '';
      if (/bg-(purple|teal|rose|indigo|emerald|amber|green|red|blue)-[56]00/.test(c) && !/\bbtn\b/.test(c)) {
        rainbow.push(`${el.tagName.toLowerCase()}: ${c.slice(0, 140)}`);
      }
    });
    if (rainbow.length) {
      issues.push({
        severity: 'high',
        kind: 'buttons',
        msg: `${rainbow.length} raw colored CTA(s)`,
        samples: rainbow.slice(0, 10),
      });
    }

    // Non-system buttons that look like CTAs without .btn
    const nonBtn = [];
    document.querySelectorAll('a.bg-primary, button.bg-primary, a[class*="px-4"][class*="py-2"][class*="rounded"]').forEach((el) => {
      const c = el.className?.toString?.() || '';
      // FABs / circular chrome intentionally omit .btn
      if (/rounded-full|h-14 w-14|fab/i.test(c)) return;
      if (!/\bbtn\b/.test(c) && /bg-primary|bg-gray-/.test(c)) {
        nonBtn.push(c.slice(0, 120));
      }
    });
    if (nonBtn.length) {
      issues.push({
        severity: 'med',
        kind: 'buttons',
        msg: `${nonBtn.length} primary/gray CTA(s) not using .btn`,
        samples: nonBtn.slice(0, 6),
      });
    }

    const looseCards = [];
    document.querySelectorAll('[class*="bg-card"]').forEach((el) => {
      const c = el.className.toString();
      if (/\bcard\b/.test(c)) return;
      if (/rounded-(lg|xl|tt)/.test(c) && /shadow|border/.test(c)) {
        looseCards.push(c.slice(0, 110));
      }
    });
    if (looseCards.length > 3) {
      issues.push({
        severity: 'med',
        kind: 'cards',
        msg: `${looseCards.length} card-like shells without .card`,
        samples: looseCards.slice(0, 5),
      });
    }

    if (document.documentElement.scrollWidth > window.innerWidth + 2) {
      issues.push({
        severity: 'high',
        kind: 'layout',
        msg: `Horizontal overflow: ${document.documentElement.scrollWidth} > ${window.innerWidth}`,
      });
    }

    const brokenImgs = [...document.images].filter((img) => img.src && (!img.complete || img.naturalWidth === 0));
    if (brokenImgs.length) {
      issues.push({
        severity: 'med',
        kind: 'assets',
        msg: `${brokenImgs.length} broken image(s)`,
        samples: brokenImgs.slice(0, 5).map((i) => i.currentSrc || i.src),
      });
    }

    // Missing font files (IBM Plex 404)
    // checked via failed requests externally

    const h1 = document.querySelector('h1');
    if (h1) {
      const ff = getComputedStyle(h1).fontFamily;
      if (!/IBM Plex Sans/i.test(ff)) {
        issues.push({ severity: 'med', kind: 'font', msg: `h1 not IBM Plex: ${ff}` });
      }
    }

    const primary = document.querySelector('.btn-primary');
    if (primary) {
      issues.push({
        severity: 'info',
        kind: 'sample',
        msg: `.btn-primary bg=${getComputedStyle(primary).backgroundColor}`,
      });
    }

    // Sidebar active border check
    const openDropdown = document.querySelector('[data-dropdown].border-l-4.border-primary');
    const anyDropdown = document.querySelectorAll('[data-dropdown]').length;

    // Old indigo remnants in computed styles of links
    const a = document.querySelector('a.text-primary, .text-primary');
    let primaryColor = a ? getComputedStyle(a).color : null;

    return {
      title: document.title,
      brand,
      url: location.href,
      issues,
      h1: h1?.textContent?.trim()?.slice(0, 80) || null,
      sidebarDropdowns: anyDropdown,
      openDropdownBorder: !!openDropdown,
      primaryColor,
      bodyFont: getComputedStyle(document.body).fontFamily,
    };
  });

  await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: false });
  return findings;
}

async function main() {
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 900 },
  });
  const page = await context.newPage();
  const consoleErrors = [];
  const failed = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      const t = msg.text();
      if (/socket\.io|WebSocket|Failed to load resource/i.test(t)) return;
      consoleErrors.push(t);
    }
  });
  page.on('requestfailed', (req) => {
    if (!/^https?:/.test(req.url())) return;
    if (/socket\.io/i.test(req.url())) return;
    failed.push(`${req.url()} (${req.failure()?.errorText || ''})`);
  });

  const report = { pages: [], consoleErrors, failed };

  await page.goto(BASE + '/login', { waitUntil: 'domcontentloaded', timeout: 30000 });
  report.pages.push({ name: 'login', ...(await auditPage(page, 'login')) });

  // Login
  await page.fill('input[name="username"]', USER);
  await page.fill('input[name="password"]', PASS);
  await Promise.all([
    page.waitForURL((u) => !u.pathname.includes('/login'), { timeout: 20000 }),
    page.click('button[type="submit"], input[type="submit"]'),
  ]);

  // Find a project
  await page.goto(BASE + '/projects', { waitUntil: 'domcontentloaded' });
  const projectHref = await page.locator('a[href*="/projects/"]').evaluateAll((as) => {
    return as.map((a) => a.getAttribute('href')).find((h) => h && /\/projects\/\d+/.test(h)) || null;
  });

  for (const p of PAGES) {
    if (!p.auth) continue;
    await page.goto(BASE + p.path, { waitUntil: 'domcontentloaded', timeout: 30000 });
    await page.waitForTimeout(500);
    report.pages.push({ name: p.name, path: p.path, ...(await auditPage(page, p.name)) });
  }

  if (projectHref) {
    await page.goto(BASE + projectHref, { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(500);
    report.pages.push({ name: 'project-view', path: projectHref, ...(await auditPage(page, 'project-view')) });
  }

  // Client view if available
  await page.goto(BASE + '/clients/', { waitUntil: 'domcontentloaded' });
  const clientHref = await page.locator('a[href*="/clients/"]').evaluateAll((as) => {
    return as.map((a) => a.getAttribute('href')).find((h) => h && /\/clients\/\d+/.test(h)) || null;
  });
  if (clientHref) {
    await page.goto(BASE + clientHref, { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(400);
    report.pages.push({ name: 'client-view', path: clientHref, ...(await auditPage(page, 'client-view')) });
  }

  // Mobile
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(400);
  report.pages.push({ name: 'dashboard-mobile', ...(await auditPage(page, 'dashboard-mobile')) });
  await page.goto(BASE + '/projects', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(400);
  report.pages.push({ name: 'projects-mobile', ...(await auditPage(page, 'projects-mobile')) });
  if (projectHref) {
    await page.goto(BASE + projectHref, { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(400);
    report.pages.push({ name: 'project-view-mobile', ...(await auditPage(page, 'project-view-mobile')) });
  }

  fs.writeFileSync(path.join(OUT, 'report.json'), JSON.stringify(report, null, 2));

  console.log('\n=== UI AUDIT SUMMARY ===');
  let highCount = 0;
  for (const p of report.pages) {
    const highs = (p.issues || []).filter((i) => i.severity === 'high');
    const meds = (p.issues || []).filter((i) => i.severity === 'med');
    highCount += highs.length;
    console.log(`${p.name}: brand=${p.brand || '?'} h1=${(p.h1 || '-').slice(0, 40)} high=${highs.length} med=${meds.length}`);
    for (const i of p.issues || []) {
      if (i.severity === 'info') {
        console.log(`  [info] ${i.msg}`);
        continue;
      }
      console.log(`  [${i.severity}/${i.kind}] ${i.msg}`);
      (i.samples || []).forEach((s) => console.log(`    - ${s}`));
    }
  }
  if (failed.length) {
    console.log('\nFailed requests (sample):');
    [...new Set(failed)].slice(0, 15).forEach((f) => console.log(' ', f));
  }
  if (consoleErrors.length) {
    console.log('\nConsole errors (sample):');
    [...new Set(consoleErrors)].slice(0, 10).forEach((e) => console.log(' ', e));
  }
  console.log(`\nArtifacts: ${OUT}`);
  console.log(`High issues: ${highCount}`);
  await browser.close();
  process.exit(highCount > 0 ? 1 : 0);
}

main().catch((e) => {
  console.error(e);
  process.exit(2);
});
