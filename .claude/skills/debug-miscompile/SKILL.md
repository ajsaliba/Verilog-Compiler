---
name: debug-miscompile
description: Systematically diagnose a py2verilog miscompile — generated Verilog that simulates differently from the Python/IR reference model, a `py2verilog verify` MISMATCH, a failing tests/test_iverilog.py case, or a compiler crash. Use when verification fails or a user reports wrong hardware behaviour.
---

# Debugging a miscompile

The pipeline is `Python AST -> frontend (typed IR) -> check -> legalize -> backend (Verilog)`,
with `sim.py` executing the IR as the reference model. A mismatch means one of
three things; find out which before changing code.

| Symptom | Likely culprit |
| --- | --- |
| IR simulator disagrees with plain Python | frontend typing / `semantics.py` |
| IR simulator agrees with Python, Icarus disagrees | backend sizing (`backend/verilog.py`) or `legalize` |
| Both disagree with Python but agree with each other | a documented semantic difference (signed `//`, wrap on assignment) — check docs before "fixing" |

## 1. Reproduce and minimise

```sh
py2verilog verify path/to/design.py --top Module --cycles 2000 --keep build/dbg
```

`--keep` leaves `design.v`, `tb.v` and the simulator in `build/dbg/<Module>/`. The first
`MISMATCH cycle N <port>` line names the port and cycle. Cut the Python down to the
single expression that drives that port (a one-line `@module` is ideal) and re-verify.

## 2. Inspect the IR

```sh
py2verilog ir minimal.py
```

Check every node's annotated type (`:UInt[9]`, `:SInt[10]`). Ask: is this the type
the rules in `semantics.py` promise? Mixed signed/unsigned operands must show an
explicit `cast<SInt[n+1]>` on the unsigned side.

For structural bugs (wrong net feeding a port, a missing register, an instance wired
to the wrong bits), `py2verilog viz minimal.py --open` draws the legalised IR; click
the bad output to see its driver chain with widths and bit selects.

## 3. Check the sizing rules on the emitted line

For the Verilog expression that drives the bad port, walk it with `ExprPrinter.emit(e, ctx, req)`:

- **Lost carry / high bits** -> the context was narrower than the semantic width
  and the node was not widened. `natural_width` must not over-estimate; a
  `(N'd0 + ...)` pad is expected.
- **Smeared ones in upper bits** -> a non-exact node (unsigned `-`, unsigned `~`,
  capped `<<`) sat in a wider context without isolation `{...}`. Check
  `passes/widths.py:is_exact` covers the node.
- **Sign wrong** -> a signed and unsigned operand met in Verilog (it would silently
  go unsigned). The frontend must `unify()` operands; casts print as `$signed(...)`.
- **Part-select of an expression** must have been hoisted by `passes/legalize.py`.

Useful quick check of a single expression:

```python
from py2verilog.compiler import compile_source

print(compile_source(open("minimal.py").read(), "minimal.py").verilog)
```

## 4. Fix, then lock it in

1. Add the minimal case to `tests/fixtures/width_torture.py` (sizing bugs) or a new
   module in `tests/fixtures/` — `tests/test_iverilog.py` picks it up automatically.
2. `python scripts/update_golden.py` and review the diff: an unrelated golden change
   means the fix is too broad.
3. `pytest -q` (with iverilog on PATH, or `PY2VERILOG_TOOLS` set) must be fully green.
4. Commit as `fix(backend): ...` / `fix(frontend): ...`, label `miscompile`.
