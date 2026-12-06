"""Smoke tests for admin backups and API token management pages."""

import pytest

pytestmark = [pytest.mark.routes]


@pytest.mark.routes
def test_admin_backups_page(admin_authenticated_client, app, tmp_path):
    app.config["BACKUP_FOLDER"] = str(tmp_path / "backups")
    response = admin_authenticated_client.get("/admin/backups")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "backup" in body.lower() or "Backup" in body


@pytest.mark.routes
def test_admin_api_tokens_page(admin_authenticated_client):
    response = admin_authenticated_client.get("/admin/api-tokens")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "token" in body.lower() or "API" in body


@pytest.mark.routes
def test_admin_backups_requires_auth(client):
    response = client.get("/admin/backups", follow_redirects=False)
    assert response.status_code in (302, 401, 403)


@pytest.mark.routes
def test_admin_api_tokens_requires_auth(client):
    response = client.get("/admin/api-tokens", follow_redirects=False)
    assert response.status_code in (302, 401, 403)
