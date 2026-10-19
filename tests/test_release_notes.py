import importlib.util

import pytest

from conftest import ROOT

spec = importlib.util.spec_from_file_location(
    "release_notes", ROOT / "scripts" / "release_notes.py"
)
assert spec is not None and spec.loader is not None
release_notes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release_notes)

CHANGELOG = """# Changelog

## [Unreleased]

## [0.2.0] - 2026-11-01

### Added

- Thing two.

## [0.1.0] - 2026-10-19

### Added

- Thing one.

[Unreleased]: https://example.com/compare/v0.2.0...HEAD
[0.2.0]: https://example.com/compare/v0.1.0...v0.2.0
"""


def test_extracts_a_middle_section():
    assert release_notes.extract(CHANGELOG, "v0.2.0") == "### Added\n\n- Thing two.\n"


def test_stops_at_link_references():
    assert release_notes.extract(CHANGELOG, "0.1.0") == "### Added\n\n- Thing one.\n"


def test_unknown_version():
    with pytest.raises(KeyError):
        release_notes.extract(CHANGELOG, "9.9.9")


def test_real_changelog_has_current_version():
    from py2verilog import __version__

    notes = release_notes.extract((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), __version__)
    assert "### Added" in notes
