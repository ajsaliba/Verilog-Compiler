---
name: release
description: Cut a py2verilog release — bump the version in both places, finalise CHANGELOG.md, verify, tag and push so the Release workflow builds the wheel and GitHub release. Use when asked to release, publish, tag or bump the version.
---

# Releasing py2verilog

Versions follow SemVer. While below 1.0, breaking DSL/CLI changes bump the minor version.

1. Start from an up-to-date `main` with a clean tree (`git status`).
2. Bump the version in **both** `pyproject.toml` (`project.version`) and
   `src/py2verilog/__init__.py` (`__version__`). The Release workflow fails if they
   differ from the tag. The version is printed in every generated file's header, so
   regenerate the golden files: `python scripts/update_golden.py`.
3. In `CHANGELOG.md`, rename *Unreleased* to `## [X.Y.Z] - YYYY-MM-DD`, add a fresh
   empty *Unreleased* section above it, and update the compare links at the bottom
   (`[Unreleased]: .../compare/vX.Y.Z...HEAD`, `[X.Y.Z]: .../compare/vPREV...vX.Y.Z`).
   This section *is* the release notes: write it for users (Added / Changed / Fixed /
   Removed / Known limitations), not as a commit log. Check it renders on its own:
   `python scripts/release_notes.py X.Y.Z`.
4. Verify: `pytest -q`, `ruff check .`, `ruff format --check .`, `mypy`, and
   `py2verilog verify` on the examples (see the verify-hardware skill).
5. Commit on a branch as `chore(release): vX.Y.Z`, open a PR, merge after CI passes.
6. Tag the merge commit and push the tag (ask the user before pushing):

   ```sh
   python scripts/release_notes.py X.Y.Z -o build/notes.md
   git tag -a vX.Y.Z -F build/notes.md --cleanup=verbatim   # notes become the tag message
   git push origin vX.Y.Z
   ```

   `--cleanup=verbatim` keeps the `###` headings (git would strip them as comments).

7. `.github/workflows/release.yml` runs the tests, builds sdist + wheel, compiles the
   examples, and creates the GitHub release titled `py2verilog vX.Y.Z` whose body is the
   CHANGELOG section followed by the PR list grouped by label (`.github/release.yml`). PyPI publishing runs only when the repository variable
   `PUBLISH_TO_PYPI` is `true` and trusted publishing is configured.
