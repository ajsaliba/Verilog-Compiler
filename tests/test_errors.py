"""User errors are reported with a location, a clear message and (often) a hint."""

import pytest

from py2verilog.errors import CompileError

from conftest import compile_snippet

HEADER_LINES = 2  # lines added by compile_snippet


def error_of(src: str) -> CompileError:
    with pytest.raises(CompileError) as info:
        compile_snippet(src)
    return info.value


CASES = [
    # (source, message fragment, 1-based line within the snippet or None)
    (
        """
        @module
        def f(a: UInt[8]) -> UInt[8]:
            while a:
                a = a - 1
            return a
        """,
        "while loops",
        4,
    ),
    (
        """
        @module
        def f(a: UInt[8]) -> UInt[8]:
            return a / 2
        """,
        "true division",
        4,
    ),
    (
        """
        @module
        def f(a: UInt[8], sel: bool) -> UInt[8]:
            if sel:
                return a
        """,
        "does not return a value on every path",
        3,
    ),
    (
        """
        @module
        def f(a: UInt[8], sel: bool) -> UInt[8]:
            if sel:
                t = a
            return t
        """,
        "may be unassigned",
        6,
    ),
    (
        """
        @module
        def f(a: UInt[8]) -> UInt[8]:
            return b
        """,
        "name 'b' is not defined",
        4,
    ),
    (
        """
        @module
        def f(a) -> UInt[8]:
            return a
        """,
        "missing type annotation",
        None,
    ),
    (
        """
        @module
        def f(a: UInt[8]) -> UInt[8]:
            return a[3:20]
        """,
        "out of range",
        4,
    ),
    (
        """
        class C(Module):
            a: Input[UInt[8]]
            y: Output[UInt[8]]
            r: Reg[UInt[8]]

            @comb
            def logic(self):
                self.r = self.a
                self.y = self.r
        """,
        "can only be assigned in @seq",
        9,
    ),
    (
        """
        class C(Module):
            a: Input[UInt[8]]
            sel: Input[Bool]
            y: Output[UInt[8]]

            @comb
            def logic(self):
                if self.sel:
                    self.y = self.a
        """,
        "would infer a latch",
        None,
    ),
    (
        """
        class C(Module):
            a: Input[UInt[8]]
            y: Output[UInt[8]]

            @comb
            def one(self):
                self.y = self.a

            @comb
            def two(self):
                self.y = self.a + 1
        """,
        "driven from more than one place",
        None,
    ),
    (
        """
        class C(Module):
            a: Input[UInt[8]]
            y: Output[UInt[8]]
        """,
        "never driven",
        None,
    ),
    (
        """
        @module
        def f(a: UInt[8]) -> UInt[8]:
            return f(a)
        """,
        "recursive module instantiation",
        4,
    ),
    (
        """
        def g(x: UInt[8]) -> UInt[8]:
            return g(x)

        @module
        def f(a: UInt[8]) -> UInt[8]:
            return g(a)
        """,
        "recursive function",
        None,
    ),
    (
        """
        @module
        def f(a: UInt[8], sel: bool) -> UInt[8]:
            acc = a
            if sel:
                for i in range(4):
                    acc = acc + a
            return acc
        """,
        "cannot infer a fixed width",
        None,
    ),
    (
        """
        @module
        def inner(a: UInt[8]) -> UInt[8]:
            return a

        @module
        def f(a: UInt[8], sel: bool) -> UInt[8]:
            if sel:
                return inner(a)
            return a
        """,
        "submodules can only be instantiated at the top level",
        9,
    ),
    (
        """
        @module
        def f(a: UInt[8]) -> UInt[8]:
            for i in range(8):
                if a[i]:
                    break
            return a
        """,
        "break/continue",
        4,
    ),
    (
        """
        class Op(IntEnum):
            A = 0
            B = 1

        @module
        def f(op: Op) -> UInt[2]:
            match op:
                case 7:
                    return 1
                case _:
                    return 0
        """,
        "can never match",
        9,
    ),
    (
        """
        @module
        def f(a: UInt[8]) -> UInt[8]:
            x = a
            x[3] = 1 if False else a[0]
            return "text"
        """,
        "str literals have no hardware meaning",
        6,
    ),
    (
        """
        class C(Module):
            y: Output[UInt[8]]

            @seq
            def tick(self):
                self.z = 1
        """,
        "is not declared",
        7,
    ),
    (
        """
        @module
        def f(a: UInt[8]) -> UInt[8]:
            print(a)
            return a
        """,
        "expression statement has no effect",
        4,
    ),
]


@pytest.mark.parametrize(("src", "fragment", "line"), CASES)
def test_error_messages(src, fragment, line):
    err = error_of(src)
    assert fragment in err.message, err.format()
    if line is not None:
        assert err.loc is not None
        assert err.loc.line - HEADER_LINES == line, err.format()
    text = err.format()
    assert "error:" in text


def test_error_format_shows_source_and_caret():
    err = error_of(
        """
        @module
        def f(a: UInt[8]) -> UInt[8]:
            return a / 2
        """
    )
    lines = err.format().splitlines()
    assert lines[1].strip() == "return a / 2"
    assert lines[2].strip() == "^"
    assert "hint:" in lines[-1]


def test_syntax_error():
    err = error_of("def broken(:\n")
    assert "invalid Python syntax" in err.message


def test_no_modules():
    err = error_of("X = 1\n")
    assert "no hardware modules" in err.message


def test_unknown_top():
    with pytest.raises(CompileError, match="top module 'nope' not found"):
        compile_snippet(
            """
            @module
            def f(a: UInt[8]) -> UInt[8]:
                return a
            """,
            top="nope",
        )


# Errors of the FPGA-oriented features: tables, memory contents, parameters, externs,
# clocking options and inout pads.
FPGA_CASES = [
    (
        """
        T = (1, 2)

        @module
        def f(a: UInt[1]) -> UInt[2]:
            return T
        """,
        "table 'T' must be indexed",
        6,
    ),
    (
        """
        T = (1, 2, 3)

        @module
        def f(a: UInt[2]) -> UInt[2]:
            return T[0:2][a]
        """,
        "table slices only exist at compile time",
        6,
    ),
    (
        """
        T = (1, 2)

        @module
        def f(a: UInt[1]) -> UInt[2]:
            return T[5]
        """,
        "index 5 is out of range for 2 elements",
        6,
    ),
    (
        """
        T = ((1, 2), (3,))

        @module
        def f(a: UInt[1]) -> UInt[2]:
            return T[a][0]
        """,
        "rows of different lengths",
        6,
    ),
    (
        """
        T = ((1, 2), (3, 4))

        @module
        def f(a: UInt[1]) -> UInt[3]:
            return T[a] + 1
        """,
        "has 2 dimensions; index every one of them",
        6,
    ),
    (
        """
        T: Rom[UInt[2]] = (1, 5)
        """,
        "holds 5, which does not fit UInt[2]",
        2,
    ),
    (
        """
        T = ()
        """,
        "table 'T' is empty",
        2,
    ),
    (
        """
        T = (1, 2)

        @module
        def f(a: UInt[1]) -> UInt[2]:
            return T(a)
        """,
        "is indexed with [], not called",
        6,
    ),
    (
        """
        A, B, C = (1, 2)
        """,
        "cannot unpack this value into 3 names",
        2,
    ),
    (
        """
        @module
        def f(a: UInt[1]) -> UInt[8]:
            return ord(a)
        """,
        "ord() takes a one-character string literal",
        4,
    ),
    (
        """
        class M(Module):
            q: Output[UInt[8]]
            m: Mem[UInt[8], 4] = (1, 2, 3, 4, 5)

            @comb
            def go(self):
                self.q = self.m[0]
        """,
        "has 4 words but 5 initial values",
        4,
    ),
    (
        """
        class M(Module):
            q: Output[UInt[8]]
            m: Mem[UInt[8], 4] = (300,)

            @comb
            def go(self):
                self.q = self.m[0]
        """,
        "initial value 300 does not fit UInt[8]",
        4,
    ),
    (
        """
        class M(Module):
            q: Output[UInt[8]]
            m: Mem[UInt[8], 4] = 7

            @comb
            def go(self):
                self.q = self.m[0]
        """,
        "must be a tuple of integers or a string",
        4,
    ),
    (
        """
        class C(Module):
            N: Param = 2
            q: Output[UInt[2]]

            @comb
            def go(self):
                self.q = self.N

        class Top(Module):
            q: Output[UInt[2]]

            @comb
            def go(self):
                self.q = C(NOPE=3)
        """,
        "has no input or parameter named 'NOPE'",
        15,
    ),
    (
        """
        class C(Module):
            N: Param = "fast"
            q: Output[UInt[2]]

            @comb
            def go(self):
                self.q = 1
        """,
        "must be an integer",
        3,
    ),
    (
        """
        class C(Module):
            N: Param
            q: Output[UInt[2]]
        """,
        "parameter 'N' needs a default value",
        3,
    ),
    (
        """
        class C(Module):
            N: Param = 2
            q: Output[UInt[2]]

            @comb
            def go(self):
                self.q = self.N

        class Top(Module):
            a: Input[UInt[2]]
            q: Output[UInt[2]]

            @comb
            def go(self):
                self.q = C(N=self.a)
        """,
        "module parameters must be compile-time constants",
        16,
    ),
    (
        """
        class M(Module):
            q: Output[Bool] = 0

            @seq(speed=3)
            def go(self):
                self.q = 1
        """,
        "unknown @seq option 'speed'",
        5,
    ),
    (
        """
        class M(Module):
            q: Output[Bool] = 0

            @seq(clock="pix")
            def go(self):
                self.q = 1
        """,
        "'pix' is not a declared clock",
        5,
    ),
    (
        """
        class M(Module):
            q: Output[Bool] = 0

            @seq(edge="both")
            def go(self):
                self.q = 1
        """,
        'edge= is "rising" or "falling"',
        5,
    ),
    (
        """
        class M(Module):
            q: Output[Bool] = 0

            @seq("clk")
            def go(self):
                self.q = 1
        """,
        "@seq options are keywords",
        5,
    ),
    (
        """
        class X(Extern):
            Q: Output[Bool]

            @seq
            def model(self):
                self.Q = 1
        """,
        "extern models must declare their clock",
        6,
    ),
    (
        """
        class X(Extern):
            input: Input[Bool]
        """,
        "'input' is not a valid port name for an extern module",
        3,
    ),
    (
        """
        class M(Module):
            pad: InOut[Bool]
            en: Input[Bool]
            q: Output[Bool]

            @comb
            def go(self):
                self.q = tristate(1, self.en)
        """,
        "tristate() can only drive a whole InOut pad",
        None,
    ),
    (
        """
        class M(Module):
            pad: InOut[Bool]
            en: Input[Bool]

            @comb
            def go(self):
                if self.en:
                    self.pad = tristate(1, self.en)
                else:
                    self.pad = 0
        """,
        "tristate() can only drive a whole InOut pad",
        None,
    ),
    (
        """
        class Child(Module):
            pad: InOut[Bool]

            @comb
            def go(self):
                self.pad = 0

        class Top(Module):
            a: Input[Bool]
            q: Output[Bool]

            @comb
            def go(self):
                Child(pad=self.a)
                self.q = self.a
        """,
        "must be connected to an InOut[Bool] port",
        15,
    ),
    (
        """
        class Child(Module):
            pad: InOut[Bool]
            q: Output[Bool]

            @comb
            def go(self):
                self.q = self.pad

        class Top(Module):
            q: Output[Bool]

            @comb
            def go(self):
                self.q = Child()
        """,
        "missing inputs: pad",
        15,
    ),
    (
        """
        class Child(Module):
            pad: InOut[Bool]

            @comb
            def go(self):
                self.pad = 0

        class Top(Module):
            pad: InOut[Bool]

            @comb
            def go(self):
                Child(pad=self.pad)
                self.pad = 1
        """,
        "driven from more than one place",
        None,
    ),
    (
        """
        class Child(Module):
            q: Output[Bool] = 0

            @seq
            def go(self):
                self.q = 1

        class Top(Module):
            c: Input[UInt[2]]
            q: Output[Bool]

            @comb
            def go(self):
                self.q = Child(clk=self.c)
        """,
        "clock 'clk' of module 'Child' needs a 1-bit signal",
        15,
    ),
]


@pytest.mark.parametrize(("src", "fragment", "line"), FPGA_CASES)
def test_fpga_feature_errors(src, fragment, line):
    test_error_messages(src, fragment, line)


def test_extern_cannot_be_top():
    with pytest.raises(CompileError, match="is an Extern module and cannot be the top"):
        compile_snippet(
            """
            class X(Extern):
                A: Input[Bool]
            """,
            top="X",
        )
