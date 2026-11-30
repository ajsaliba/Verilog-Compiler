# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Each version's section is used verbatim
as its git tag message and GitHub release notes (`scripts/release_notes.py`).

## [Unreleased]

### Added

- **Built by section on the website**: *Who is behind py2verilog* now matches the SILIQON
  site: Antonios Saliba's round portrait, name and role, a repository button and a grid of
  links (GitHub, LinkedIn, YouTube, LeetCode, Linktree, portfolio). The footer credits the
  author and links the repository.
- **Link check for the website**: `web/test/links.test.ts` fails if a page, folder, README
  heading, issue template or example the site links to no longer exists on `main`.

## [0.2.0] - 2026-10-21

FPGA-ready designs (ROM tables, parameters, vendor primitives, several clock domains,
inout pads and board pin files, with sixteen tested peripherals), schematics of the
compiled circuit, and a website with a playground that now runs the whole compiler in
your browser and deploys to Cloudflare.

### Added

- **The website runs on Cloudflare, with the compiler in your browser**:
  `npm run build:static` builds the site as static files in which the playground
  compiles on [Pyodide](https://pyodide.org/) (Python on WebAssembly) inside a Web
  Worker: no server, and scripts never leave the browser. Compile, schematics, module
  summaries, pins and IR all work; Verify, which needs the native Icarus Verilog, points
  to running it locally. `web/wrangler.jsonc` deploys it as a Cloudflare Worker with
  static assets (`npm run deploy`), and the **Deploy site** workflow publishes `main` to
  production and uploads a preview for every pull request once the
  `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` secrets are set
  ([docs/web-ui.md](docs/web-ui.md#deploy-to-cloudflare)). A new test checks that every
  example compiles to exactly the same Verilog in Pyodide as in CPython.
- **FPGA peripherals**: sixteen verified example designs with Basys 3 pins and
  protocol-level tests - VGA 640x480, VGA text mode, HDMI/DVI (TMDS), HD44780
  character LCD, ST7789 SPI TFT, 7-segment display, NEC infrared remote (receiver and
  transmitter), UART, I2C temperature sensor, PS/2 keyboard, WS2812 LED strip, PWM and
  servo, rotary encoder, 4x4 keypad, debounced buttons and a buzzer melody player
  ([docs/fpga-guide.md](docs/fpga-guide.md)).
- **Tables (ROMs)**: global tuples, strings, `bytes` and comprehensions indexed by a
  signal become ROM functions (also 2-D, e.g. `FONT[glyph][row]`); `Rom[T]` fixes the
  element type. A richer constant evaluator builds them (slices, `in`, `ord`, `range`,
  `sum`/`min`/`max`, string art, top-level tuple unpacking). `Mem[T, n] = table` gives a
  memory initial contents.
- **Parameters**: `NAME: Param = default` on class modules; `Child(NAME=v)` compiles a
  specialised module. The top can be specialised with `params=` / `--top M -P NAME=V`.
- **Extern modules** for vendor primitives and IP, with integer, string, float and
  sized parameters printed as `#(...)` and optional simulation models;
  `--externs omit|stub|model`.
- **Clock domains and resets**: several `Clock`s, `@seq(clock=, reset=, edge="falling")`,
  active-low `ResetN` / `AsyncResetN`, clocks and resets bound by keyword on instances
  with automatic reset-polarity adaptation.
- **Inout pads**: `InOut[T]` ports and `tristate(value, enable)`.
- `popcount(x)` and `ord("c")` builtins.
- **`py2verilog pins`**: board constraints from a `PINS` table as XDC (Vivado), PCF
  (iCE40), LPF (ECP5), CST (Gowin), QSF (Quartus) or SDC.
- The simulator is event driven (any clock signal, falling edges, derived clocks,
  inout resolution); `Simulator.step(clock=...)`, `set`, `poke_many`, `propagate`.
  `verify` toggles secondary clocks, drives pads weakly, loads memory contents, runs
  extern models and reports modules it cannot simulate as skipped.
- CI: an **FPGA builds** workflow synthesises every example for iCE40, ECP5, Gowin and
  AMD 7-series (Yosys) and places and routes iCE40 and ECP5 (nextpnr), with a resource
  and Fmax table (`scripts/fpga_build.py`); the hardware workflow compiles with extern
  stubs and uploads every example's board constraints.
- Web UI: a Peripherals section, examples grouped by category, a Pins tab, an externs
  selector, inout and extern details in the module summary, skipped modules in Verify;
  `POST /api/pins`.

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
- Web UI polish for an open-source home page: self-hosted Inter, JetBrains Mono and
  Instrument Serif fonts (bundled, no CDN), a copyable `pip install` line and a stats
  strip in the hero, the version in the top bar linked to the changelog, a Community
  section that opens the bug-report and language-feature issue templates, a fuller
  footer (documentation, community, license, back to top), and Open Graph/Twitter link
  previews with a social image and an Apple touch icon.
- The web home page is now a brief, non-technical open-source site laid out like
  openclaw.ai: hero with an ownership line, Quick Start, the playground, What It Does,
  Works With Everything, four example cards, a resource link grid, Who is behind
  py2verilog and a closing invitation. The language table, compiler pipeline, stats
  strip and the full peripheral list moved off the page; it links to the GitHub
  repository for the technical side.
- The playground is now one workbench: a toolbar with a searchable, grouped example
  picker, an options menu (top module, externs, live compile, line comments), share,
  download and full screen; a resizable editor/output split that is remembered; and a
  built-in status bar. Below 1024 px a Python/Output switch shows one full-height pane
  at a time, Compile jumps to the output, and compile errors show as a banner in the
  editor; checked at 360-430 px with no horizontal scrolling.

### Changed

- **New look for the website**, taken from the design system in openclaw's GitHub
  repository (`openclaw/openclaw`, `ui/docs/design-system`): a dark-first charcoal base
  with a signature red used only for primary actions, teal status colours, a warm-paper
  light theme with a terracotta accent, Instrument Sans and JetBrains Mono, rounded
  cards instead of hairline grids, glass top bar and menus, segmented tabs, its syntax
  colours and its motion timings. The hero gains a *Try it in your browser* button.
- `web/server/bridge.py` exposes `handle(request)` so the same code answers the Node.js
  server and the in-browser worker; `GET /api/info` reports `runtime`.

### Fixed

- CI: the **FPGA builds** workflow routes iCE40 on an HX8K CT256 (`register_file`'s 59
  pins overflowed the UP5K SG48) and builds `hdmi` from its portable `Hdmi` core on
  iCE40, ECP5 and Gowin, where nextpnr has no Xilinx `BUFG` / `MMCME2_BASE`. **Sync
  labels** can check out the private repository (`contents: read`), and the welcome
  job uses `actions/first-interaction@v3`'s renamed inputs (`repo_token`,
  `issue_message`, `pr_message`).
- Every SystemVerilog keyword is now escaped (signals named `inside`, `logic`, `type`...
  broke Verilator and SystemVerilog-mode tools); renaming a port produces a warning.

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

[Unreleased]: https://github.com/ajsaliba/Verilog-Compiler/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/ajsaliba/Verilog-Compiler/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/ajsaliba/Verilog-Compiler/releases/tag/v0.1.0
