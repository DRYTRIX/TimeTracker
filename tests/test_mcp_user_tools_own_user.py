"""The "my" MCP tools act on the caller's own entries, also when the caller is an admin.

The time-entries API returns everyone's entries to an admin unless user_id is passed.
"""

from __future__ import annotations

import asyncio
import json
from unittest.mock import patch

import pytest
from mcp.server.fastmcp import FastMCP

from mcp_server import tools_user

pytestmark = [pytest.mark.unit]

ME = {"user": {"id": 4}, "is_admin": True, "standard_hours_per_day": 8.0}


class FakeClient:
    def __init__(self, entries=None):
        self.calls = []
        self.entries = entries or {}

    def get(self, path, **params):
        self.calls.append(("GET", path, params))
        if path == "/api/v1/projects":
            return {"projects": [{"id": 1, "name": "Website"}, {"id": 2, "name": "Audit"}]}
        if path == "/api/v1/tasks":
            tasks = {1: [{"id": 11, "name": "Design"}, {"id": 12, "name": "Backend"}]}
            return {"tasks": tasks.get(params.get("project_id"), [])}
        if path == "/api/v1/users/me":
            return ME
        if path.startswith("/api/v1/time-entries/"):
            entry_id = int(path.rsplit("/", 1)[1])
            return {"time_entry": self.entries.get(entry_id, {})}
        if path == "/api/v1/time-entries":
            return {"time_entries": [{"start_time": "2026-11-30T10:00:00", "duration_hours": 1.5}]}
        return {}

    def patch(self, path, json=None):
        self.calls.append(("PATCH", path, json))
        return {"ok": True}

    def delete(self, path, json=None):
        self.calls.append(("DELETE", path, json))
        return {"ok": True}


def _call(name, args, fake):
    mcp = FastMCP("t")
    with patch.object(tools_user, "_client", return_value=fake):
        tools_user.register_user_tools(mcp, allow_writes=True)
        result = asyncio.run(mcp.call_tool(name, args))
    content = result[0] if isinstance(result, tuple) else result
    return json.loads(content[0].text)


def _list_params(fake):
    return [params for method, path, params in fake.calls if method == "GET" and path == "/api/v1/time-entries"]


def test_list_my_projects_attaches_tasks_by_project():
    fake = FakeClient()
    out = _call("list_my_projects", {}, fake)
    assert {p["id"]: [t["id"] for t in p["tasks"]] for p in out["projects"]} == {1: [11, 12], 2: []}
    params = [p for method, path, p in fake.calls if method == "GET" and path == "/api/v1/tasks"]
    assert sorted(params, key=lambda p: p["project_id"]) == [
        {"project_id": 1, "per_page": 100},
        {"project_id": 2, "per_page": 100},
    ]


def test_find_project_filters_tasks_by_name():
    fake = FakeClient()
    out = _call("find_project", {"query": "Web", "task_query": "dEsI"}, fake)
    assert [m["tasks"] for m in out["matches"]] == [[{"id": 11, "name": "Design"}]]
    params = [p for method, path, p in fake.calls if method == "GET" and path == "/api/v1/tasks"]
    assert params == [{"project_id": 1, "per_page": 100}]


def test_list_my_time_entries_passes_own_user_id():
    fake = FakeClient()
    _call("list_my_time_entries", {"start_date": "2026-11-30", "end_date": "2026-11-30"}, fake)
    assert _list_params(fake)[0]["user_id"] == 4


def test_my_week_passes_own_user_id():
    fake = FakeClient()
    out = _call("my_week", {"week_start": "2026-11-30"}, fake)
    assert _list_params(fake)[0]["user_id"] == 4
    assert out["total_hours"] == 1.5


def test_update_refuses_someone_elses_entry():
    fake = FakeClient(entries={10: {"id": 10, "user_id": 19}})
    out = _call("update_my_time_entry", {"entry_id": 10, "fields": {"notes": "x"}, "confirm": True}, fake)
    assert out["error"] == "not_your_entry"
    assert not [c for c in fake.calls if c[0] == "PATCH"]


def test_delete_refuses_someone_elses_entry():
    fake = FakeClient(entries={10: {"id": 10, "user_id": 19}})
    out = _call("delete_my_time_entry", {"entry_id": 10, "confirm": True}, fake)
    assert out["error"] == "not_your_entry"
    assert not [c for c in fake.calls if c[0] == "DELETE"]


def test_update_and_delete_own_entry_still_work():
    fake = FakeClient(entries={11: {"id": 11, "user_id": 4}})
    assert _call("update_my_time_entry", {"entry_id": 11, "fields": {"notes": "x"}, "confirm": True}, fake) == {
        "ok": True
    }
    assert _call("delete_my_time_entry", {"entry_id": 11, "confirm": True}, fake) == {"ok": True}
    assert [c[0] for c in fake.calls if c[0] in ("PATCH", "DELETE")] == ["PATCH", "DELETE"]
