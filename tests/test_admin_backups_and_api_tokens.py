"""Smoke tests for admin backups and API token management pages."""

from pathlib import Path

import pytest
from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po
from flask_babel import refresh

from app import db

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


@pytest.mark.routes
def test_admin_api_tokens_create_dialog_follows_user_language(
    admin_authenticated_client, admin_user, app, tmp_path, monkeypatch
):
    """The header button and the create-token dialog use the user's locale (#1072)."""
    # The real German catalog, compiled in a temporary directory as a clean
    # checkout has no .mo files. Three of the strings are not in it yet: give
    # them test translations, so that the test sees each string go through _().
    catalog_path = Path(app.root_path).parent / "translations/de/LC_MESSAGES/messages.po"
    with catalog_path.open(encoding="utf-8") as source:
        catalog = read_po(source)
    new_strings = {
        "Create Token": "Token erstellen (test)",
        "A descriptive name for this token": "Name des Tokens (test)",
        "Expires In (days)": "Läuft ab in (Tagen) (test)",
        "Leave empty for tokens that never expire": "Leer lassen (test)",
    }
    for msgid, msgstr in new_strings.items():
        assert not (catalog.get(msgid) and catalog.get(msgid).string), msgid
        catalog.add(msgid, msgstr)
    compiled_path = tmp_path / "de/LC_MESSAGES/messages.mo"
    compiled_path.parent.mkdir(parents=True)
    with compiled_path.open("wb") as target:
        write_mo(target, catalog)
    monkeypatch.setattr(app.extensions["babel"], "translation_directories", [str(tmp_path)])
    # The loaded catalogs are cached on the module-level Babel, across apps:
    # start from an empty cache, and leave the earlier one in place afterwards.
    monkeypatch.setattr(app.extensions["babel"].instance.domain_instance, "cache", {})

    with app.app_context():
        admin_user.preferred_language = "de"
        db.session.commit()
    refresh()

    response = admin_authenticated_client.get("/admin/api-tokens")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    button = html.split('onclick="showCreateTokenModal()"', 1)[1].split("</button>", 1)[0]
    form = html.split('id="createTokenForm"', 1)[1].split("</form>", 1)[0]

    assert "Token erstellen (test)" in button
    assert "Create Token" not in button
    for translated in ("Beschreibung", "Benutzer", "Bereiche", "Stornieren", *new_strings.values()):
        assert translated in form
    for english in ("Description", "User *", "Scopes *", "Cancel", *new_strings):
        assert english not in form
