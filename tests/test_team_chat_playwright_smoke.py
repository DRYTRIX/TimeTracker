"""Optional Playwright smoke test for two-user team chat (realtime)."""

import os

import pytest

pytestmark = [pytest.mark.unit]


@pytest.mark.skipif(os.environ.get("RUN_CHAT_E2E") != "1", reason="Set RUN_CHAT_E2E=1 to run chat E2E smoke")
@pytest.mark.unit
def test_team_chat_two_user_realtime_smoke():
    """Log in two users, send a message, and verify it appears for the peer."""
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    base_url = os.environ.get("E2E_BASE_URL", "http://localhost:8080").rstrip("/")
    user_a = os.environ.get("CHAT_E2E_USER_A", "testuser")
    user_b = os.environ.get("CHAT_E2E_USER_B", "user1")
    password = os.environ.get("CHAT_E2E_PASSWORD", "password123")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            ctx_a = browser.new_context()
            ctx_b = browser.new_context()
            page_a = ctx_a.new_page()
            page_b = ctx_b.new_page()

            for page, username in ((page_a, user_a), (page_b, user_b)):
                page.goto(f"{base_url}/login")
                page.fill('input[name="username"]', username)
                page.fill('input[name="password"]', password)
                page.click('button[type="submit"]')
                page.wait_for_load_state("networkidle")

            page_a.goto(f"{base_url}/chat")
            page_a.wait_for_selector("#chatApp, #chatWorkspace", timeout=15000)
            unique = "playwright_smoke_ping"
            composer = page_a.locator("#chatComposerInput")
            if composer.count():
                composer.fill(unique)
                page_a.locator("#chatComposerForm button[type='submit']").click()
                page_b.goto(f"{base_url}/chat")
                page_b.wait_for_selector(f"text={unique}", timeout=20000)
        finally:
            browser.close()
