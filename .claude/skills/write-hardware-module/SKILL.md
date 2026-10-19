---
name: write-hardware-module
description: Write Python hardware descriptions that py2verilog compiles — combinational @module functions, Module classes with registers/@seq/@comb, FSMs with IntEnum + match, memories, submodule hierarchies and helper functions. Use when asked to design a circuit "in Python", convert an algorithm to hardware with this compiler, or add an example to examples/.
---

# Writing hardware in Python for py2verilog

The compiler reads the script with `ast` (it never runs it), so only the subset in
`docs/language-reference.md` is accepted. Everything must have a fixed bit width.

## Pick the shape

**Pure function of the inputs** -> a `@module` function:

```python
from py2verilog import UInt, module


@module
def saturating_add(a: UInt[8], b: UInt[8]) -> UInt[8]:
    total = a + b  # 9 bits: arithmetic never overflows
    return 255 if total > 255 else total
```

Multiple outputs: `-> {"sum": UInt[8], "carry": bool}` and `return s, c`.

**State over clock cycles** -> a `Module` subclass:

```python
from py2verilog import Bool, Input, Module, Output, Reg, UInt, comb, seq


class Accumulator(Module):
    en: Input[Bool]
    x: Input[UInt[8]]
    total: Output[UInt[16]]
    acc: Reg[UInt[16]] = 0  # reset value -> implicit clk + synchronous rst

    @seq
    def tick(self):  # always @(posedge clk); assignments are <=
        if self.en:
            self.acc = self.acc + self.x

    @comb
    def drive(self):  # always @(*) / assign
        self.total = self.acc
```

## Rules that trip people up

- Annotate every input, output, register and helper parameter: `UInt[n]`, `SInt[n]`, `bool`/`Bool`, or an `IntEnum`.
- Loops must be `for i in range(CONST)` (or over a literal tuple); they are unrolled. No `while`, `break`, `continue`.
- In `@seq`, reading `self.reg` always gives the value from the start of the cycle (non-blocking semantics).
- Every output/wire assigned in `@comb` must be assigned on every path (else: latch error). Assign a default first.
- A variable that keeps growing inside an `if`/`match` (`acc = acc + x` in a loop under a branch) needs an annotation: `acc: UInt[8] = 0`.
- Calling another `@module`/`Module` instantiates it; only at the top level of a function module or `@comb` method, never inside `if`/`match`/`@seq`.
- Signed `//` and `%` round toward zero (Verilog), not toward -inf like Python.
- Globals must be compile-time integers (`WIDTH = 8`); they become `localparam`s and can size types (`UInt[WIDTH + 1]`).

## Idioms

| Want | Write |
| --- | --- |
| bit / slice | `x[3]`, `x[0:4]` (LSB-first, half-open) -> `x[3]`, `x[3:0]` |
| concat / replicate | `cat(hi, lo)`, `rep(bit, 8)` |
| resize / reinterpret | `UInt[4](x)`, `SInt[16](x)` |
| reductions | `reduce_or(x)`, `reduce_and(x)`, `reduce_xor(x)` |
| FSM | `state: Reg[MyEnum] = MyEnum.IDLE` + `match self.state:` |
| memory | `mem: Mem[UInt[8], 16]`; write in `@seq`: `self.mem[a] = d`; read anywhere |
| set one bit | `y: UInt[8] = 0` then `y[i] = bit` |

## Finish

```sh
py2verilog compile design.py -o design.v
py2verilog verify design.py          # needs iverilog; see the verify-hardware skill
py2verilog viz design.py --open      # look at the circuit; see the visualize-hardware skill
```

When adding to `examples/`: give the module a docstring (it becomes a Verilog comment),
add a behavioural test in `tests/test_simulation.py`, then run
`python scripts/update_golden.py` and commit the new `tests/golden/<name>.v`.
