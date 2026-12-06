"""Helpers for client/project billable defaults and enforcement."""

from __future__ import annotations

from typing import Optional, Tuple


def client_allows_billable(client) -> bool:
    """Return False when the client is explicitly non-billable."""
    if client is None:
        return True
    return bool(getattr(client, "billable", True))


def resolve_client_for_entry(*, client=None, project=None):
    """Prefer an explicit client; otherwise use the project's client."""
    if client is not None:
        return client
    if project is not None:
        return getattr(project, "client_obj", None) or getattr(project, "client", None)
    return None


def resolve_default_billable(
    *,
    client=None,
    project=None,
    requested: Optional[bool] = None,
) -> bool:
    """Resolve the billable flag for a time entry.

    Rules:
    - Non-billable client always forces False (locked).
    - Otherwise honour an explicit request when provided.
    - Else inherit from project.billable when a project is set.
    - Else inherit from client.billable.
    - Default True when neither is available.
    """
    resolved_client = resolve_client_for_entry(client=client, project=project)
    if not client_allows_billable(resolved_client):
        return False

    if requested is not None:
        return bool(requested)

    if project is not None and getattr(project, "billable", None) is not None:
        return bool(project.billable)

    if resolved_client is not None:
        return bool(getattr(resolved_client, "billable", True))

    return True


def enforce_project_billable(client, billable: bool) -> bool:
    """Force project billable off when the client does not allow billing."""
    if not client_allows_billable(client):
        return False
    return bool(billable)


def cascade_projects_non_billable(client) -> int:
    """Set all projects for a non-billable client to billable=False.

    Returns the number of projects updated.
    """
    if client is None or client_allows_billable(client):
        return 0

    updated = 0
    for project in client.projects:
        if project.billable:
            project.billable = False
            updated += 1
    return updated


def resolve_billable_for_ids(
    *,
    project_id: Optional[int] = None,
    client_id: Optional[int] = None,
    requested: Optional[bool] = None,
) -> Tuple[bool, Optional[object], Optional[object]]:
    """Load project/client by id and resolve billable. Returns (billable, project, client)."""
    from app import db
    from app.models import Client, Project

    project = db.session.get(Project, project_id) if project_id else None
    client = None
    if client_id:
        client = db.session.get(Client, client_id)
    elif project is not None:
        client = getattr(project, "client_obj", None)

    return resolve_default_billable(client=client, project=project, requested=requested), project, client
