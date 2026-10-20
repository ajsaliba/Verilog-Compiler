# Language reference

py2verilog accepts a statically sized subset of Python. This page lists everything
the compiler understands and the Verilog each construct becomes. Anything not listed
is rejected with an error that points at the offending line.

- [Scripts](#scripts)
- [Types](#types)
- [Function modules](#function-modules)
- [Class modules](#class-modules)
- [Expressions](#expressions)
- [Statements](#statements)
- [Helper functions](#helper-functions)
- [Tables (ROMs)](#tables-roms)
- [Hierarchy](#hierarchy)
- [Parameters](#parameters)
- [Clocks and resets](#clocks-and-resets)
- [Inout pads](#inout-pads)
- [Extern modules (vendor primitives)](#extern-modules-vendor-primitives)
- [Board pins](#board-pins)
- [Width and sign rules](#width-and-sign-rules)
- [Differences from Python](#differences-from-python)

## Scripts

A script is ordinary, importable Python. At the top level the compiler recognises:

| Top-level statement | Meaning |
| --- | --- |
| `from py2verilog import ...` / `import py2verilog as hw` | the DSL vocabulary (aliases are tracked) |
| `NAME = <integer expression>` | compile-time constant; usable in widths, loop bounds and logic (`localparam`) |
| `NAME = (1, 2, 3)`, `"text"`, `b"..."`, `tuple(f(i) for i in range(n))` | a [table](#tables-roms): a ROM when indexed by a signal |
| `A, B = 1, 2` / `RED, GREEN = range(2)` | several constants (or tables) at once |
| `PINS = {"port": pin(...)}`, `PINS_IO = "LVCMOS33"` | [board pins](#board-pins) for `py2verilog pins` |
| `class X(IntEnum)` (or `Enum`) with integer / `auto()` members | an enumerated type (sized `localparam`s) |
| `@module def ...` | a combinational module |
| `class X(Module)` | a module with ports, registers and logic methods |
| `class X(Extern)` | a module implemented elsewhere (vendor primitive / IP), see [externs](#extern-modules-vendor-primitives) |
| undecorated `def` with annotations | a helper function (Verilog `function`), compiled when used |
| docstrings, `if __name__ == "__main__":` | ignored |

Other top-level statements are ignored with a warning. Constant expressions may use
`+ - * // % ** << >> & | ^ ~`, comparisons, `and/or/not`, conditional expressions,
`min`, `max`, `abs`, `clog2(n)`, `n.bit_length()` and other constants - and, to build
tables: tuples, strings, indexing and slicing, `in`, `len`, `ord`, `chr`, `range`,
`tuple`/`list`, `sum`, `min`/`max`/`sorted`/`reversed`/`any`/`all` of a sequence, `+`
and `*` on sequences, and list or generator comprehensions (several `for`s, `if`
filters, tuple unpacking).

## Types

| Annotation | Hardware |
| --- | --- |
| `UInt[n]` | unsigned `[n-1:0]` |
| `SInt[n]` | two's complement `signed [n-1:0]` |
| `Bool`, `bool` | one bit |
| `MyEnum` (an `IntEnum`) | unsigned, just wide enough for its largest member |

Widths are compile-time expressions: `UInt[WIDTH + 1]`, `UInt[clog2(DEPTH)]`.

## Function modules

```python
@module
def name(a: UInt[8], b: SInt[4], en: bool) -> UInt[9]:
    ...
    return value
```

- Each parameter is an input port (annotation required; no defaults or `*args`).
- The return annotation describes the outputs:
  - a single type → one output named `out`;
  - `tuple[T1, T2]` → outputs `out0`, `out1`;
  - a dict literal `{"sum": UInt[8], "carry": bool}` → named outputs, in order.
- Every path must end in `return` (early returns are fine: `if c: return a` is
  rewritten to `if c: ... else: <rest>`). Returning a tuple fills multiple outputs.

## Class modules

```python
class Name(Module):
    clk: Clock  # optional; implicit `clk` when @seq logic exists
    rst: Reset  # optional; AsyncReset, ResetN (active low) or AsyncResetN
    N: Param = 8  # a compile-time parameter (see Parameters)
    a: Input[UInt[8]]
    y: Output[UInt[8]]  # driven by @comb logic ...
    q: Output[UInt[8]] = 0  # ... or registered: assigned in @seq, with reset value
    r: Reg[UInt[8]] = 0  # register with reset value (no default -> no reset)
    w: Wire[Bool]  # internal combinational net
    m: Mem[UInt[16], 32]  # memory: reg [15:0] m [0:31]
    rom: Mem[UInt[8], 16] = "hello"  # ... with initial contents (a table, tuple or string)
    sda: InOut[Bool]  # bidirectional pad, driven with tristate()

    @seq
    def tick(self): ...  # always @(posedge clk)

    @seq(clock="pix_clk", edge="falling")
    def other(self): ...  # always @(negedge pix_clk)

    @comb
    def logic(self): ...  # assign / always @(*)
```

- Ports appear in the order declared, after the clock and reset.
- If any register has a reset value and no reset is declared, an active-high
  synchronous `rst` input is added. The reset branch assigns exactly the registers
  that the block drives and that have reset values.
- **`@seq` methods**: assignments to `self.reg` / registered outputs / memory words
  are non-blocking. Reading `self.reg` always gives the value from the start of the
  cycle. Local variables are blocking temporaries.
- **`@comb` methods**: assign outputs and wires. Every signal a method assigns must be
  assigned on every path (otherwise the compiler reports the latch it would infer).
  A signal may be driven by only one method.
- Registers cannot be assigned in `@comb`; wires and `@comb` outputs cannot be assigned in `@seq`.
- A memory with initial contents gets an `initial` block (FPGA block RAM / ROM
  initialisation); missing words are 0. A string stores its character codes.

## Expressions

| Python | Verilog | Result type |
| --- | --- | --- |
| `a + b`, `a - b` | `+`, `-` | `max(wa, wb) + 1` bits |
| `a * b` | `*` | `wa + wb` bits |
| `a // b`, `a % b` | `/`, `%` | `max(wa, wb)` (`+1` for signed `//`) |
| `a & b`, `a \| b`, `a ^ b` | `&`, `\|`, `^` | `max(wa, wb)` |
| `~a` | `~` | same as `a` |
| `-a` | `-` | signed, `wa + 1` |
| `a << k` (constant) | `<<` | `wa + k` |
| `a << s` (dynamic) | `<<` | `wa + 2**ws - 1` (capped at +64 bits) |
| `a >> s` | `>>` (`>>>` if signed) | same as `a` |
| `2 ** s` | `1 << s` | |
| `==`, `!=`, `<`, `<=`, `>`, `>=` (chains allowed) | same | 1 bit |
| `x in (1, 2, 3)`, `not in` | `==`/`!=` with `\|\|`/`&&` | 1 bit |
| `and`, `or`, `not` | `&&`, `\|\|`, `!` | 1 bit |
| `x if c else y` | `c ? x : y` | wider of the two |
| `x[i]` (constant or signal), `x[-1]` | bit select | 1 bit |
| `x[lo:hi]` (LSB-first, half-open), `x[4:]` | part select `x[hi-1:lo]` | `hi - lo` bits |
| `cat(a, b, ...)` (first = most significant) | `{a, b, ...}` | sum of widths |
| `rep(x, n)` | `{n{x}}` | `n * wx` |
| `UInt[n](x)`, `SInt[n](x)`, `MyEnum(x)` | resize / reinterpret | the named type |
| `Bool(x)`, `bool(x)` | `x != 0` | 1 bit |
| `int(x)` | `x` (drops enum-ness) | |
| `min(...)`, `max(...)`, `abs(x)` | comparators + `?:` | |
| `len(x)` | compile-time width of `x` | constant |
| `reduce_or(x)`, `reduce_and(x)`, `reduce_xor(x)` | `\|x`, `&x`, `^x` | 1 bit |
| `popcount(x)` | adder tree of the bits | `x.bit_length()`-sized count |
| `TABLE[i]`, `TABLE[i][j]` (a global table) | ROM function call `TABLE(addr)` | the table's element type |
| `ord("A")` | the character code | constant |
| `tristate(value, enable)` | `enable ? value : 'bz` | only as the whole driver of an `InOut` |
| `self.mem[addr]` | memory read | word type |
| `Enum.MEMBER`, `Enum.MEMBER.value` | `localparam` / literal | enum type |
| `self.PARAM`, `PARAM` (a class `Param`) | `localparam` | constant |
| `True`, `False`, integer literals | sized literals | narrowest fitting type |

Operations on constants are folded at compile time with Python semantics.

## Statements

| Python | Hardware |
| --- | --- |
| `x = expr` at the top level of a body | a new net + `assign` (SSA: `x`, `x_1`, ...); constants and plain signals are bound without a net |
| `x: UInt[4] = expr` | fixes `x`'s type for the rest of the body (assignments truncate/extend) |
| `x += e`, `x -= e`, ... | `x = x op e` |
| `a, b = b, a` / `s, c = module(...)` | tuple assignment (all right-hand sides read first) |
| `x[i] = bit`, `x[lo:hi] = v` | bit / part assignment (the variable must already hold a full value) |
| `if` / `elif` / `else` | `always @(*)` block (or inside `@seq`); constant conditions are elaborated away |
| `match v:` with `case 1:`, `case A \| B:`, `case Enum.X:`, `case _:` | `case` / `default` |
| `for i in range(a, b, step)`, `for x in (1, 2, 3)`, `for v in TABLE`, `reversed(range(n))` | unrolled; `i` is a constant in each copy |
| `return` | drives the module outputs / function result |
| `Child(pad=self.pad)` as a statement | an instance used only for its pads (or side effects) |
| `assert <constant>` | checked at compile time (assertions on signals are ignored with a warning) |
| `pass`, docstrings | nothing |

Not supported (compile error): `while`, `break`, `continue`, `try`, `with`, `raise`,
`del`, `global`, nested functions/classes, lambdas, lists, dicts, strings, floats,
`/` (true division), recursion, match guards and capture patterns.

### Variables inside control flow

Inside an `if`/`match` (or a loop containing one) each variable becomes one `reg`.
Its width is the join of every value assigned to it, found by iterating to a fixed
point. If a variable keeps widening (an accumulator updated in a loop under a
branch), the compiler asks for an annotation such as `acc: UInt[8] = 0`.

At the start of each `always @(*)` block, a variable that is not assigned on every
path is first given its previous value (or 0), so no latches are inferred. A
variable that is only assigned on some paths cannot be read after the `if`.

## Helper functions

```python
def saturate(x: UInt[9]) -> UInt[8]:
    """Becomes a Verilog function."""
    return 255 if x > 255 else x
```

Parameters and the return type must be annotated. The body may use any statements
allowed in procedural code (if/match/loops/early returns). Functions may call other
helpers but not themselves, cannot use `self`, and cannot instantiate modules. A
function is emitted inside every module that calls it.

## Tables (ROMs)

A global tuple, list, string, `bytes` or comprehension is a *table*. Read with a
constant index it is a constant; read with a signal it becomes a ROM - a Verilog
`function` with one `case` item per non-zero word, which synthesis maps to LUTs or
block RAM (register the read in `@seq` to get a synchronous ROM).

```python
SEGMENTS = (0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F)
GAMMA = tuple((i * i + 254) // 255 for i in range(256))
FONT = tuple(tuple(sum(1 << (6 - i) for i in range(5) if row[i] == "#") for row in g) for g in ART)
STEP: Rom[SInt[2]] = (0, -1, 1, 0, 1, 0, 0, -1, -1, 0, 0, 1, 0, 1, -1, 0)
MSG = "Hello"

self.seg = ~SEGMENTS[digit]            # assign seg = ~SEGMENTS(digit);
bits = FONT[glyph][row]                # 2-D: address = glyph * 8 + row
```

| Rule | Detail |
| --- | --- |
| element type | the narrowest type holding every element (signed if any is negative), or `Rom[T]` |
| strings | tables of character codes (`MSG[0] == 72`); in constant expressions they stay strings |
| several dimensions | nested tuples of equal length; index every dimension with signals, extra subscripts select bits (`T[i][3]`) |
| out of range | reads 0 (the index is compared with the length when it can exceed it) |
| also | `len(T)`, `x in T`, `for v in T:`, memory contents `Mem[T, n] = TABLE` |

## Hierarchy

Calling a module instantiates it:

```python
s, cout = full_adder(a[i], b[i], carry)  # @module function: positional or keyword
count = Counter(en=go)  # Module class: keyword or declared order
```

- One output → the call is an expression; several → unpack them.
- Simple arguments (`x`, `x[3]`, `x[7:4]`, constants) connect directly to the port;
  other expressions go through a wire `u_<module>_<port>`.
- A sequential child's clock and reset are connected to the parent's (created if needed).
- Instantiation is allowed only at the top level of a function module or `@comb`
  method (including unrolled loops), never inside `if`/`match`, `@seq` or helpers.

## Parameters

A class module declares compile-time parameters with `Param` and a default. Inside
the class they are constants (`self.N` in methods, or just `N`, also in widths).
Instantiating with other values *specialises* the module: each distinct set of values
is compiled to its own Verilog module named after the values that differ.

```python
class UartTx(Module):
    CLKS_PER_BIT: Param = 868
    timer: Reg[UInt[clog2(CLKS_PER_BIT)]] = 0
    ...

tx = UartTx(CLKS_PER_BIT=434, send=go, data=byte)     # module UartTx_CLKS_PER_BIT_434
```

Defaults may use earlier parameters (`HALF: Param = N // 2`). The top module is
specialised with `compile_file(..., top="UartTx", params={"CLKS_PER_BIT": 4})` or
`py2verilog compile f.py --top UartTx -P CLKS_PER_BIT=4` - handy for fast simulations
of designs whose timing comes from the clock frequency.

## Clocks and resets

| Declaration | Port | Reset condition |
| --- | --- | --- |
| `clk: Clock` | clock input (several allowed; the first is the default) | |
| `rst: Reset` | synchronous, active high | `if (rst)` |
| `rst: AsyncReset` | asynchronous, active high | `posedge rst` |
| `rst_n: ResetN` | synchronous, active low | `if (!rst_n)` |
| `rst_n: AsyncResetN` | asynchronous, active low | `negedge rst_n` |

`@seq` uses the default clock and reset. `@seq(clock="pix_clk")` (or
`clock=self.pix_clk`) picks another clock - a `Clock`, an `Input` or a `Wire` such as
a PLL output - `reset="..."` another reset and `edge="falling"` the falling edge.

Submodules get the parent's default clock and reset; pass others by keyword:
`Serializer(clk=self.clk_tmds, word=w)`. A reset of the other polarity is inverted
automatically. The simulator treats clocks as ordinary signals, so several domains,
divided clocks and clocks from submodules all simulate; `Simulator.step(clock=...)`
toggles any clock, and `py2verilog verify` gives every secondary clock random levels.

## Inout pads

`InOut[T]` declares a bidirectional pin. Reading it gives the level on the wire;
`tristate(value, enable)` drives it while `enable` is high and releases it otherwise.
Open-drain buses (I2C, 1-Wire, PS/2) only ever drive 0:

```python
class I2c(Module):
    scl: InOut[Bool]
    sda: InOut[Bool]
    sda_low: Reg[Bool] = 0

    @comb
    def pads(self):
        self.sda = tristate(0, self.sda_low)   # assign sda = sda_low ? 1'b0 : 1'bz;
        self.bit_in = self.sda                 # the bus level, whoever drives it
```

- The `tristate()` assignment must be unconditional at the top of an `@comb`
  method; put the condition in `enable`. A plain `self.pad = x` always drives.
- A pad has one driver: this module or one submodule (`Child(sda=self.sda)`).
- In simulation `Simulator.poke("sda", v)` sets what the outside world drives; the
  design's own driver wins while it is enabled. `verify` drives pads weakly
  (`assign (weak0, weak1)`) from the testbench.

## Extern modules (vendor primitives)

`class X(Extern)` declares a module that exists outside the design: an FPGA primitive
(PLL, clock buffer, `OBUFDS`, serialiser, DDR output) or your own Verilog IP. Its
ports are declared as usual and keep their exact names; its `Param`s may be integers,
strings, floats or sized values (`UInt[64](0xF0)` -> `64'hf0`) and are printed on each
instance as `#(...)`.

```python
class OBUFDS(Extern):
    IOSTANDARD: Param = "DEFAULT"
    I: Input[Bool]
    O: Output[Bool]
    OB: Output[Bool]

    @comb
    def model(self):  # optional: how it behaves, for simulation only
        self.O = self.I
        self.OB = not self.I

p, n = OBUFDS(I=bit, IOSTANDARD="TMDS_33")   # OBUFDS #(.IOSTANDARD("TMDS_33")) u_OBUFDS (...)
```

| `--externs` / `externs=` | the extern modules become |
| --- | --- |
| `omit` (default) | nothing: the vendor library provides them |
| `stub` | `(* blackbox *)` declarations, for Verilator and generic Yosys |
| `model` | their `@comb` / `@seq` model (a stub if there is none); `verify` uses this |

A design that uses an extern without a model cannot be simulated: `verify` reports
it as *skipped*. Externs with `@seq` models must declare their clock and reset.

## Board pins

A `PINS` table maps the top module's ports to package pins, and `py2verilog pins`
writes the constraints file of each toolchain from it: `xdc` (Vivado), `pcf` (iCE40),
`lpf` (ECP5), `cst` (Gowin), `qsf` (Quartus) and `sdc` (clocks).

```python
PINS = {
    "clk": pin("W5", clock_mhz=100),          # also creates the clock constraint
    "led": pin(["U16", "E19", "U19", "V19"]),  # a bus, bit 0 first
    "btn": "U18",                              # a plain location
    "sda": pin("B16", pull="up"),              # pull="up" | "down" | "keeper" | "none"
    "tx": pin("A18", io="LVCMOS33", drive=8),
}
PINS_IO = "LVCMOS33"  # default I/O standard
```

```sh
py2verilog pins design.py -o basys3.xdc        # format from the extension
py2verilog pins design.py -f pcf --top Top     # or explicitly
```

Every bus must list one pin per bit and no pin may be used twice; ports without a pin
are listed in a comment (and a warning). See [fpga-guide.md](fpga-guide.md).

## Width and sign rules

- **No silent overflow in expressions**: result widths grow (see the table above), so an
  expression's value equals the Python integer result whenever its operands are in range.
- **Assignment truncates or extends** to the target's declared type (zero-extension for
  unsigned values, sign-extension for signed values).
- **Signed meets unsigned**: the unsigned operand is first converted to a signed value one
  bit wider (`$signed({1'b0, u})`), so `u > s` and `u + s` behave like Python.
- **Unsigned subtraction** has `max(wa, wb) + 1` bits and wraps modulo that width: `a - b`
  with `a < b` is a large positive number, as in hardware. Use `SInt` for signed results.
- **Literals** take the narrowest type that holds them and adopt the signedness of the other operand.

The backend preserves these semantics against Verilog's context-dependent sizing; see
[architecture.md](architecture.md#expression-sizing).

## Differences from Python

| Situation | Python | py2verilog |
| --- | --- | --- |
| assignment to a narrower signal | value unchanged | truncated (hardware wrap-around) |
| signed `//` and `%` | round toward −∞ | round toward zero (Verilog), with a warning |
| division by zero on signals | exception | `x` in Verilog, 0 in the simulator |
| reading `self.reg` after assigning it in `@seq` | new value | old value (non-blocking semantics) |
| a table index past the end | `IndexError` | 0 |
| `~x` on an unsigned value | `-x - 1` | bitwise NOT within `x`'s width |
| `a and b` | returns an operand | 1-bit logical AND |
