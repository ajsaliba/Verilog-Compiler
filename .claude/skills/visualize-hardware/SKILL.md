---
name: visualize-hardware
description: Draw the circuit a py2verilog design compiles to — an interactive HTML schematic (hierarchy navigation, net highlighting, details, Verilog side by side), a static SVG, Graphviz DOT or a JSON netlist via `py2verilog viz`. Use when asked to show, draw, visualise, diagram or explain the hardware/connections/netlist/schematic of a design, to check how Python constructs were mapped to gates, registers and instances, or when changing src/py2verilog/viz/.
---

# Visualising compiled hardware

## Drawing a design

```sh
py2verilog viz design.py --open                  # design_schematic.html, every module, opened in the browser
py2verilog viz design.py -o build/design.html    # choose the file
py2verilog viz design.py -o top.svg              # static SVG of the top module
py2verilog viz design.py -o alu.svg --module alu # one module
py2verilog viz design.py -f dot | dot -Tpng -o design.png
py2verilog viz design.py -f json                 # netlist: cells (kind, label, pins) + edges (net, width, select)
```

The format is taken from `-o`'s extension unless `-f` is given; HTML defaults to
`<input>_schematic.html`, other formats default to stdout. `--top` limits compilation
as for `compile`.

To *answer a question* about a design ("what drives `wrapped`?", "is `state` registered?"),
read the JSON (`-f json`) rather than the picture: each edge has `src`/`dst` cell ids,
pin indices, `net`, `width`, `select` and `kind` (`data`/`clock`/`reset`); each cell has
`kind`, `label`, `title`, `detail` (block or function body) and `line` (Python line).
To *show* a design to the user, write HTML (and offer `--open`), or an SVG for docs.

## Reading the drawing

- Ports: blue (in) / green (out) arrows. Operators: yellow pills. Mux: trapezoid (`s`,`1`,`0`).
- `always @(*)` blocks, helper-function calls and memory read ports: purple boxes.
- A `@seq` method is an orange next-state box feeding red register boxes (`D`, `clk`, `rst`, `Q`);
  the register output looping back underneath is the feedback path.
- Instances: `u_name : module` boxes; double-click (or the details panel) to open.
- Thick wire = bus (`/8` = 8 bits); dashed red = clock; dotted orange = reset;
  `[3:0]` at a sink = bit select; a number at a pin = a constant.
- Procedural blocks are deliberately not expanded into gates; their code is in the details panel.

## Checking a drawing visually

There is no browser in the test suite. To look at a page, screenshot it with headless
Chrome/Edge:

```sh
chrome --headless=new --hide-scrollbars --window-size=1500,900 \
  --screenshot=out.png "file:///$PWD/design_schematic.html"
```

Add `--blink-settings=preferredColorScheme=1` for the light theme.

## Changing `src/py2verilog/viz/`

- `netlist.py`: IR → cells/edges. Every IR expression and item type needs a case;
  `tests/test_viz.py::test_every_pin_is_wired_exactly_once` runs over all examples and fixtures.
- `layout.py`: deterministic layered layout. Keep it pure and deterministic (no set/dict
  iteration over identity-hashed objects, no randomness); `test_render_formats_are_deterministic`.
- `svg.py`, `html.py`, `export.py`: rendering only. The HTML must stay self-contained and
  offline (no CDN), so `test_html_embeds_every_module_and_its_verilog` rejects `http://` URLs.
- After a visual change, regenerate `docs/images/counter.svg` and `docs/images/ripple_carry.svg`
  with `py2verilog viz examples/<name>.py -o docs/images/<name>.svg` and look at them.
- Run `pytest -q tests/test_viz.py`, `ruff check .`, `ruff format --check .`, `mypy`.
  CI installs Graphviz so `test_dot_renders_with_graphviz` runs there.
