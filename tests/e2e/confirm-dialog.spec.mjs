import { test, expect } from '@playwright/test';
import { login } from './helpers.mjs';

/**
 * Smoke-test declarative data-confirm → ttConfirm dialog.
 * Injects a fixed, high-z-index trigger so overlays cannot block the click.
 */
async function injectConfirmTrigger(page, { id, message, onBypass = false }) {
  await page.evaluate(
    ({ id, message, onBypass }) => {
      const existing = document.getElementById(id);
      if (existing) existing.remove();
      if (onBypass) window.__ttE2eConfirmed = false;

      const btn = document.createElement('button');
      btn.type = 'button';
      btn.id = id;
      btn.setAttribute('data-confirm', message);
      btn.setAttribute('data-confirm-variant', 'danger');
      btn.textContent = 'E2E Confirm';
      btn.style.cssText =
        'position:fixed;top:12px;left:12px;z-index:2147483647;padding:12px 16px;background:#0ea5e9;color:#fff;border:0;border-radius:8px;';
      if (onBypass) {
        btn.addEventListener('click', () => {
          if (btn.getAttribute('data-tt-confirm-bypass') === '1') {
            window.__ttE2eConfirmed = true;
          }
        });
      }
      document.body.appendChild(btn);
    },
    { id, message, onBypass }
  );
  await expect(page.locator(`#${id}`)).toBeVisible();
}

test.describe('Shared confirm dialog', () => {
  test('data-confirm opens tt dialog and cancel dismisses it', async ({ page }) => {
    test.skip(!(await login(page)), 'E2E_USERNAME not configured');

    await page.goto('/', { waitUntil: 'load' });
    await injectConfirmTrigger(page, { id: 'tt-e2e-confirm', message: 'Delete test item?' });

    await page.locator('#tt-e2e-confirm').click({ force: true });
    const dialog = page.locator('#tt-dialog-root [role="dialog"]');
    await expect(dialog).toBeVisible();
    await expect(page.locator('#tt-dialog-desc')).toHaveText('Delete test item?');

    await page.locator('#tt-dialog-root button', { hasText: 'Cancel' }).click();
    await expect(dialog).toHaveCount(0);
  });

  test('data-confirm confirm resolves and allows a follow-up click', async ({ page }) => {
    test.skip(!(await login(page)), 'E2E_USERNAME not configured');

    await page.goto('/', { waitUntil: 'load' });
    await injectConfirmTrigger(page, {
      id: 'tt-e2e-confirm-ok',
      message: 'Proceed with test?',
      onBypass: true,
    });

    await page.locator('#tt-e2e-confirm-ok').click({ force: true });
    await expect(page.locator('#tt-dialog-root [role="dialog"]')).toBeVisible();
    await page.locator('#tt-dialog-root button', { hasText: 'OK' }).click();
    await expect.poll(() => page.evaluate(() => window.__ttE2eConfirmed)).toBe(true);
  });
});
