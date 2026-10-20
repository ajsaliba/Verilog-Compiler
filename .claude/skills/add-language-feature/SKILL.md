---
name: add-language-feature
description: Add support for a new Python construct, builtin or DSL primitive to the py2verilog compiler end to end (semantics, frontend lowering, backend printing, simulator, tests, golden files, docs). Use when asked to "support X", "make the compiler accept X", or when a language-feature issue is being implemented.
---

# Adding a language feature to py2verilog

A feature is only done when the Python meaning, the IR simulator and the emitted
Verilog all agree, which is proven by the differential test against Icarus Verilog.

## 0. Pin down the semantics first

Write down, before coding:

- The Python snippet users will write, and the Verilog you expect.
- The **result type** (width + signedness) of every new expression. Follow the
  existing rule: results never lose information (`a + b` grows by a bit); only
  assignment to a narrower signal truncates. See `src/py2verilog/semantics.py`.
- Whether it is **exact** (evaluating it in a wider Verilog context gives the
  extension of its value). Unsigned `-`, unsigned `~` and capped dynamic `<<` are
  not; anything new that is not exact must be added to `passes/widths.py:is_exact`.
- The invariant `natural_width(e) <= e.type.width` must keep holding
  (`passes/widths.py`). If Verilog would compute the new node *wider* than its
  semantic type, widen the semantic type instead (as `//` and `%` do).

## 1. Where each piece goes

| Piece | File |
| --- | --- |
| New DSL name (runtime stub so scripts import) | `src/py2verilog/hdl.py`, `__init__.py`, `frontend/program.py:DSL_NAMES` |
| Type rule + constant folding | `src/py2verilog/semantics.py` |
| New IR node (only if no existing node fits) | `src/py2verilog/ir.py` (+ `irdump.py`, `passes/subst.py` handles it generically) |
| Expression lowering | `frontend/lower.py` `ExprLowerer._<AstNode>` / `_builtin_<name>` / `_dsl_call` |
| Statement lowering | `ProcLowerer.stmt` (inside always blocks/functions) **and** `CombBody.top` (SSA top level) |
| Unsupported-construct message | `frontend/lower.py:check_misc_stmt` |
| Verilog printing | `backend/verilog.py` `ExprPrinter._node` / `VerilogBackend._stmts` |
| Part-select legality (hoisting) | `passes/legalize.py` |
| Simulation | `sim.py` (`ModuleSim.eval` / `_exec`; event loop in `Simulator.propagate`) — reuse `semantics.eval_*` |
| Compile-time values (tables, comprehensions) | `frontend/program.py` `_const` / `_const_call` / `make_table` |
| Module parameters, externs, ROM functions | `frontend/modules.py` `Compiler.module` / `param_values` / `table_function` |
| Instance binding (clocks, resets, pads) | `frontend/context.py` `ModuleBuilder.instantiate` |
| Testbench behaviour | `verify.py` (`random_vectors`, `make_testbench`) |
| Schematic | `viz/netlist.py` (every new IR node needs a case) |

Prefer expressing the feature with **existing IR nodes** (e.g. `min/max` lower to
`Mux` + `Compare`); then backend and simulator need no change.

## 2. Tests (all required)

1. `tests/test_simulation.py` or a `sim_of(...)` snippet test: behaviour vs. plain Python.
2. `tests/test_codegen.py`: the Verilog shape (substring asserts).
3. `tests/test_errors.py`: every new error path, with message and line.
4. Differential coverage: add the construct to an example in `examples/` or to
   `tests/fixtures/width_torture.py` (sizing-sensitive cases) — every module there
   is cross-checked against Icarus by `tests/test_iverilog.py`.

## 3. Run the loop

```sh
pytest -q                                   # unit + golden + iverilog tests
py2verilog verify tests/fixtures/width_torture.py --cycles 5000
python scripts/update_golden.py && git diff tests/golden   # review every changed line
ruff check . && ruff format --check . && mypy
```

If `iverilog` is not on PATH (Windows/MSYS2: `C:\msys64\ucrt64\bin`), set
`PY2VERILOG_TOOLS` to its directory.

## 4. Document it

- `docs/language-reference.md`: add the construct to the right table with its Verilog mapping.
- `README.md` feature table if it is user-visible and notable.
- `CHANGELOG.md` under *Unreleased*.
- PR title: `feat(frontend): ...` (or the relevant scope); tick "golden files reviewed" if golden files changed.
