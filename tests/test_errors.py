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
