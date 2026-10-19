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
- [Hierarchy](#hierarchy)
- [Width and sign rules](#width-and-sign-rules)
- [Differences from Python](#differences-from-python)

## Scripts

A script is ordinary, importable Python. At the top level the compiler recognises:

| Top-level statement | Meaning |
| --- | --- |
| `from py2verilog import ...` / `import py2verilog as hw` | the DSL vocabulary (aliases are tracked) |
| `NAME = <integer expression>` | compile-time constant; usable in widths, loop bounds and logic (`localparam`) |
| `class X(IntEnum)` (or `Enum`) with integer / `auto()` members | an enumerated type (sized `localparam`s) |
| `@module def ...` | a combinational module |
| `class X(Module)` | a module with ports, registers and logic methods |
| undecorated `def` with annotations | a helper function (Verilog `function`), compiled when used |
| docstrings, `if __name__ == "__main__":` | ignored |

Other top-level statements are ignored with a warning. Constant expressions may use
`+ - * // % ** << >> & | ^ ~`, comparisons, `and/or/not`, conditional expressions,
`min`, `max`, `abs`, `clog2(n)`, `n.bit_length()` and other constants.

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
    rst: Reset  # optional; AsyncReset for an asynchronous reset
    a: Input[UInt[8]]
    y: Output[UInt[8]]  # driven by @comb logic ...
    q: Output[UInt[8]] = 0  # ... or registered: assigned in @seq, with reset value
    r: Reg[UInt[8]] = 0  # register with reset value (no default -> no reset)
    w: Wire[Bool]  # internal combinational net
    m: Mem[UInt[16], 32]  # memory: reg [15:0] m [0:31]

    @seq
    def tick(self): ...  # always @(posedge clk)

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
| `self.mem[addr]` | memory read | word type |
| `Enum.MEMBER`, `Enum.MEMBER.value` | `localparam` / literal | enum type |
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
| `for i in range(a, b, step)`, `for x in (1, 2, 3)`, `reversed(range(n))` | unrolled; `i` is a constant in each copy |
| `return` | drives the module outputs / function result |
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
| `~x` on an unsigned value | `-x - 1` | bitwise NOT within `x`'s width |
| `a and b` | returns an operand | 1-bit logical AND |
