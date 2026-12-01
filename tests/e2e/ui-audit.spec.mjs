import { test, expect } from '@playwright/test';
import { login, collectPageProblems, USERNAME } from './helpers.mjs';
import fs from 'node:fs';
import path from 'node:path';

const OUT = path.resolve('tests/e2e/artifacts/ui-audit');
fs.mkdirSync(OUT, { recursive: true });

const PAGES = [
  { name: 'login', path: '/login', auth: false },
  { name: 'dashboard', path: '/', auth: true },
  { name: 'timer', path: '/timer/', auth: true },
  { name: 'projects', path: '/projects/', auth: true },
  { name: 'project-view', path: null, auth: true }, // filled after projects list
  { name: 'clients', path: '/clients/', auth: true },
  { name: 'invoices', path: '/invoices/', auth: true },
  { name: 'about', path: '/about', auth: true },
  { name: 'donate', path: '/donate', auth: true },
  { name: 'reports', path: '/reports/', auth: true },
];

async function auditPage(page, name) {
  const findings = await page.evaluate(() => {
    const issues = [];
    const cs = getComputedStyle(document.documentElement);
    const brand = cs.getPropertyValue('--brand-primary').trim();
    if (brand && brand.toLowerCase() !== '#1b4d89') {
      issues.push({ severity: 'high', kind: 'token', msg: `Unexpected --brand-primary: ${brand}` });
    }

    // Font faces loaded?
    const faces = [...document.fonts].map((f) => f.family);
    if (!faces.some((f) => /IBM Plex Sans/i.test(f))) {
      issues.push({ severity: 'med', kind: 'font', msg: 'IBM Plex Sans not in document.fonts' });
    }
    if (!faces.some((f) => /Inter/i.test(f))) {
      issues.push({ severity: 'med', kind: 'font', msg: 'Inter not in document.fonts' });
    }

    // Rainbow / ad-hoc solid CTAs (legacy pattern)
    const rainbow = [];
    document.querySelectorAll('a, button').forEach((el) => {
      const c = el.className?.toString?.() || '';
      if (/bg-(purple|teal|rose|indigo|emerald|amber|green|red|blue)-[56]00/.test(c) && !/btn/.test(c)) {
        rainbow.push(`${el.tagName.toLowerCase()}: ${c.slice(0, 120)}`);
      }
    });
    if (rainbow.length) {
      issues.push({
        severity: 'high',
        kind: 'buttons',
        msg: `${rainbow.length} raw colored CTA(s)`,
        samples: rainbow.slice(0, 8),
      });
    }

    // Card shell drift
    const looseCards = [];
    document.querySelectorAll('[class*="rounded-lg"][class*="shadow"]').forEach((el) => {
      const c = el.className.toString();
      if (/shadow(?!-tt)/.test(c) && !/\bcard\b/.test(c) && /bg-card/.test(c)) {
        looseCards.push(c.slice(0, 100));
      }
    });
    if (looseCards.length) {
      issues.push({
        severity: 'med',
        kind: 'cards',
        msg: `${looseCards.length} card-like shells without .card`,
        samples: looseCards.slice(0, 5),
      });
    }

    // Horizontal overflow
    if (document.documentElement.scrollWidth > window.innerWidth + 2) {
      issues.push({
        severity: 'high',
        kind: 'layout',
        msg: `Horizontal overflow: scrollWidth=${document.documentElement.scrollWidth} vs innerWidth=${window.innerWidth}`,
      });
    }

    // Broken images
    const brokenImgs = [...document.images].filter((img) => !img.complete || img.naturalWidth === 0);
    if (brokenImgs.length) {
      issues.push({
        severity: 'med',
        kind: 'assets',
        msg: `${brokenImgs.length} broken image(s)`,
        samples: brokenImgs.slice(0, 5).map((i) => i.src),
      });
    }

    // Heading font
    const h1 = document.querySelector('h1');
    if (h1) {
      const ff = getComputedStyle(h1).fontFamily;
      if (!/IBM Plex Sans|Inter/i.test(ff)) {
        issues.push({ severity: 'low', kind: 'font', msg: `h1 font-family unexpected: ${ff}` });
      }
    }

    // Primary button sample
    const primary = document.querySelector('.btn-primary');
    if (primary) {
      const bg = getComputedStyle(primary).backgroundColor;
      issues.push({ severity: 'info', kind: 'sample', msg: `.btn-primary background: ${bg}` });
    }

    // Live timer accent if present
    const live = document.querySelector('.text-live, #timer-display');
    if (live) {
      issues.push({
        severity: 'info',
        kind: 'sample',
        msg: `timer color: ${getComputedStyle(live).color} classes=${live.className}`,
      });
    }

    return {
      title: document.title,
      brand,
      url: location.href,
      issues,
      h1: h1?.textContent?.trim()?.slice(0, 80) || null,
    };
  });

  await page.screenshot({
    path: path.join(OUT, `${name}.png`),
    fullPage: false,
  });

  return findings;
}

test.describe('UI visual audit (Chronograph)', () => {
  test('crawl key pages and report styling issues', async ({ page }) => {
    test.setTimeout(180_000);
    const problems = collectPageProblems(page);
    const report = { pages: [], console: problems };

    // Login page first
    await page.goto('/login', { waitUntil: 'domcontentloaded' });
    report.pages.push({ name: 'login', ...(await auditPage(page, 'login')) });

    test.skip(!USERNAME, 'Set E2E_USERNAME / E2E_PASSWORD to audit authenticated pages');

    const ok = await login(page);
    expect(ok).toBeTruthy();

    // Discover first project link
    let projectViewPath = null;
    await page.goto('/projects/', { waitUntil: 'domcontentloaded' });
    const href = await page.locator('a[href*="/projects/"]').evaluateAll((as) => {
      const hit = as.map((a) => a.getAttribute('href')).find((h) => h && /\/projects\/\d+/.test(h));
      return hit || null;
    });
    projectViewPath = href;

    for (const p of PAGES) {
      if (!p.auth) continue;
      if (p.name === 'login') continue;
      let target = p.path;
      if (p.name === 'project-view') {
        if (!projectViewPath) continue;
        target = projectViewPath;
      }
      await page.goto(target, { waitUntil: 'domcontentloaded' });
      // Allow fonts
      await page.waitForTimeout(400);
      const result = await auditPage(page, p.name);
      report.pages.push({ name: p.name, path: target, ...result });
    }

    // Mobile viewport spot-check dashboard
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(400);
    report.pages.push({ name: 'dashboard-mobile', ...(await auditPage(page, 'dashboard-mobile')) });

    const reportPath = path.join(OUT, 'report.json');
    fs.writeFileSync(reportPath, JSON.stringify(report, null, 2));

    const high = report.pages.flatMap((p) =>
      (p.issues || [])
        .filter((i) => i.severity === 'high')
        .map((i) => `${p.name}: ${i.msg}${i.samples ? ' | ' + i.samples.join('; ') : ''}`)
    );

    console.log('\n=== UI AUDIT SUMMARY ===');
    for (const p of report.pages) {
      const highs = (p.issues || []).filter((i) => i.severity === 'high').length;
      const meds = (p.issues || []).filter((i) => i.severity === 'med').length;
      console.log(`${p.name}: brand=${p.brand || '?'} h1=${p.h1 || '-'} high=${highs} med=${meds}`);
      for (const i of p.issues || []) {
        if (i.severity === 'info') continue;
        console.log(`  [${i.severity}/${i.kind}] ${i.msg}`);
        if (i.samples) i.samples.forEach((s) => console.log(`    - ${s}`));
      }
    }
    if (problems.errors.length) {
      console.log('Console errors:', problems.errors.slice(0, 10));
    }
    if (problems.failedRequests.length) {
      console.log('Failed requests:', problems.failedRequests.slice(0, 10));
    }
    console.log(`Report written to ${reportPath}`);

    // Soft fail on high severity so we iterate
    expect(high, `High-severity UI issues:\n${high.join('\n')}`).toEqual([]);
  });
});
