import { test, expect } from '@playwright/test';
import { login } from './helpers.mjs';

/** Payload the server sends for an hours_milestone prompt (see app/routes/main.py). */
const MILESTONE_PROMPT = {
  variant: 'hours_milestone',
  celebration: true,
  milestone: 100,
  title: 'Milestone reached!',
  message: 'You have tracked 100 hours. Become a Supporter to fund development.',
};

/** Point in the top bar, left of centre so it sits on the search box, not on a button. */
const OVER_TOP_BAR = { x: 700, y: 36 };

/**
 * Serve the dashboard with the milestone payload in place. The template only emits the
 * payload script when the server picks a prompt, so the document is rewritten here with
 * the same inline script shape and the page's own CSP nonce.
 */
async function withMilestonePrompt(page) {
  await page.route(
    (url) => new URL(url).pathname === '/',
    async (route) => {
      if (route.request().resourceType() !== 'document') {
        await route.continue();
        return;
      }
      const response = await route.fetch();
      const html = await response.text();
      const nonce = html.match(/nonce="([^"]+)"/)?.[1];
      if (!nonce) throw new Error('dashboard HTML has no CSP nonce to reuse');
      const script = `<script nonce="${nonce}">window.__TT_DASHBOARD_SUPPORT_PROMPT = ${JSON.stringify(MILESTONE_PROMPT)};</script>`;
      const patched = html.replace('</body>', `${script}</body>`);
      await route.fulfill({ response, body: patched });
    }
  );
}

test.describe('Script-built overlays', () => {
  test.beforeEach(async ({ page }) => {
    // Keep the desktop spotlight tour from starting over the page under test.
    await page.addInitScript(() => localStorage.setItem('onboarding_completed', 'true'));
  });

  test('milestone popup opens above the top bar', async ({ page }) => {
    test.skip(!(await login(page)), 'E2E_USERNAME not configured');

    await withMilestonePrompt(page);
    await page.goto('/', { waitUntil: 'load' });

    const popup = page.locator('#supportMilestoneCelebration');
    await expect(popup).toBeVisible();

    const backdrop = popup.locator('[data-milestone-dismiss]').first();
    await backdrop.click({ position: OVER_TOP_BAR, timeout: 5_000 });
    await expect(popup).toHaveCount(0);
  });

  test('contextual help popup opens above the top bar', async ({ page }) => {
    test.skip(!(await login(page)), 'E2E_USERNAME not configured');

    await page.goto('/', { waitUntil: 'load' });
    await page.evaluate(() => window.enhancedOnboarding.showContextualHelp('kanban-help'));

    const popup = page.locator('div.fixed.inset-0', {
      has: page.locator('h3', { hasText: 'Kanban Board Help' }),
    });
    await expect(popup).toBeVisible();

    const backdrop = popup.locator('div.absolute.inset-0').first();
    await backdrop.click({ position: OVER_TOP_BAR, timeout: 5_000 });
    await expect(popup).toHaveCount(0);
  });

  test('mobile getting-started sheet opens above the bottom navigation', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    test.skip(!(await login(page)), 'E2E_USERNAME not configured');

    await page.goto('/', { waitUntil: 'load' });
    await page.evaluate(() => window.onboardingManager.showMobileChecklist());

    // The sheet wrapper has no box of its own (both children are fixed), so wait on its button.
    const sheet = page.locator('#tt-onboarding-sheet');
    const gotIt = sheet.getByRole('button', { name: 'Got it' });
    await expect(gotIt).toBeVisible();

    await gotIt.click({ timeout: 5_000 });
    await expect(sheet).toHaveCount(0);
  });
});
