import { test, expect } from '@playwright/test';
import { login } from './helpers.mjs';

/** Top bar menus rendered in partials/_topbar.html, outside #sidebar. */
const TOPBAR_MENUS = ['toolsOverflowMenu', 'langDropdown', 'userDropdown'];

async function expectMenuToggles(page, id) {
  const btn = page.locator(`[data-dropdown="${id}"]`);
  const menu = page.locator(`#${id}`);

  await btn.click();
  await expect(menu, `#${id} should open on first click`).toBeVisible();
  await expect(btn).toHaveAttribute('aria-expanded', 'true');

  await btn.click();
  await expect(menu, `#${id} should close on second click`).toBeHidden();
  await expect(btn).toHaveAttribute('aria-expanded', 'false');
}

test.describe('Top bar menus', () => {
  test('each top bar menu opens and closes with the sidebar expanded', async ({ page }) => {
    test.skip(!(await login(page)), 'E2E_USERNAME not configured');

    await page.goto('/', { waitUntil: 'load' });
    for (const id of TOPBAR_MENUS) {
      await expectMenuToggles(page, id);
    }
  });

  test('each top bar menu opens and closes with the sidebar collapsed', async ({ page }) => {
    test.skip(!(await login(page)), 'E2E_USERNAME not configured');

    await page.goto('/', { waitUntil: 'load' });
    await page.locator('#sidebarCollapseBtn').click();
    await expect
      .poll(() =>
        page.evaluate(
          () =>
            document.documentElement.classList.contains('sidebar-collapsed') ||
            !!document.getElementById('appShell')?.classList.contains('sidebar-collapsed')
        )
      )
      .toBe(true);

    for (const id of TOPBAR_MENUS) {
      await expectMenuToggles(page, id);
    }
  });

  test('opening a top bar menu does not close an open sidebar section', async ({ page }) => {
    test.skip(!(await login(page)), 'E2E_USERNAME not configured');

    await page.goto('/', { waitUntil: 'load' });
    const adminBtn = page.locator('[data-dropdown="adminDropdown"]');
    const adminSection = page.locator('#adminDropdown');

    await adminBtn.click();
    await expect(adminSection).toBeVisible();

    await page.locator('[data-dropdown="userDropdown"]').click();
    await expect(page.locator('#userDropdown')).toBeVisible();
    await expect(adminSection).toBeVisible();

    await adminBtn.click();
    await expect(adminSection).toBeHidden();
  });
});
