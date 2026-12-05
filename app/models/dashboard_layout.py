"""
Main dashboard widget layout preferences.
Per-user show/hide, order, and freeform grid (stored on User JSON columns).
"""

# Customizable widgets in default top→bottom order (timer is always visible, not listed).
DEFAULT_WIDGET_ORDER = [
    "workday",
    "today_progress",
    "quick_start",
    "recent_entries",
    "insights",
    "quick_log",
    "weekly_goal",
    "tasks_due_today",
    "upcoming_deadlines",
    "time_by_project",
    "top_projects",
    "recent_activity",
    "support",
]
VALID_WIDGET_IDS = frozenset(DEFAULT_WIDGET_ORDER)
ALWAYS_VISIBLE = ("timer",)

# Human-readable labels for customize modal (gettext keys resolved in templates).
WIDGET_LABEL_KEYS = {
    "workday": "Workday",
    "today_progress": "Today's progress",
    "quick_start": "Quick start",
    "recent_entries": "Recent entries",
    "insights": "Insights",
    "quick_log": "Log time",
    "weekly_goal": "Weekly goal",
    "tasks_due_today": "Tasks due today",
    "upcoming_deadlines": "Upcoming deadlines",
    "time_by_project": "Time by project",
    "top_projects": "Top projects",
    "recent_activity": "Recent activity",
    "support": "Support",
}

# Default GridStack cell sizes (12-column grid).
WIDGET_MIN_SIZE = {
    "workday": {"minW": 4, "minH": 2},
    "today_progress": {"minW": 4, "minH": 3},
    "quick_start": {"minW": 3, "minH": 3},
    "recent_entries": {"minW": 6, "minH": 4},
    "insights": {"minW": 6, "minH": 5},
    "quick_log": {"minW": 4, "minH": 4},
    "weekly_goal": {"minW": 3, "minH": 3},
    "tasks_due_today": {"minW": 3, "minH": 3},
    "upcoming_deadlines": {"minW": 3, "minH": 3},
    "time_by_project": {"minW": 4, "minH": 4},
    "top_projects": {"minW": 4, "minH": 4},
    "recent_activity": {"minW": 4, "minH": 4},
    "support": {"minW": 3, "minH": 3},
}

# Default freeform placement. Reading order (y, then x) matches DEFAULT_WIDGET_ORDER.
DEFAULT_GRID = [
    {"id": "workday", "x": 0, "y": 0, "w": 12, "h": 2},
    {"id": "today_progress", "x": 0, "y": 2, "w": 8, "h": 3},
    {"id": "quick_start", "x": 8, "y": 2, "w": 4, "h": 3},
    {"id": "recent_entries", "x": 0, "y": 5, "w": 12, "h": 5},
    {"id": "insights", "x": 0, "y": 10, "w": 12, "h": 6},
    {"id": "quick_log", "x": 0, "y": 16, "w": 8, "h": 5},
    {"id": "weekly_goal", "x": 8, "y": 16, "w": 4, "h": 4},
    {"id": "tasks_due_today", "x": 8, "y": 20, "w": 4, "h": 4},
    {"id": "upcoming_deadlines", "x": 8, "y": 24, "w": 4, "h": 4},
    {"id": "time_by_project", "x": 0, "y": 28, "w": 8, "h": 5},
    {"id": "top_projects", "x": 0, "y": 33, "w": 8, "h": 5},
    {"id": "recent_activity", "x": 0, "y": 38, "w": 8, "h": 5},
    {"id": "support", "x": 8, "y": 38, "w": 4, "h": 4},
]

_DEFAULT_GRID_BY_ID = {item["id"]: dict(item) for item in DEFAULT_GRID}


def _clone_grid_item(item):
    return {
        "id": item["id"],
        "x": int(item["x"]),
        "y": int(item["y"]),
        "w": int(item["w"]),
        "h": int(item["h"]),
    }


def _default_item_for(widget_id):
    base = _DEFAULT_GRID_BY_ID.get(widget_id)
    if base:
        return _clone_grid_item(base)
    mins = WIDGET_MIN_SIZE.get(widget_id, {"minW": 4, "minH": 3})
    return {
        "id": widget_id,
        "x": 0,
        "y": 0,
        "w": max(mins["minW"], 4),
        "h": max(mins["minH"], 3),
    }


def pack_grid_from_ids(widget_ids):
    """Build a packed grid from an ordered list of widget ids (legacy prefs)."""
    if not widget_ids:
        return [ _clone_grid_item(i) for i in DEFAULT_GRID ]

    items = []
    y = 0
    for wid in widget_ids:
        if wid not in VALID_WIDGET_IDS:
            continue
        item = _default_item_for(wid)
        # Pack vertically in reading order; keep preferred widths when possible.
        item["x"] = 0 if item["w"] >= 12 else item["x"]
        if item["w"] < 12 and items and items[-1]["w"] + item["w"] <= 12 and items[-1]["y"] == y - items[-1]["h"]:
            # place beside previous if same row band — keep simple: full-width stack
            pass
        item["y"] = y
        item["x"] = 0
        # Prefer full width for large widgets; keep default w from DEFAULT_GRID
        default = _DEFAULT_GRID_BY_ID.get(wid)
        if default:
            item["w"] = default["w"]
            item["h"] = default["h"]
        y += item["h"]
        items.append(item)
    return items or [ _clone_grid_item(i) for i in DEFAULT_GRID ]


def normalize_grid_item(raw):
    """Validate/clamp one grid cell. Returns dict or None if invalid."""
    if not isinstance(raw, dict):
        return None
    wid = raw.get("id")
    if wid not in VALID_WIDGET_IDS:
        return None
    try:
        x = int(raw.get("x", 0))
        y = int(raw.get("y", 0))
        w = int(raw.get("w", 1))
        h = int(raw.get("h", 1))
    except (TypeError, ValueError):
        return None
    mins = WIDGET_MIN_SIZE.get(wid, {"minW": 1, "minH": 1})
    w = max(mins["minW"], min(12, w))
    h = max(mins["minH"], h)
    x = max(0, min(11, x))
    if x + w > 12:
        x = max(0, 12 - w)
    y = max(0, y)
    return {"id": wid, "x": x, "y": y, "w": w, "h": h}


def normalize_grid(raw_grid):
    """Return cleaned unique grid list or None if empty/invalid."""
    if not isinstance(raw_grid, list) or not raw_grid:
        return None
    cleaned = []
    seen = set()
    for raw in raw_grid:
        item = normalize_grid_item(raw)
        if not item or item["id"] in seen:
            continue
        seen.add(item["id"])
        cleaned.append(item)
    return cleaned or None


def grid_to_order(grid):
    """Reading order: sort by y, then x."""
    return [i["id"] for i in sorted(grid, key=lambda c: (c["y"], c["x"]))]


def get_effective_layout(user):
    """Return (widget_ids, widget_order) for the main dashboard.

    None/empty prefs → full default layout. Filters unknown IDs; ensures order
    includes every visible id and appends any visible id missing from order.
    """
    grid = get_effective_grid(user)
    order = grid_to_order(grid)
    return order, order


def get_effective_grid(user):
    """Return effective GridStack layout list for the user."""
    default = [ _clone_grid_item(i) for i in DEFAULT_GRID ]
    if user is None:
        return default

    raw_grid = getattr(user, "dashboard_grid", None)
    normalized = normalize_grid(raw_grid)
    if normalized:
        return normalized

    # Migrate legacy ids/order-only prefs into a packed grid.
    raw_ids = getattr(user, "dashboard_widget_ids", None)
    raw_order = getattr(user, "dashboard_widget_order", None)
    if raw_ids:
        ids = [w for w in raw_ids if w in VALID_WIDGET_IDS]
        if not ids:
            return default
        ids_set = set(ids)
        if raw_order:
            order = [w for w in raw_order if w in VALID_WIDGET_IDS and w in ids_set]
            for w in ids:
                if w not in order:
                    order.append(w)
        else:
            order = [w for w in DEFAULT_WIDGET_ORDER if w in ids_set]
            for w in ids:
                if w not in order:
                    order.append(w)
        # Prefer DEFAULT_GRID subset when all visible widgets exist there (preserves side-by-side).
        if set(order) == set(DEFAULT_WIDGET_ORDER) or not raw_order:
            filtered = [ _clone_grid_item(i) for i in DEFAULT_GRID if i["id"] in ids_set ]
            if filtered and len(filtered) == len(ids_set):
                return filtered
        return pack_grid_from_ids(order)

    return default
