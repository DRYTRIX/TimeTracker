"""Tests for main dashboard widget layout preferences (order + freeform grid)."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app import db
from app.models import User
from app.models.dashboard_layout import (
    DEFAULT_GRID,
    DEFAULT_WIDGET_ORDER,
    get_effective_grid,
    get_effective_layout,
    normalize_grid,
)

pytestmark = [pytest.mark.unit, pytest.mark.routes]


class TestGetEffectiveLayout:
    def test_default_when_null(self):
        user = SimpleNamespace(
            dashboard_widget_ids=None,
            dashboard_widget_order=None,
            dashboard_grid=None,
        )
        ids, order = get_effective_layout(user)
        assert ids == list(DEFAULT_WIDGET_ORDER)
        assert order == list(DEFAULT_WIDGET_ORDER)

    def test_filters_invalid_and_fills_order(self):
        user = SimpleNamespace(
            dashboard_widget_ids=["insights", "bogus", "recent_entries"],
            dashboard_widget_order=["recent_entries"],
            dashboard_grid=None,
        )
        ids, order = get_effective_layout(user)
        assert set(ids) == {"insights", "recent_entries"}
        assert order[0] == "recent_entries"
        assert "insights" in order

    def test_empty_ids_falls_back_to_default(self):
        user = SimpleNamespace(
            dashboard_widget_ids=[],
            dashboard_widget_order=[],
            dashboard_grid=None,
        )
        ids, order = get_effective_layout(user)
        assert ids == list(DEFAULT_WIDGET_ORDER)
        assert order == list(DEFAULT_WIDGET_ORDER)

    def test_grid_is_source_of_truth(self):
        user = SimpleNamespace(
            dashboard_widget_ids=["insights"],
            dashboard_widget_order=["insights"],
            dashboard_grid=[
                {"id": "quick_log", "x": 0, "y": 0, "w": 6, "h": 4},
                {"id": "recent_entries", "x": 6, "y": 0, "w": 6, "h": 4},
            ],
        )
        ids, order = get_effective_layout(user)
        assert ids == ["quick_log", "recent_entries"]
        assert order == ["quick_log", "recent_entries"]
        grid = get_effective_grid(user)
        assert grid[0]["id"] == "quick_log"
        assert grid[0]["w"] == 6


class TestNormalizeGrid:
    def test_rejects_unknown_and_clamps(self):
        cleaned = normalize_grid(
            [
                {"id": "bogus", "x": 0, "y": 0, "w": 4, "h": 3},
                {"id": "insights", "x": 20, "y": -1, "w": 20, "h": 1},
            ]
        )
        assert cleaned is not None
        assert len(cleaned) == 1
        assert cleaned[0]["id"] == "insights"
        assert cleaned[0]["w"] == 12
        assert cleaned[0]["x"] == 0
        assert cleaned[0]["h"] >= 5


class TestMainDashboardPreferencesApi:
    def test_get_default(self, authenticated_client, user):
        response = authenticated_client.get("/dashboard/preferences")
        assert response.status_code == 200
        data = response.get_json()
        assert data["widget_ids"] == list(DEFAULT_WIDGET_ORDER)
        assert data["widget_order"] == list(DEFAULT_WIDGET_ORDER)
        assert isinstance(data["grid"], list)
        assert len(data["grid"]) == len(DEFAULT_GRID)
        assert data["grid"][0]["id"] == DEFAULT_GRID[0]["id"]

    def test_post_and_get_round_trip(self, authenticated_client, app, user):
        payload = {
            "widget_ids": ["recent_entries", "insights"],
            "widget_order": ["insights", "recent_entries"],
        }
        post_resp = authenticated_client.post(
            "/dashboard/preferences",
            json=payload,
            headers={"Content-Type": "application/json"},
        )
        assert post_resp.status_code == 200
        body = post_resp.get_json()
        assert set(body["widget_ids"]) == {"recent_entries", "insights"}
        assert set(body["widget_order"]) == {"recent_entries", "insights"}
        assert "grid" in body
        assert {g["id"] for g in body["grid"]} == {"recent_entries", "insights"}

        get_resp = authenticated_client.get("/dashboard/preferences")
        assert get_resp.status_code == 200
        data = get_resp.get_json()
        # Effective layout is derived from saved grid (reading order).
        assert set(data["widget_ids"]) == {"recent_entries", "insights"}
        assert set(data["grid"][i]["id"] for i in range(len(data["grid"]))) == {
            "recent_entries",
            "insights",
        }

        with app.app_context():
            saved = db.session.get(User, user.id)
            assert set(saved.dashboard_widget_ids) == {"recent_entries", "insights"}
            assert saved.dashboard_grid is not None

    def test_post_grid_round_trip(self, authenticated_client, app, user):
        grid = [
            {"id": "recent_entries", "x": 0, "y": 0, "w": 8, "h": 5},
            {"id": "quick_log", "x": 8, "y": 0, "w": 4, "h": 5},
        ]
        post_resp = authenticated_client.post(
            "/dashboard/preferences",
            json={"grid": grid},
            headers={"Content-Type": "application/json"},
        )
        assert post_resp.status_code == 200
        data = post_resp.get_json()
        assert data["widget_ids"] == ["recent_entries", "quick_log"]
        assert data["grid"][0]["w"] == 8
        assert data["grid"][1]["x"] == 8

        get_resp = authenticated_client.get("/dashboard/preferences")
        assert get_resp.get_json()["grid"][0]["id"] == "recent_entries"

        with app.app_context():
            saved = db.session.get(User, user.id)
            assert saved.dashboard_grid[0]["id"] == "recent_entries"

    def test_reject_invalid_grid_widget(self, authenticated_client):
        response = authenticated_client.post(
            "/dashboard/preferences",
            json={"grid": [{"id": "not_a_widget", "x": 0, "y": 0, "w": 4, "h": 3}]},
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 400

    def test_reject_invalid_widget_id(self, authenticated_client):
        response = authenticated_client.post(
            "/dashboard/preferences",
            json={"widget_ids": ["insights", "not_a_widget"]},
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 400

    def test_reject_empty_widget_ids(self, authenticated_client):
        response = authenticated_client.post(
            "/dashboard/preferences",
            json={"widget_ids": []},
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 400

    def test_reset_clears_prefs(self, authenticated_client, app, user):
        authenticated_client.post(
            "/dashboard/preferences",
            json={"grid": [{"id": "insights", "x": 0, "y": 0, "w": 12, "h": 6}]},
            headers={"Content-Type": "application/json"},
        )
        reset_resp = authenticated_client.post(
            "/dashboard/preferences",
            json={"reset": True},
            headers={"Content-Type": "application/json"},
        )
        assert reset_resp.status_code == 200
        data = reset_resp.get_json()
        assert data["widget_ids"] == list(DEFAULT_WIDGET_ORDER)
        assert len(data["grid"]) == len(DEFAULT_GRID)

        with app.app_context():
            saved = db.session.get(User, user.id)
            assert saved.dashboard_widget_ids is None
            assert saved.dashboard_widget_order is None
            assert saved.dashboard_grid is None

    def test_require_auth(self, client):
        response = client.get("/dashboard/preferences")
        assert response.status_code in (302, 401, 403)


class TestMainDashboardPreferenceRender:
    def test_hidden_widget_omitted_from_grid(self, authenticated_client, app, user):
        save_resp = authenticated_client.post(
            "/dashboard/preferences",
            json={
                "grid": [
                    {"id": "quick_log", "x": 0, "y": 0, "w": 6, "h": 4},
                    {"id": "recent_entries", "x": 6, "y": 0, "w": 6, "h": 5},
                ]
            },
            headers={"Content-Type": "application/json"},
        )
        assert save_resp.status_code == 200

        with patch("app.routes.main.track_page_view"):
            response = authenticated_client.get("/dashboard")
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        assert 'data-dashboard-widget="timer"' in html
        assert 'id="dashboard-grid"' in html
        assert 'gs-id="recent_entries"' in html
        assert 'gs-id="quick_log"' in html
        assert "dashboard-customize-btn" in html
        assert 'data-widget-template="insights"' in html
        assert 'data-widget-template="top_projects"' in html
        # Visible widgets are not duplicated into the hidden template store
        assert 'data-widget-template="recent_entries"' not in html

    def test_default_render_includes_customize_and_timer(self, authenticated_client):
        with patch("app.routes.main.track_page_view"):
            response = authenticated_client.get("/dashboard")
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        assert 'data-dashboard-widget="timer"' in html
        assert "dashboard-customize-btn" in html
        assert 'gs-id="recent_entries"' in html
        assert "gridstack-all.js" in html
        assert "dashboard-grid.js" in html

    def test_legacy_ids_only_still_render(self, authenticated_client, app, user):
        """Ids/order without dashboard_grid still pack into a grid for render."""
        assert (
            authenticated_client.post(
                "/dashboard/preferences",
                json={
                    "widget_ids": ["today_progress", "recent_activity"],
                    "widget_order": ["recent_activity", "today_progress"],
                },
                headers={"Content-Type": "application/json"},
            ).status_code
            == 200
        )
        # Simulate pre-grid prefs: keep ids/order, clear stored grid.
        with app.app_context():
            saved = db.session.get(User, user.id)
            saved.dashboard_grid = None
            db.session.commit()

        with patch("app.routes.main.track_page_view"):
            response = authenticated_client.get("/dashboard")
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        assert 'gs-id="today_progress"' in html
        assert 'gs-id="recent_activity"' in html
        assert 'data-widget-template="insights"' in html
        assert 'data-widget-template="workday"' in html
        assert 'data-widget-template="today_progress"' not in html
        assert 'data-widget-template="recent_activity"' not in html
