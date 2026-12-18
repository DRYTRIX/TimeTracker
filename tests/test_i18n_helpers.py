"""Unit tests for task status and priority display labels."""

import pytest

from app.utils.i18n_helpers import get_task_priority_display, get_task_status_display

pytestmark = [pytest.mark.unit, pytest.mark.utils]


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("todo", "To Do"),
        ("in_progress", "In Progress"),
        ("review", "Review"),
        ("done", "Done"),
        ("cancelled", "Cancelled"),
        ("awaiting_feedback", "Awaiting Feedback"),
    ],
)
def test_task_status_display(status, expected):
    """Known statuses have display labels; unknown statuses are humanized."""
    assert get_task_status_display(status) == expected


@pytest.mark.parametrize(
    ("priority", "expected"),
    [
        ("low", "Low"),
        ("medium", "Medium"),
        ("high", "High"),
        ("urgent", "Urgent"),
        ("critical", "Critical"),
    ],
)
def test_task_priority_display(priority, expected):
    """Known priorities have display labels; unknown priorities are capitalized."""
    assert get_task_priority_display(priority) == expected
