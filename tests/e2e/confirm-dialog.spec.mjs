import { test, expect } from '@playwright/test';
import { login } from './helpers.mjs';

/**
 * Smoke-test declarative data-confirm → ttConfirm dialog.
 * Injects a trigger so the check does not depend on seeded destructive UI.
 */
test.describe('Shared confirm dialog', () => {
  test('data-confirm opens tt dialog and cancel dismisses it', async ({ page }) => {
    test.skip(!(await login(page)), 'E2E_USERNAME not configured');

    await page.goto('/', { waitUntil: 'load' });
    await expect(page.locator('body')).toBeVisible();

    await page.evaluate(() => {
      const existing = document.getElementById('tt-e2e-confirm');
      if (existing) existing.remove();
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.id = 'tt-e2e-confirm';
      btn.setAttribute('data-confirm', 'Delete test item?');
      btn.setAttribute('data-confirm-variant', 'danger');
      btn.textContent = 'E2E Delete';
      document.body.appendChild(btn);
    });

    await page.click('#tt-e2e-confirm');
    const dialog = page.locator('#tt-dialog-root [role="dialog"]');
    await expect(dialog).toBeVisible();
    await expect(page.locator('#tt-dialog-desc')).toHaveText('Delete test item?');

    await page.locator('#tt-dialog-root button', { hasText: 'Cancel' }).click();
    await expect(dialog).toHaveCount(0);
  });

  test('data-confirm confirm resolves and allows a follow-up click', async ({ page }) => {
    test.skip(!(await login(page)), 'E2E_USERNAME not configured');

    await page.goto('/', { waitUntil: 'load' });

    await page.evaluate(() => {
      window.__ttE2eConfirmed = false;
      const existing = document.getElementById('tt-e2e-confirm-ok');
      if (existing) existing.remove();
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.id = 'tt-e2e-confirm-ok';
      btn.setAttribute('data-confirm', 'Proceed with test?');
      btn.addEventListener('click', () => {
        // Second click (after confirm bypass) marks success.
        if (btn.getAttribute('data-tt-confirm-bypass') === '1') {
          window.__ttE2eConfirmed = true;
        }
      });
      document.body.appendChild(btn);
    });

    await page.click('#tt-e2e-confirm-ok');
    await expect(page.locator('#tt-dialog-root [role="dialog"]')).toBeVisible();
    await page.locator('#tt-dialog-root button', { hasText: 'OK' }).click();
    await expect.poll(() => page.evaluate(() => window.__ttE2eConfirmed)).toBe(true);
  });
});
