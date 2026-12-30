"""The Android closed test: tester page, banner, and what the app's login token may read."""

import pytest

from app import db
from app.models import User

pytestmark = [pytest.mark.integration]

GROUP = "https://groups.google.com/g/timetracker-testers"


def test_page_is_public_and_lists_the_steps(app, client):
    app.config["TESTER_GROUP_URL"] = GROUP
    response = client.get("/testers")
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    for link in (
        GROUP,
        "https://play.google.com/apps/testing/com.timetracker.mobile",
        "https://play.google.com/store/apps/details?id=com.timetracker.mobile",
    ):
        assert f'href="{link}"' in page


@pytest.mark.parametrize("value", ["", None, "http://groups.google.com/g/x", 'javascript:alert(1)//https://x"'])
def test_everything_is_off_without_a_valid_group(app, client, value):
    app.config["TESTER_GROUP_URL"] = value
    assert client.get("/testers").status_code == 404
    assert "testerBanner" not in client.get("/login").get_data(as_text=True)


def test_banner_and_footer_link(app, client, authenticated_client):
    app.config["TESTER_GROUP_URL"] = GROUP
    about = authenticated_client.get("/about").get_data(as_text=True)
    assert 'id="testerBanner"' in about
    assert about.count('href="/testers"') == 2


def test_admins_get_the_link_but_no_banner(app, admin_authenticated_client):
    app.config["TESTER_GROUP_URL"] = GROUP
    about = admin_authenticated_client.get("/about").get_data(as_text=True)
    assert 'href="/testers"' in about
    assert 'id="testerBanner"' not in about


def test_app_login_token_reads_its_own_user_but_cannot_erase_it(app, client):
    user = User(username="beta-tester", role="user")
    user.set_password("a-long-password-1")
    db.session.add(user)
    db.session.commit()
    login = client.post("/api/v1/auth/login", json={"username": "beta-tester", "password": "a-long-password-1"})
    headers = {"Authorization": f"Bearer {login.get_json()['token']}"}

    me = client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200
    assert me.get_json()["user"]["username"] == "beta-tester"
    assert client.get("/api/v1/users", headers=headers).status_code == 403
    assert client.post("/api/v1/users/me/erase", headers=headers, json={"confirm": True}).status_code == 403
