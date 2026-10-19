# py2verilog

A from-scratch compiler from a statically sized Python subset to synthesizable
Verilog-2005. Pure Python, no runtime dependencies. Package in `src/py2verilog/`,
CLI `py2verilog` (`compile | verify | ir | viz`).

## Commands

```sh
pip install -e ".[dev]"
pytest -q                                  # unit + golden + iverilog differential tests
ruff check . && ruff format --check . && mypy
python scripts/update_golden.py            # regenerate tests/golden/*.v after codegen changes
py2verilog verify <file.py> [--top M] [--cycles N] [--keep DIR]
py2verilog ir <file.py>                    # typed IR dump for debugging
py2verilog viz <file.py> [--open] [-o out.html|.svg|.dot|.json] [--module M]   # draw the circuit
```

Windows: Icarus/Verilator/Yosys come from MSYS2 in `C:\msys64\ucrt64\bin`; set
`PY2VERILOG_TOOLS` to that directory (Verilator must run from an MSYS2 UCRT64 shell).

## Map

Pipeline: `frontend/program.py` (collect) → `frontend/modules.py` (build modules) →
`frontend/lower.py` (`ExprLowerer`, `CombBody` = top-level SSA, `ProcLowerer` = regions)
→ `passes/check.py` → `passes/legalize.py` → `backend/verilog.py`. `semantics.py`
defines type rules and value semantics, used by both the frontend and `sim.py`.
`viz/` draws the legalised IR: `netlist.py` (cells + nets) → `layout.py` → `svg.py` /
`html.py` (offline viewer) / `export.py` (DOT, JSON); user guide `docs/visualization.md`.
Details: `docs/architecture.md`. User-facing subset: `docs/language-reference.md`.

## Invariants (do not break)

- Every IR expression's `type` is its exact semantic type; `semantics.py` is the single
  source of truth, and `sim.py` must evaluate with the same `eval_*` functions.
- `passes/widths.natural_width(e) <= e.type.width` for every expression. New operations
  that Verilog computes wider than their type must get a wider type.
- Non-exact operations (unsigned `-`, unsigned `~`, capped dynamic `<<`) are listed in
  `passes/widths.is_exact`.
- Signed/unsigned operands are unified in the frontend (`semantics.unify`); the backend never
  sees mixed signedness.
- Generated Verilog is deterministic; golden files must only change intentionally.
- Schematics are deterministic too, and must stay dependency-free and offline (no CDN
  scripts in the HTML viewer). A new IR node needs a case in `viz/netlist.py`
  (`tests/test_viz.py` checks every example's pins are wired exactly once).
- Work on a branch (`feat/...`, `fix/...`, `docs/...`) and merge through a PR; never
  commit straight to `main`.

## Conventions

- Match the surrounding style: dataclasses for IR, `CompileError` via `program.error(msg, node, hint)`
  for user errors (always with a node so the location is reported).
- Every user-visible feature needs a simulation test, a codegen test, error-path tests and
  coverage in `examples/` or `tests/fixtures/` (so it is cross-checked in Icarus).
- Conventional Commit PR titles with scopes `frontend ir passes backend sim cli viz examples docs ci claude deps release`;
  fill in every section of `.github/PULL_REQUEST_TEMPLATE.md`.

Skills in `.claude/skills/`: `add-language-feature`, `debug-miscompile`, `verify-hardware`,
`visualize-hardware`, `write-hardware-module`, `release`.
