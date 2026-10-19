# Architecture

```text
               ┌────────────────────── frontend ───────────────────────┐
Python source ─▶ Program ─▶ Compiler ─▶ CombBody / ProcLowerer ─▶ ExprLowerer ─▶ typed IR
  (ast.parse)   (globals,   (modules,     (statements)              (expressions,
                 enums,      functions,                              semantics.py)
                 defs)       on demand)
                                                     │
            ┌────────────────── passes ──────────────┤
            ▼                                        ▼
       check (drivers)  ─▶  legalize (hoist part-selects)  ─▶  backend/verilog.py ─▶ .v
                                                     │
                                                     ├─▶ sim.py (reference model) ─▶ verify.py (iverilog)
                                                     └─▶ viz/ (netlist ─▶ layout ─▶ html / svg / dot / json)
```

| Module | Responsibility |
| --- | --- |
| `hdl.py` | Runtime stand-ins for the DSL so scripts are importable Python |
| `hwtypes.py` | `HWType` (width, signedness, enum tag), `MemType`, `wrap`, `join` |
| `semantics.py` | Type rules and value semantics of every operation (shared by frontend and simulator) |
| `ir.py` | Signals, expressions, statements, module items, functions, design |
| `frontend/program.py` | Top-level classification, DSL name/alias resolution, constant evaluation, annotations |
| `frontend/modules.py` | Builds function modules, class modules and helper functions |
| `frontend/lower.py` | Expression lowering, top-level SSA (`CombBody`), procedural regions (`ProcLowerer`) |
| `frontend/rewrite.py` | AST rewrites: early-return elimination, assigned-variable scans |
| `frontend/context.py` | Naming (Verilog keywords, uniqueness), `ModuleBuilder`, instantiation |
| `passes/check.py` | Exactly one driver per net; outputs driven; inputs never assigned |
| `passes/legalize.py` | Hoist part-select / truncation bases that are not plain signals |
| `passes/widths.py` | Verilog natural widths and exactness of operations |
| `passes/subst.py` | Generic IR rewriting (used to merge final SSA versions into ports) |
| `backend/verilog.py` | Verilog-2005 printer and expression sizing |
| `sim.py` | Cycle-based IR interpreter |
| `verify.py` | Random vectors, testbench generation, Icarus driver |
| `viz/netlist.py` | Legalised IR module → schematic: cells (ports, operators, muxes, blocks, registers, memories, instances) and nets |
| `viz/layout.py` | Deterministic layered layout (cycle breaking, layering, dummy nodes, barycentre ordering, isotonic placement) |
| `viz/svg.py`, `viz/html.py`, `viz/export.py` | SVG drawing, the self-contained interactive viewer, Graphviz DOT and JSON |

## The IR

Every expression node carries its **semantic type**: the exact width and
signedness of the value it denotes. `Signal`s are mutable (names are assigned
late) and compared by identity; expressions are immutable.

Module items are `ContAssign` (`assign`), `AlwaysComb` (`always @(*)`),
`AlwaysFF` (`always @(posedge clk)` with an optional reset branch) and
`Instance`. Functions hold their arguments, locals and a result variable.

## Lowering strategy

### Top level: SSA

`CombBody` lowers the straight-line top level of a function module or `@comb`
method. Each assignment creates a new *version* of the variable — a fresh net
driven by `assign` — whose type is the type of the assigned value. That is what
lets `count = count + x[i]` widen on every unrolled iteration, just as a Python
integer would. Constants and plain signal references are bound to the name
directly, so they cost no net. Partial assignments (`y[3] = b`) with constant
indices create a new version built from slices and the new bits.

At the end, each output's final version is *merged* into the port (the version
net is renamed to the port with `passes/subst.py`), so the common case prints as
`assign out = a + b;` without an intermediate wire.

### Control flow: procedural regions

An `if`, a `match`, or a loop containing either becomes a **region** lowered by
`ProcLowerer` into an `always @(*)` block. Every variable assigned in the region
gets a single `reg` whose type is the join of all values assigned to it. Reads
inside the region see that `reg`, so its type has to be known before the region is
lowered. `lower_region` therefore iterates: it lowers, collects the joined types,
and repeats until nothing changes (or asks for an annotation if a variable keeps
growing).

Before the region's statements, each variable that might be read before it is
written, or that is not assigned on every path, is initialised with its incoming
value (or 0). This keeps the block free of latches. Definite-assignment
tracking (`defined` sets intersected at merges) reports reads of variables that
may be unassigned.

`@seq` methods and helper functions are lowered as one region each, in `seq` mode
(non-blocking writes to `self.*`) and `func` mode (writes to the result variable).

### Early returns

`rewrite.eliminate_returns` moves the statements that follow a returning `if`
or `match` into the branches that do not return, so every `return` ends its path
and becomes an assignment to the output variables.

## Expression sizing

Verilog sizes most operators by their *context* (the widest operand in the
expression, or the assignment target), not by their operands alone. The backend
must reproduce the IR's semantic value regardless. `ExprPrinter.emit(e, ctx, req)`
receives the width the surrounding context imposes (`ctx`, 0 when
self-determined) and how many low bits matter (`req`), and:

- **widens** when the context would compute fewer bits than needed: `a + b > c`
  with 8-bit operands prints `(9'd0 + a + b) > c` so the carry survives;
- **isolates** a *non-exact* operation in a context wider than its semantic width.
  An operation is non-exact when its upper bits depend on the evaluation width:
  unsigned `-`, unsigned `~` and capped dynamic `<<`. Printing `{~c}` makes Verilog
  evaluate the operation self-determined and then zero-extend it.

This rests on one invariant, maintained by the type rules: the natural width
Verilog gives an emitted expression is never larger than its semantic width
(`passes/widths.py`). That is why `//` and `%` are typed as wide as their wider
operand.

Mixed signedness never reaches Verilog: `semantics.unify` converts the unsigned
operand with an explicit `$signed({1'b0, x})`. Truncating casts and part-selects of
expressions are hoisted into temporaries by `legalize` (Verilog cannot select bits
of an expression), and concatenation operands are always printed at their exact
width.

## Verification

`sim.py` interprets the IR with the same `semantics.eval_*` functions the frontend
used to type it: combinational items are iterated to a fixed point; a clock edge
computes all non-blocking updates across the hierarchy before committing them.

`verify.py` generates random vectors (biased towards min/max/0, reset held for two
cycles), records the simulator's outputs, writes a self-checking testbench that
applies the same vectors to the generated Verilog under Icarus, and compares every
output on every cycle. Registers and memories are zeroed at time 0 in both.

The test suite runs this for every module in `examples/` and `tests/fixtures/`.
`width_torture.py` exists only to exercise the sizing rules above.

## Visualisation

`viz/` reads the design after `legalize`, the same IR `backend/verilog.py` prints, so
the drawing and the Verilog agree net for net. `netlist.build_schematic` walks one
module:

- continuous assignments are expanded operator by operator into cells; `Cast`s and
  constant `Slice`/`Index` become annotations on the net (`[3:0]`), and constants are
  tied to the pin they feed;
- signal references are resolved lazily (all drivers are known only after every item
  is visited), so aliases like `assign count = state` collapse onto one net named after
  the signal each sink reads;
- an `AlwaysComb` is one cell (reads → writes); an `AlwaysFF` is a next-state cell
  feeding one register cell per written signal, with the clock and reset wired in, or
  the memory cell for a written `Mem`;
- an `Instance` is a cell whose pins are the child module's ports; instances are not
  flattened.

`layout.layout` places the cells (see [visualization.md](visualization.md#how-the-layout-works))
and the renderers only draw. Edges with the same `key` (source cell and pin) form
one net, which is what the viewer highlights.
