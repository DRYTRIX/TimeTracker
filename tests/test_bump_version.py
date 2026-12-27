"""Changelog handling in scripts/bump_version.py."""

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "bump_version.py"


@pytest.fixture
def bump(tmp_path):
    spec = importlib.util.spec_from_file_location("bump_version", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT = tmp_path
    return module


def _promote(bump, text):
    path = bump.ROOT / "CHANGELOG.md"
    path.write_text(text, encoding="utf-8")
    bump.promote_changelog("1.2.0", "2026-01-02")
    return path.read_text(encoding="utf-8")


OLD = "## [1.1.0] - 2025-12-01\n\n### Fixed\n\n- Old\n"


def test_unreleased_becomes_the_new_version(bump):
    result = _promote(bump, f"# Changelog\n\n## [Unreleased]\n\n### Fixed\n\n- New\n\n{OLD}")
    assert result == (f"# Changelog\n\n## [Unreleased]\n\n## [1.2.0] - 2026-01-02\n\n### Fixed\n\n- New\n\n{OLD}")


def test_unreleased_is_added_to_a_version_that_was_started_early(bump):
    result = _promote(
        bump,
        "# Changelog\n\n## [Unreleased]\n\n### Changed\n\n- Logo\n\n### Fixed\n\n- Late fix\n\n"
        f"## [1.2.0] - 2025-12-25\n\n### Fixed\n\n- Early fix\n\n{OLD}",
    )
    assert result == (
        "# Changelog\n\n## [Unreleased]\n\n"
        "## [1.2.0] - 2026-01-02\n\n### Fixed\n\n- Late fix\n- Early fix\n\n### Changed\n\n- Logo\n\n" + OLD
    )
    assert bump.extract_changelog_section("1.2.0").count("- ") == 3


def test_nothing_unreleased_leaves_the_version_alone(bump):
    text = f"# Changelog\n\n## [Unreleased]\n\n## [1.2.0] - 2025-12-25\n\n### Fixed\n\n- Fix\n\n{OLD}"
    assert _promote(bump, text) == text


def test_entries_without_a_heading_are_refused(bump):
    with pytest.raises(SystemExit):
        _promote(bump, f"## [Unreleased]\n\n- Loose\n\n## [1.2.0] - 2025-12-25\n\n### Fixed\n\n- Fix\n\n{OLD}")
