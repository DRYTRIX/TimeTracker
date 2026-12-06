"""Server-side sanitized HTML rendering for chat messages."""

from __future__ import annotations

import re
from typing import Iterable, List, Optional

try:
    import bleach
except ImportError:  # pragma: no cover
    bleach = None

try:
    import markdown as _md
except ImportError:  # pragma: no cover
    _md = None


_MENTION_RE = re.compile(r"@([\w.-]+)")
_TASK_RE = re.compile(r"#task-(\d+)\b", re.IGNORECASE)
_AUTOLINK_RE = re.compile(r"(?<![\w\"\'>])(https?://[^\s<]+)")


def render_message_html(text: str, mentions: Optional[Iterable[int]] = None) -> str:
    """Render markdown + mention/task chips to bleach-safe HTML."""
    if not text:
        return ""

    # Protect mention/task tokens before markdown so they survive as spans
    placeholders: List[str] = []

    def _protect(match, kind: str) -> str:
        idx = len(placeholders)
        placeholders.append((kind, match.group(0), match.groups()))
        return f"\u0000CHATPH{idx}\u0000"

    working = _TASK_RE.sub(lambda m: _protect(m, "task"), text)
    working = _MENTION_RE.sub(lambda m: _protect(m, "mention"), working)

    if _md is not None:
        html = _md.markdown(working, extensions=["extra", "sane_lists", "smarty", "fenced_code"])
    else:
        from markupsafe import escape

        html = str(escape(working)).replace("\n", "<br>\n")

    # Restore placeholders as chips
    for i, (kind, raw, groups) in enumerate(placeholders):
        token = f"\u0000CHATPH{i}\u0000"
        if kind == "mention":
            username = groups[0]
            chip = f'<span class="chat-mention" data-username="{_attr(username)}">@{_text(username)}</span>'
        else:
            task_id = groups[0]
            chip = (
                f'<a class="chat-task-ref" href="/tasks/{task_id}" data-task-id="{_attr(task_id)}">'
                f"#task-{_text(task_id)}</a>"
            )
        html = html.replace(token, chip)
        # markdown may escape null chars — try escaped form too
        html = html.replace(f"CHATPH{i}", chip if f"CHATPH{i}" in html and token not in html else f"CHATPH{i}")

    # Clean leftover sentinel markers if any
    html = re.sub(r"\x00CHATPH\d+\x00", "", html)

    if bleach is None:
        return html

    allowed_tags = bleach.sanitizer.ALLOWED_TAGS.union(
        {
            "p",
            "pre",
            "code",
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "h6",
            "hr",
            "br",
            "ul",
            "ol",
            "li",
            "strong",
            "em",
            "b",
            "i",
            "u",
            "s",
            "strike",
            "blockquote",
            "a",
            "div",
            "span",
            "del",
            "ins",
            "mark",
        }
    )
    allowed_attrs = {
        **bleach.sanitizer.ALLOWED_ATTRIBUTES,
        "a": ["href", "title", "rel", "target", "class", "data-task-id"],
        "span": ["class", "data-username"],
        "code": ["class"],
        "pre": ["class"],
        "p": ["class"],
        "div": ["class"],
    }
    return bleach.clean(html, tags=allowed_tags, attributes=allowed_attrs, strip=True)


def _attr(value) -> str:
    from markupsafe import escape

    return str(escape(str(value)))


def _text(value) -> str:
    from markupsafe import escape

    return str(escape(str(value)))
