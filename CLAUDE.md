# py2verilog

A from-scratch compiler from a statically sized Python subset to synthesizable
Verilog-2005. Pure Python, no runtime dependencies. Package in `src/py2verilog/`,
CLI `py2verilog` (`compile | verify | ir | viz | pins`). It targets real FPGA boards:
ROM tables, `Param`s, several clock domains, `InOut` pads, `Extern` vendor primitives
and board pin files; `examples/` holds 16 verified peripherals (VGA, HDMI, LCDs, IR...).

## Commands

```sh
pip install -e ".[dev]"
pytest -q                                  # unit + golden + iverilog differential tests
ruff check . && ruff format --check . && mypy
python scripts/update_golden.py            # regenerate tests/golden/*.v after codegen changes
py2verilog verify <file.py> [--top M] [--cycles N] [--keep DIR]
py2verilog ir <file.py>                    # typed IR dump for debugging
py2verilog viz <file.py> [--open] [-o out.html|.svg|.dot|.json] [--module M]   # draw the circuit
py2verilog pins <file.py> -f xdc|pcf|lpf|cst|qsf|sdc [-o F]   # board constraints from PINS
py2verilog compile <file.py> --top M -P NAME=VALUE --externs omit|stub|model
python scripts/fpga_build.py --family ice40|ecp5|gowin|xilinx [examples...]   # vendor synthesis report
cd web && npm ci && npm run dev            # browser playground (Node 22.18+), http://localhost:8765
npm run typecheck && npm test && npm run build   # web UI checks (in web/)
npm run build:static && npm run preview:static   # static site (compiler in Pyodide), :8812
npm run deploy                             # Cloudflare (wrangler.jsonc); CI: deploy-web.yml
```

Windows: Icarus/Verilator/Yosys come from MSYS2 in `C:\msys64\ucrt64\bin`; set
`PY2VERILOG_TOOLS` to that directory (Verilator must run from an MSYS2 UCRT64 shell).

## Map

Pipeline: `frontend/program.py` (collect) → `frontend/modules.py` (build modules) →
`frontend/lower.py` (`ExprLowerer`, `CombBody` = top-level SSA, `ProcLowerer` = regions)
→ `passes/check.py` → `passes/legalize.py` → `backend/verilog.py`. `semantics.py`
defines type rules and value semantics, used by both the frontend and `sim.py`.
`pins.py` renders `PINS` tables; `scripts/fpga_build.py` drives Yosys/nextpnr.
Guide for boards and peripherals: `docs/fpga-guide.md`.
`viz/` draws the legalised IR: `netlist.py` (cells + nets) → `layout.py` → `svg.py` /
`html.py` (offline viewer) / `export.py` (DOT, JSON); user guide `docs/visualization.md`.
`web/` is the website and playground: TypeScript Node.js/Express server (`server/app.ts`,
`server/python.ts`) that runs `server/bridge.py` (JSON stdin → `handle()` → JSON stdout)
per request, React + Tailwind v4 UI in `src/`, API types in `shared/api.ts`; guide
`docs/web-ui.md`. `vite build --mode static` makes the Cloudflare site: the same UI, with
`bridge.handle` run in Pyodide in a Web Worker (`src/lib/compiler.worker.ts`,
`shared/pyodide.ts`, `server/bundle.ts` → `compiler.json`). Its look is openclaw's design
system (github.com/openclaw/openclaw, `ui/docs/design-system`).
Details: `docs/architecture.md`. User-facing subset: `docs/language-reference.md`.

## Invariants (do not break)

- The simulator is event driven: clocks are signals, blocks fire on their edge, and
  `verify` must keep data changes and clock edges in separate time steps (no races).
- Tables become ROM `ir.Function`s (`Function.table`); `Param`s specialise modules
  (`Compiler.module(overrides=)`); `Extern` modules are never emitted unless
  `externs=stub|model`; a `Tristate` may only drive a whole `InOut` from a `ContAssign`.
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
- The Python package never depends on `web/`; the UI reaches the compiler only through
  `web/server/bridge.py`. Bridge fields and `web/shared/api.ts` change together.
- The compiler must keep running under Pyodide (pure Python, stdlib only, no subprocess
  outside `verify`): the Cloudflare site depends on it, and `web/test/static.test.ts`
  checks every example compiles to the same Verilog there as in CPython.
- Work on a branch (`feat/...`, `fix/...`, `docs/...`) and merge through a PR; never
  commit straight to `main`.

## Conventions

- Match the surrounding style: dataclasses for IR, `CompileError` via `program.error(msg, node, hint)`
  for user errors (always with a node so the location is reported).
- Every user-visible feature needs a simulation test, a codegen test, error-path tests and
  coverage in `examples/` or `tests/fixtures/` (so it is cross-checked in Icarus).
- Conventional Commit PR titles with scopes `frontend ir passes backend sim cli viz web examples docs ci claude deps release`;
  fill in every section of `.github/PULL_REQUEST_TEMPLATE.md`.

Skills in `.claude/skills/`: `add-language-feature`, `debug-miscompile`, `verify-hardware`,
`visualize-hardware`, `write-hardware-module`, `fpga-peripherals`, `web-ui`, `release`.
