# Visualising the compiled circuit

`py2verilog viz` draws the hardware a Python script compiles to: every port,
operator, multiplexer, register, memory and submodule instance, and the nets that
connect them. It needs nothing beyond py2verilog itself: the layout is computed in
pure Python and the interactive page works offline.

![Schematic of examples/counter.py](images/counter.svg)

*`examples/counter.py`: the `@seq` method becomes next-state logic (`tick`) feeding the
`state` register, whose output loops back into it; the `@comb` method becomes the gate
network that drives `wrapped`.*

## Usage

```sh
py2verilog viz design.py                     # writes design_schematic.html (every module)
py2verilog viz design.py --open              # ...and opens it in the browser
py2verilog viz design.py -o design.html      # choose the file name
py2verilog viz design.py -o top.svg          # static SVG of the top module
py2verilog viz design.py -o alu.svg --module alu
py2verilog viz design.py -f dot | dot -Tpng -o design.png   # Graphviz
py2verilog viz design.py -f json > netlist.json             # for other tools
```

| Option | Meaning |
| --- | --- |
| `-o, --output FILE` | Output file. HTML goes to `<input>_schematic.html` by default; the other formats go to stdout. |
| `-f, --format` | `html`, `svg`, `dot` or `json`. Default: taken from the `-o` extension (`.htm`, `.gv` also work), else `html`. |
| `--module M` | Draw only module `M` (for `svg`, the default is the top module). |
| `--top M` | Compile only `M` and the modules it instantiates (as for `compile`). |
| `--open` | Open the result in the default web browser. |

The formats:

- **html**: one self-contained page holding every module. You can navigate the
  instance hierarchy, inspect cells and nets, and read the generated Verilog next to
  the drawing.
- **svg**: a static drawing of one module. It follows the light/dark preference of the
  page that shows it, so it works in READMEs and documentation.
- **dot**: one Graphviz `digraph` per module, with record nodes whose fields are the
  pins, for people who prefer Graphviz's layout or need PDF/PNG output.
- **json**: the netlist (`top`, then each module's `cells` and `edges`), for scripts
  and other tools.

From Python:

```python
from py2verilog.compiler import compile_file
from py2verilog.viz import build_schematic, layout, render

result = compile_file("examples/ripple_carry.py")
page = render(result, "html")  # str; also "svg", "dot", "json"
sch = build_schematic(result.design.module("full_adder"))
print([c.label for c in sch.cells], len(sch.edges))
```

## What is drawn

The schematic is built from the **legalised IR**, the same data structure the
Verilog backend prints. Every named net in the drawing is therefore a `wire`/`reg`
of the generated Verilog, and every cell corresponds to an operator or block in it.
Each module is drawn on its own; instances are not flattened, but you can open them.

| Cell | Drawn as | Comes from |
| --- | --- | --- |
| input / output port | blue / green arrow | function parameters, `Input[...]`, `Output[...]`, return values |
| operator | yellow pill labelled `+`, `==`, `&&`, `~`, `<<`... | expressions in `assign`s |
| multiplexer | trapezoid with `s`, `1`, `0` pins | `x if c else y`, `min`, `max`, `abs` |
| concatenation / replication | `{ }`, `{N{ }}` | `cat(...)`, `rep(...)`, bit assignment `y[i] = b` |
| dynamic bit select | `[ ]` | `x[i]` with a variable `i` |
| function call | purple box `name()` | an undecorated helper function (the body is in the details panel) |
| memory read port | purple box `mem[ ]` | `mem[addr]` |
| `always @(*)` block | purple box named after the block | `if`/`match`/loops lowered to procedural code |
| next-state logic | orange box named after the `@seq` method | the body of an `always @(posedge clk)` |
| register | red box with `D`, `clk` (▷), `rst`, `Q` | each `Reg` (or registered output) written by a `@seq` method |
| memory | red box `write`, `clk` → `data` | `Mem[...]` |
| instance | box `u_name : module` with the child's ports | calling another `@module` / `Module` |

Wires:

- **Thick** wires are buses; `/8` at a source gives the width.
- **Dashed red** wires carry a clock, **dotted orange** a reset.
- A label like `[3:0]` or `[2]` at a sink is a constant bit/part select. Casts and
  constant selects are shown on the wire, not as cells.
- **Constants** are written at the pin they feed (`255 →`), not as separate cells.
- **Feedback** (a register output that feeds its own next-state logic) is routed as a
  loop underneath the cells it spans.
- Nets driven by an operator are labelled with their Verilog name (`same`,
  `tmp_3`); the names of other nets appear on hover and in the details panel.

Procedural blocks are drawn as single cells rather than gates: their inputs are the
signals the block reads, their outputs the signals it assigns, and the details panel
shows the block's code. Expanding them into multiplexer trees would be synthesis,
which Yosys does better (see [verifying hardware](../.claude/skills/verify-hardware/SKILL.md)).

## The HTML viewer

| Action | Effect |
| --- | --- |
| hover a cell / wire | highlights it and everything it connects to (a whole net for a wire) |
| click a cell / wire | pins the highlight and shows details: kind, Python line, every pin with its net and width, fan-out, the block or function body |
| double-click an instance (or **Open** in the details) | opens the submodule; the breadcrumb and hierarchy tree track the path |
| **Esc** / **Backspace** | clears the selection, then goes up one level |
| drag, mouse wheel | pan, zoom around the pointer |
| **f** / **Fit** | fit the drawing to the window |
| **v** / **s** | switch to the module's generated Verilog / back to the schematic |
| **/** | search cells and nets by name (matches are highlighted) |
| ◐ | toggle light/dark (otherwise follows the system setting) |

## How the layout works

`viz/layout.py` is a small Sugiyama-style layered layout, deterministic so that the
same design always produces the same file:

1. **Cycle breaking**: a depth-first search from the data inputs marks back edges
   (register feedback). They are laid out reversed and routed as loops.
2. **Layering**: longest path from the inputs. Inputs share the first column and
   outputs the last.
3. **Dummy nodes** split wires that span several columns so they get their own slot.
4. **Ordering**: alternating barycentre sweeps reduce crossings; the best order wins.
5. **Placement**: each column is positioned by weighted isotonic regression, so
   cells line up with the pins that drive them while keeping their order and spacing.

Wires are cubic curves through their dummy points. Feedback loops are orthogonal and
run below the cells they span.

## Limitations

- Large flat designs (hundreds of cells in one module) are laid out correctly but get
  dense. Use `--module`, the search box, or split the design into submodules.
- Procedural blocks are not expanded into gates (see above).
- Text widths are estimated for a 12px monospace font, so very long names can crowd
  their neighbours with unusual fonts.
