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

  test('deleting a time entry from the edit dialog asks for confirmation on top of it', async ({ page }) => {
    test.skip(!(await login(page)), 'E2E_USERNAME not configured');

    // Unique per run, so the row found below is this run's entry even if the database already has entries.
    const tag = `confirm-layer-${Date.now()}`;
    await page.goto('/timesheet/', { waitUntil: 'load' });
    const csrf = () => page.locator('meta[name="csrf-token"]').getAttribute('content');

    // Setup through the app's own endpoints: a client, a project under it, and one entry for the day the page shows.
    const clientRes = await page.request.post('/clients/create', {
      form: { name: `Client ${tag}`, csrf_token: await csrf() },
      headers: { 'X-CSRFToken': await csrf() },
    });
    expect(clientRes.status()).toBe(200);
    const clientId = clientRes.url().match(/\/clients\/(\d+)/)[1];

    const projectRes = await page.request.post('/projects/create', {
      form: { name: `Project ${tag}`, client_id: clientId, csrf_token: await csrf() },
      headers: { 'X-CSRFToken': await csrf() },
    });
    expect(projectRes.status()).toBe(200);
    const projectId = projectRes.url().match(/\/projects\/(\d+)/)[1];

    const day = await page.locator('#timesheet-day').getAttribute('data-day');
    const entryRes = await page.request.post('/timesheet/api/entries', {
      data: { project_id: Number(projectId), hours: '1:30', date: day, notes: tag },
      headers: { 'X-CSRFToken': await csrf(), 'X-Requested-With': 'XMLHttpRequest' },
    });
    expect(entryRes.status()).toBe(201);

    await page.reload({ waitUntil: 'load' });
    const row = page.locator('[data-ts-entry]:visible', { hasText: tag });
    await expect(row).toHaveCount(1);
    await row.locator('[data-ts-edit]:visible').first().click();
    await expect(page.locator('#ts-dialog')).toBeVisible();

    const confirm = page.locator('#tt-dialog-root [role="dialog"]');
    await page.locator('#ts-dialog [data-ts-delete]').click();
    await expect(confirm).toBeVisible();

    await page.locator('#tt-dialog-root button', { hasText: 'Cancel' }).click({ timeout: 5_000 });
    await expect(confirm).toHaveCount(0);
    await expect(page.locator('#ts-dialog')).toBeVisible();
    await expect(row).toHaveCount(1);

    await page.locator('#ts-dialog [data-ts-delete]').click();
    await expect(confirm).toBeVisible();
    const deleted = page.waitForResponse(
      (r) => r.request().method() === 'DELETE' && r.url().includes('/timesheet/api/entries/')
    );
    await page.locator('#tt-dialog-root button', { hasText: 'OK' }).click({ timeout: 5_000 });
    expect((await deleted).ok()).toBe(true);

    // The app reloads the page itself after the DELETE; wait for that reload instead of racing it.
    await expect(row).toHaveCount(0);
    await expect(page.locator('#timesheet-day')).toBeVisible();
    await expect(row).toHaveCount(0);
  });
});
