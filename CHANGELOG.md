# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Each version's section is used verbatim
as its git tag message and GitHub release notes (`scripts/release_notes.py`).

## [Unreleased]

### Added

- **Schematic visualisation**: `py2verilog viz` draws the compiled circuit (ports,
  operators, multiplexers, `always` blocks, registers with their clock/reset, memories
  and submodule instances, wired net for net as in the generated Verilog). The default
  output is a self-contained, offline HTML viewer with hierarchy navigation, net
  highlighting, a details panel, search, zoom/pan, light/dark themes and the module's
  Verilog; `--format svg|dot|json` writes a static SVG, Graphviz DOT or a JSON netlist.
  Python API: `py2verilog.viz.render`, `build_schematic`, `layout`.
- CI uploads every example's schematic as the `schematics` artifact and runs the DOT
  export through Graphviz.
- **Browser playground** (`web/`): a React + Tailwind CSS UI styled after openclaw.ai,
  served by a TypeScript Node.js/Express server that drives the compiler through a
  Python JSON bridge. Live compilation with error locations, Verilog, interactive
  schematic, module summaries, IR and one-click Icarus verification; examples, share
  links, light/dark themes. HTTP API: `/api/info`, `/api/compile`, `/api/schematic`,
  `/api/verify` ([docs/web-ui.md](docs/web-ui.md)). CI type-checks, tests and builds it;
  Dependabot and CodeQL cover it.
- Web UI pointer interactions: spotlight borders and grid glows that follow the mouse,
  chip traces that pulse under it, magnetic call-to-action buttons and a trailing
  ambient glow (mouse only, off with `prefers-reduced-motion`); scroll-reveal sections,
  a sliding nav hover pill with the current section marked, a "Try it" button in the
  top bar, a version badge and the CI toolchain in the hero, and a signal track across
  the pipeline.

## [0.1.0] - 2026-10-19

First release of **py2verilog**, a from-scratch compiler from a statically sized
Python subset to synthesizable Verilog-2005.

### Added

- **Function modules**: `@module` functions become Verilog modules — parameters are
  input ports, the return annotation (a type, `tuple[...]` or `{"name": type}`) defines
  the outputs, and early returns are supported.
- **Class modules**: `Module` subclasses with `Input`, `Output`, `Reg`, `Wire`, `Mem`,
  `Clock`, `Reset` and `AsyncReset` members; `@seq` methods become
  `always @(posedge clk)` blocks with reset branches, `@comb` methods become
  `assign` / `always @(*)`. Clock and synchronous reset ports are added implicitly
  when needed; outputs may be registered.
- **Control flow**: `if`/`elif`/`else` and conditional expressions, `match` → `case`
  (values, `|` alternatives, enum members, `_`), compile-time unrolled `for` loops over
  `range(...)`, `reversed(...)` and literal tuples, static elaboration of constant
  conditions, tuple assignment and bit/part assignment.
- **Types and constants**: `UInt[n]`, `SInt[n]`, `Bool`/`bool`, `IntEnum` → sized
  `localparam`s, global integer constants usable in widths (`UInt[WIDTH + 1]`, `clog2`).
- **Expressions**: arithmetic, bitwise, shifts, comparisons (including chains and
  `in`), logical operators, bit and part selects, `cat`, `rep`, reductions, casts
  (`UInt[4](x)`, `SInt[16](x)`), `min`, `max`, `abs`, `len`, `bool`, `int`.
- **Hierarchy**: calling a module instantiates it (positional or keyword ports,
  including inside unrolled loops); sequential children get the parent's clock/reset.
- **Helper functions**: typed, undecorated functions compile to Verilog `function`s.
- **Python-like width semantics**: results widen instead of overflowing, assignment
  truncates, and signed/unsigned operands are unified explicitly. The backend
  widens or isolates sub-expressions so Verilog's context-dependent sizing computes
  the same values.
- **Diagnostics**: errors carry file, line, column, the source line with a caret
  and a hint; latches, multiple drivers, undriven outputs, read-before-assign and
  unsupported constructs are reported. Source files with a UTF-8 byte-order mark
  are accepted.
- **Reference simulator** (`py2verilog.sim.Simulator`) that executes the IR, and
  **differential verification** against Icarus Verilog (`py2verilog verify`) with
  random, edge-biased vectors.
- **CLI**: `py2verilog compile | verify | ir`, `--top`, `--line-comments`, and
  `PY2VERILOG_TOOLS` to locate the HDL tools.
- **Examples**: adder/subtractor, ALU, bit tricks (popcount, priority encoder, Gray
  code), counter, traffic-light FSM, register file, ripple-carry adder, signed math.
- **Quality gates**: 116 tests (unit, codegen, error messages, golden Verilog
  snapshots, Icarus cross-checks of every example module); ruff and mypy clean.
- **GitHub automation**: CI (Python 3.10–3.13, Linux/Windows/macOS), a hardware
  toolchain workflow (Icarus, Verilator lint, Yosys synthesis), PR title/structure/size
  checks, path labeler and labels-as-code, CodeQL, dependency review, Dependabot,
  stale/welcome bots, issue forms and a tag-driven release workflow.
- **Claude Code**: `CLAUDE.md` and skills for adding language features, debugging
  miscompiles, verifying hardware, writing hardware modules and releasing.

### Known limitations

- No `while` loops, `break`/`continue`, recursion, lists or dynamic allocation.
- Compile-time globals instead of Verilog `parameter`s.
- One clock domain per module; resets are active-high.

[Unreleased]: https://github.com/ajsaliba/Verilog-Compiler/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/ajsaliba/Verilog-Compiler/releases/tag/v0.1.0
