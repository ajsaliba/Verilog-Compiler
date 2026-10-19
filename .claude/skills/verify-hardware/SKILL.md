---
name: verify-hardware
description: Compile py2verilog designs and prove the Verilog is correct and synthesizable — differential simulation with Icarus Verilog, Verilator lint and Yosys synthesis, locally or as in CI. Use before merging codegen changes, when asked to "check/verify/lint/synthesise the generated Verilog", or to reproduce the Hardware toolchain workflow.
---

# Verifying generated hardware

## Tools

| Tool | Purpose | Install |
| --- | --- | --- |
| Icarus Verilog (`iverilog`, `vvp`) | differential simulation (`py2verilog verify`, `tests/test_iverilog.py`) | apt `iverilog`; MSYS2 `mingw-w64-ucrt-x86_64-iverilog` |
| Verilator | lint | apt `verilator`; MSYS2 `mingw-w64-ucrt-x86_64-verilator` |
| Yosys | synthesis check | apt `yosys`; MSYS2 `mingw-w64-ucrt-x86_64-yosys` |

On Windows with MSYS2 the binaries live in `C:\msys64\ucrt64\bin`. Either prepend it to
`PATH` or set `PY2VERILOG_TOOLS=C:\msys64\ucrt64\bin` (py2verilog looks there first).
Verilator is a Perl script: run it from an MSYS2 UCRT64 shell
(`MSYSTEM=UCRT64 C:/msys64/usr/bin/bash -lc "verilator ..."`).

## 1. Differential simulation (correctness)

```sh
py2verilog verify examples/counter.py                 # every module in the file
py2verilog verify design.py --top Alu --cycles 5000 --seed 3 --keep build/tb
```

Random vectors (biased to min/max/0, reset held for 2 cycles) drive both the IR
simulator and the Verilog under Icarus; each output is compared every cycle. All
registers and memories start at 0 in both. `--keep` saves `design.v`/`tb.v`.

## 2. Lint (style/structure)

```sh
py2verilog compile design.py -o build/design.v
verilator --lint-only -Wall -Wno-WIDTH -Wno-UNUSEDSIGNAL -Wno-VARHIDDEN \
  -Wno-DECLFILENAME -Wno-MULTITOP build/design.v
```

WIDTH warnings are expected: the generated code deliberately relies on Verilog's
operand extension. Anything else (latches, multiple drivers, UNOPTFLAT loops,
CASEINCOMPLETE) is a real problem.

## 3. Synthesis (is it hardware?)

```sh
yosys -q -p "read_verilog build/design.v; synth -top Counter; check -assert; stat"
```

`check -assert` fails on combinational loops, multiple drivers and undriven nets.

## 4. Full suite

```sh
pytest -q            # includes golden snapshots and the iverilog differential tests
```

CI runs the same steps in `.github/workflows/hardware.yml` (2000 cycles per module,
seed = run number) and uploads the generated Verilog as an artifact.

If any step fails, switch to the `debug-miscompile` skill.
