"""Android closed test: how people join it from the web app.

Google Play asks new apps for testers who stay opted in for a while. Recruiting is
on while TESTER_GROUP_URL names the Google Group that is the test's tester list;
without it the page, the banner and the footer link are all off, so other people's
installations don't advertise a test they have nothing to do with.
"""

import re

from flask import current_app

PLAY_PACKAGE = "com.timetracker.mobile"
PLAY_OPT_IN_URL = f"https://play.google.com/apps/testing/{PLAY_PACKAGE}"
PLAY_STORE_URL = f"https://play.google.com/store/apps/details?id={PLAY_PACKAGE}"

_HTTPS_URL = re.compile(r"https://[^\s\"'<>]+")


def tester_group_url() -> str:
    """The tester group's join page, or "" when none (or no valid one) is set."""
    raw = (current_app.config.get("TESTER_GROUP_URL") or "").strip()
    return raw if _HTTPS_URL.fullmatch(raw) else ""
