# Contributing

## Setup

```sh
git clone https://github.com/ajsaliba/Verilog-Compiler.git
cd Verilog-Compiler
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

Install Icarus Verilog so the differential tests run instead of being skipped
(`apt install iverilog` / `brew install icarus-verilog` / MSYS2
`pacman -S mingw-w64-ucrt-x86_64-iverilog`). If it is not on `PATH`, set
`PY2VERILOG_TOOLS` to its `bin` directory.

## The loop

```sh
pytest -q                                   # everything, including iverilog cross-checks
ruff check . && ruff format --check . && mypy
python scripts/update_golden.py             # only after an intentional codegen change
git diff tests/golden                       # ...and review every changed line
```

- **Golden files** (`tests/golden/*.v`) pin the exact Verilog for each example. A
  change there is a change to user-visible output: explain it in the PR.
- **Differential tests** (`tests/test_iverilog.py`) compile every module in
  `examples/` and `tests/fixtures/`, simulate it against the IR reference model
  in Icarus, and fail on any mismatch. New language features should appear in one of
  those files.
- **Ruff and mypy** are pinned in `pyproject.toml`, so CI and your machine agree. Dependabot
  proposes upgrades; rerun `pip install -e ".[dev]"` after one merges.
- Bugs in expression sizing get a regression case in `tests/fixtures/width_torture.py`.
- **Schematics** (`py2verilog viz`) are checked by `tests/test_viz.py` for every example
  and fixture. After a change under `src/py2verilog/viz/`, regenerate the images in
  `docs/images/` (`py2verilog viz examples/counter.py -o docs/images/counter.svg`, same
  for `ripple_carry`) and look at a page in a browser.

- **Web UI** (`web/`, Node.js 22.18+): `npm ci`, then `npm run dev` for a hot-reloading
  server, and before a PR `npm run typecheck && npm test && npm run build`. The API's
  shapes live in `web/shared/api.ts`; change `web/server/bridge.py` and that file
  together. See [docs/web-ui.md](docs/web-ui.md).

See [docs/architecture.md](docs/architecture.md) before touching the frontend or backend.

## Pull requests

- Branch from `main` (`feat/<topic>`, `fix/<topic>`, `docs/<topic>`); one topic per PR.
  `main` only changes through merged PRs.
- **Title**: a [Conventional Commit](https://www.conventionalcommits.org/):
  `type(scope): lowercase subject`. Types: `feat fix perf refactor test docs ci build chore revert`.
  Scopes: `frontend ir passes backend sim cli viz web examples docs ci claude deps release`.
- **Description**: fill in every section of the template (Summary, Changes,
  Testing, Checklist) and tick what applies.

## Automation (`.github/`)

| Workflow | What it does |
| --- | --- |
| `ci.yml` | ruff, ruff format, mypy; pytest on Python 3.10–3.13 (Linux, with iverilog) plus Windows and macOS; golden-file drift check; web UI typecheck, server tests and build |
| `hardware.yml` | compiles every example (externs as black-box stubs), `py2verilog verify` (2000 cycles/module), Verilator lint, Yosys synthesis; uploads the Verilog, the `py2verilog viz` schematics and every example's board constraints (`py2verilog pins`) |
| `fpga.yml` | `scripts/fpga_build.py` per family: Yosys synthesis for iCE40, ECP5, Gowin and AMD 7-series, nextpnr place and route for iCE40 and ECP5; resources and Fmax in the run summary |
| `pr-checks.yml` | Conventional-Commit title, template sections filled in, `size/*` label, golden changes acknowledged |
| `labeler.yml` | `area: …`, `codegen change`, `docs`, `ci`… labels from changed paths (`.github/labeler.yml`) |
| `labels.yml` | syncs label names/colours from `.github/labels.yml` |
| `codeql.yml` | CodeQL security analysis for Python, the web UI's TypeScript and workflows |
| `dependency-review.yml` | flags vulnerable dependency changes in PRs |
| `release.yml` | on `v*` tags: test, build wheel/sdist, attach compiled examples, create the GitHub release (optional PyPI) |
| `maintenance.yml` | marks stale issues/PRs; welcomes first-time contributors |

Dependabot keeps GitHub Actions and Python tooling up to date (`.github/dependabot.yml`).

## Versions and releases

- Versions follow [SemVer](https://semver.org/); the version lives in `pyproject.toml`
  and `src/py2verilog/__init__.py` (both must match the tag).
- Every user-visible change adds a line under *Unreleased* in `CHANGELOG.md`.
- A release renames *Unreleased* to `[X.Y.Z] - date`, then creates an annotated tag
  `vX.Y.Z` whose message is that section (`python scripts/release_notes.py X.Y.Z`).
  Pushing the tag runs `release.yml`, which publishes the GitHub release with the same
  notes. The full procedure is in `.claude/skills/release/SKILL.md`.

## Claude Code

`.claude/skills/` holds project skills that Claude Code loads automatically:
`add-language-feature`, `debug-miscompile`, `verify-hardware`,
`visualize-hardware`, `write-hardware-module`, `fpga-peripherals`, `web-ui` and `release`. `CLAUDE.md` gives the project overview.
