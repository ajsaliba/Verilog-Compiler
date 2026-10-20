# py2verilog — a Python → Verilog compiler

[![CI](https://github.com/ajsaliba/Verilog-Compiler/actions/workflows/ci.yml/badge.svg)](https://github.com/ajsaliba/Verilog-Compiler/actions/workflows/ci.yml)
[![Hardware toolchain](https://github.com/ajsaliba/Verilog-Compiler/actions/workflows/hardware.yml/badge.svg)](https://github.com/ajsaliba/Verilog-Compiler/actions/workflows/hardware.yml)

`py2verilog` compiles the logic of a Python script into synthesizable Verilog-2005.
Functions become modules, parameters become ports, `if`/`match` become `always`
blocks and `case` statements, classes with registers become clocked logic, and
calling one module from another instantiates it.

The compiler is written from scratch in pure Python (no dependencies). It parses the
script with `ast`; it never executes it. Every example is checked cycle by cycle against
a reference simulator in Icarus Verilog, then linted by Verilator and synthesised by Yosys in CI.

```python
from py2verilog import UInt, module


@module
def add_sub(a: UInt[8], b: UInt[8], sub: bool) -> {"result": UInt[8], "carry": bool}:
    full = a - b if sub else a + b
    return full[0:8], full[8]
```

```verilog
module add_sub (
    input  wire [7:0] a,
    input  wire [7:0] b,
    input  wire sub,
    output wire [7:0] result,
    output wire carry
);
    wire [8:0] full;

    assign full = sub ? (a - b) : (a + b);
    assign result = full[7:0];
    assign carry = full[8];
endmodule
```

## Install

```sh
pip install -e .            # from a clone; Python 3.10+
pip install -e ".[dev]"     # + pytest, ruff, mypy
```

Optional, for verification: [Icarus Verilog](https://steveicarus.github.io/iverilog/)
(`apt install iverilog`, `brew install icarus-verilog`, or MSYS2
`mingw-w64-ucrt-x86_64-iverilog`). If it is not on `PATH`, point
`PY2VERILOG_TOOLS` at the directory that holds `iverilog` and `vvp`.

## Usage

```sh
py2verilog compile design.py -o design.v      # all modules (or: py2verilog design.py)
py2verilog compile design.py --top Alu        # one module and what it instantiates
py2verilog compile design.py --line-comments  # annotate Verilog with Python line numbers
py2verilog verify design.py --cycles 2000     # Verilog vs. Python semantics, in iverilog
py2verilog ir design.py                       # dump the typed IR (compiler debugging)
py2verilog viz design.py --open               # draw the compiled circuit (interactive HTML)
```

From Python:

```python
from py2verilog.compiler import compile_file
from py2verilog.sim import Simulator

result = compile_file("examples/counter.py")
print(result.verilog)

sim = Simulator(result.design, "Counter")  # run the design without any HDL tools
sim.reset()
sim.poke("en", 1)
sim.poke("up", 1)
sim.step(5)
assert sim.peek("count") == 5
```

Errors point at the Python source:

```text
design.py:5:12: error: true division '/' has no hardware meaning
        return a / 2
               ^
  hint: use integer division '//'
```

## Seeing the circuit

`py2verilog viz` draws what the compiler built: ports, operators, multiplexers,
registers, memories and submodule instances, wired exactly as in the generated
Verilog. The default output is a self-contained HTML page: hover to trace a net,
click for details (widths, Python line, block code), double-click an instance to
open it, and switch to the module's Verilog. It can also write a static SVG, Graphviz
DOT or a JSON netlist.

```sh
py2verilog viz examples/ripple_carry.py              # -> ripple_carry_schematic.html
py2verilog viz examples/counter.py -o counter.svg    # static drawing of the top module
py2verilog viz design.py -f dot | dot -Tpng -o design.png
```

![Schematic of examples/ripple_carry.py](docs/images/ripple_carry.svg)

The full guide (what each symbol means, viewer controls, the layout algorithm) is in
[docs/visualization.md](docs/visualization.md).

## The browser playground

`web/` is a playground for the compiler in the style of [openclaw.ai](https://openclaw.ai/):
edit Python and watch the Verilog, the schematic and a per-module summary update as you
type, jump to compile errors, and run the Icarus check from the page. The server is
Node.js + Express in TypeScript and drives the compiler through a small Python bridge;
the UI is React and Tailwind CSS.

```sh
cd web && npm ci && npm run build && npm start     # http://localhost:8765 (Node.js 22.18+)
```

![The playground](docs/images/web-ui.png)

See [docs/web-ui.md](docs/web-ui.md) for the options, the HTTP API and how it is built.

## How Python maps to hardware

| Python | Verilog |
| --- | --- |
| `@module def f(a: UInt[8]) -> UInt[9]` | `module f (input wire [7:0] a, output wire [8:0] out)` |
| `-> {"sum": UInt[8], "carry": bool}` + `return s, c` | named output ports |
| `class Counter(Module)` with `Input[...]`, `Output[...]`, `Reg[...]`, `Wire[...]` | ports, `reg`s and `wire`s |
| `@seq` method | `always @(posedge clk)` with non-blocking `<=` (implicit `clk`/`rst` if not declared) |
| `@comb` method / straight-line code | `assign` or `always @(*)` |
| `Reg[UInt[8]] = 0` | synchronous reset value (`AsyncReset` for `posedge rst` in the sensitivity list) |
| `if` / `elif` / `else`, `x if c else y` | `if`/`else if`, `? :` |
| `match` on values / `IntEnum` members | `case` with `localparam` labels |
| `class State(IntEnum)` | sized `localparam`s |
| `for i in range(8)` | unrolled at compile time |
| `x[3]`, `x[0:4]`, `x[i]` | `x[3]`, `x[3:0]`, `x[i]` |
| `cat(a, b)`, `rep(x, 4)` | `{a, b}`, `{4{x}}` |
| `UInt[4](x)`, `SInt[16](x)` | truncation / zero- or sign-extension |
| `min`, `max`, `abs`, `x in (1, 2)` | comparators and muxes |
| undecorated typed helper function | Verilog `function` |
| calling another `@module` / `Module` | module instance |
| `Mem[UInt[16], 8]` | `reg [15:0] mem [0:7]` |
| global `WIDTH = 8` | compile-time constant / `localparam` |

Arithmetic follows Python integers as closely as hardware allows: `a + b` on 8-bit
values is 9 bits wide and `a * b` is 16, so nothing overflows until you assign to
a narrower signal, where it truncates the way hardware does. Mixing signed and
unsigned operands is handled correctly (Verilog would silently treat both as unsigned).
The full list of rules is in [docs/language-reference.md](docs/language-reference.md).

## Examples

| File | Shows |
| --- | --- |
| [`examples/adder.py`](examples/adder.py) | function modules, named outputs, slicing |
| [`examples/alu.py`](examples/alu.py) | `IntEnum` + `match` → `case` |
| [`examples/bit_tricks.py`](examples/bit_tricks.py) | unrolled loops, helper functions, bit assignment |
| [`examples/counter.py`](examples/counter.py) | registers, `@seq`/`@comb`, synchronous reset |
| [`examples/traffic_light.py`](examples/traffic_light.py) | an FSM with an asynchronous reset |
| [`examples/register_file.py`](examples/register_file.py) | memories |
| [`examples/ripple_carry.py`](examples/ripple_carry.py) | hierarchy: instances inside an unrolled loop |
| [`examples/signed_math.py`](examples/signed_math.py) | signed arithmetic, casts, builtins |

The generated Verilog for each one is checked in under [`tests/golden/`](tests/golden).

## How it works

```text
Python source ─ast─▶ frontend ──▶ typed IR ──▶ check ──▶ legalize ──▶ Verilog backend ──▶ .v
                     (SSA + regions)            │             │           ▲
                                                │             └──▶ viz ──▶ schematic (html/svg/dot/json)
                                                └──▶ IR simulator ── verify (iverilog) ┘
```

1. **Frontend** (`src/py2verilog/frontend/`): collects constants, enums, modules and
   helpers; lowers each body to typed IR. Straight-line code becomes SSA (one net per
   assignment, so a variable can widen as Python ints do); control flow becomes
   procedural regions whose variable widths are found by fixed-point iteration.
2. **Passes** (`src/py2verilog/passes/`): single-driver/undriven checks; legalisation
   (Verilog cannot part-select an expression, so those are hoisted into temporaries).
3. **Backend** (`src/py2verilog/backend/verilog.py`): prints Verilog, adding just enough
   padding (`(9'd0 + a + b)`) or isolation (`{a - b}`) to make Verilog's
   context-dependent sizing compute the same value as the IR.
4. **Simulator** (`src/py2verilog/sim.py`): executes the IR; `verify` checks the emitted
   Verilog against it under Icarus.
5. **Visualiser** (`src/py2verilog/viz/`): turns the legalised IR into a netlist of
   cells and nets, lays it out and draws it.

More detail: [docs/architecture.md](docs/architecture.md).

## Development

```sh
pip install -e ".[dev]"
pytest                                  # unit, golden-file and iverilog differential tests
ruff check . && ruff format --check . && mypy
python scripts/update_golden.py         # after an intentional codegen change; review the diff
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the workflow, PR conventions and the
GitHub automation. The repository also ships [Claude Code](https://claude.com/claude-code)
skills in [`.claude/skills/`](.claude/skills) for adding language features, debugging
miscompiles, verifying hardware, visualising circuits, writing hardware modules and releasing.

## Limitations and roadmap

- No `while` loops, `break`/`continue`, recursion, lists or dynamic allocation:
  everything must have a size that is known at compile time.
- Module parameters are compile-time globals; Verilog `parameter`s are not emitted yet.
- One clock domain per module; resets are active-high.
- Planned: Verilog `parameter` support, multiple clock domains, SystemVerilog output,
  and VCD waveform dumps from the simulator.

## License

MIT — see [LICENSE](LICENSE).
