"""The shape of the generated Verilog: how Python constructs map to Verilog constructs."""

from py2verilog.backend.verilog import literal
from py2verilog.hwtypes import HWType

from conftest import compile_snippet


def v(src: str, top: str | None = None) -> str:
    return compile_snippet(src, top).verilog


def test_function_module_ports_and_assign():
    out = v(
        """
        @module
        def add(a: UInt[8], b: UInt[8]) -> UInt[9]:
            return a + b
        """
    )
    assert "module add (" in out
    assert "input  wire [7:0] a," in out
    assert "output wire [8:0] out" in out
    assert "assign out = a + b;" in out
    assert "`default_nettype none" in out


def test_named_outputs_and_tuple_return():
    out = v(
        """
        @module
        def split(x: UInt[8]) -> {"hi": UInt[4], "lo": UInt[4]}:
            return x[4:8], x[0:4]
        """
    )
    assert "assign hi = x[7:4];" in out
    assert "assign lo = x[3:0];" in out


def test_if_becomes_always_block_with_else_if():
    out = v(
        """
        @module
        def pick(a: UInt[4], b: UInt[4], s: UInt[2]) -> UInt[4]:
            if s == 0:
                return a
            elif s == 1:
                return b
            return 0
        """
    )
    assert "always @(*) begin" in out
    assert "end else if (s == 2'd1) begin" in out
    assert "output reg [3:0] out" in out


def test_match_becomes_case_with_enum_localparams():
    out = v(
        """
        class Mode(IntEnum):
            IDLE = 0
            RUN = 1
            STOP = 2

        @module
        def decode(m: Mode) -> bool:
            match m:
                case Mode.RUN | Mode.STOP:
                    return True
                case _:
                    return False
        """
    )
    assert "localparam [1:0] Mode_RUN = 2'd1;" in out
    assert "case (m)" in out
    assert "Mode_RUN, Mode_STOP: begin" in out
    assert "default: begin" in out


def test_global_constants_in_widths_and_expressions():
    out = v(
        """
        WIDTH = 12
        LIMIT = 1000

        @module
        def check(x: UInt[WIDTH]) -> bool:
            return x > LIMIT
        """
    )
    assert "input  wire [11:0] x" in out
    assert "localparam [9:0] LIMIT = 10'd1000;" in out
    assert "x > LIMIT" in out


def test_sequential_class_sync_reset():
    out = v(
        """
        class R(Module):
            d: Input[UInt[8]]
            q: Output[UInt[8]]
            r: Reg[UInt[8]] = 7

            @seq
            def tick(self):
                self.r = self.d

            @comb
            def drive(self):
                self.q = self.r
        """
    )
    assert "input  wire clk," in out
    assert "input  wire rst," in out
    assert "always @(posedge clk) begin" in out
    assert "r <= 8'd7;" in out
    assert "r <= d;" in out
    assert "assign q = r;" in out


def test_async_reset_and_explicit_clock_name():
    out = v(
        """
        class R(Module):
            clock: Clock
            areset: AsyncReset
            q: Output[Bool] = 1

            @seq
            def tick(self):
                self.q = not self.q
        """
    )
    assert "always @(posedge clock or posedge areset) begin" in out
    assert "output reg q" in out


def test_helper_function_emitted_once_per_module():
    out = v(
        """
        def sat(x: UInt[9]) -> UInt[8]:
            return 255 if x > 255 else x

        @module
        def add_sat(a: UInt[8], b: UInt[8]) -> UInt[8]:
            return sat(a + b)
        """
    )
    assert out.count("function [7:0] sat;") == 1
    assert "input [8:0] x;" in out
    assert "sat(" in out


def test_submodule_instantiation_direct_connections():
    out = v(
        """
        @module
        def inv(a: bool) -> bool:
            return not a

        @module
        def top(x: UInt[2]) -> bool:
            return inv(x[1])
        """
    )
    assert "inv u_inv (" in out
    assert ".a(x[1])," in out
    assert ".out(out)" in out


def test_sequential_submodule_gets_parent_clock():
    out = v(
        """
        class T(Module):
            t: Input[Bool]
            q: Output[Bool] = 0

            @seq
            def tick(self):
                if self.t:
                    self.q = not self.q

        @module
        def wrap(en: bool) -> bool:
            return T(t=en)
        """,
        top="wrap",
    )
    assert "module wrap (" in out
    assert "input  wire clk," in out
    assert ".clk(clk)," in out
    assert ".rst(rst)," in out


def test_comb_defaults_prevent_latches():
    out = v(
        """
        @module
        def f(a: UInt[8], s: bool) -> UInt[8]:
            x = a
            if s:
                x = a + 1
            return x
        """
    )
    # The incoming value is copied first, so `x` is assigned on every path.
    assert "x = a;" in out
    assert "x = a + 9'd1;" in out  # literals are sized to their context


def test_verilog_keywords_are_escaped():
    out = v(
        """
        @module
        def f(reg: UInt[2], wire: UInt[2]) -> UInt[3]:
            begin = reg + wire
            return begin
        """
    )
    assert "reg_" in out and "wire_" in out
    assert "assign out = reg_ + wire_;" in out


def test_line_comments():
    from py2verilog.compiler import compile_source

    out = compile_source(
        "from py2verilog import *\n@module\ndef f(a: UInt[2]) -> UInt[2]:\n    return ~a\n",
        "lc.py",
        line_comments=True,
    ).verilog
    assert "// lc.py:4" in out


def test_literals():
    assert literal(5, HWType(4)) == "4'd5"
    assert literal(1, HWType(1)) == "1'b1"
    assert literal(-5, HWType(4, True)) == "-4'sd5"
    assert literal(-8, HWType(4, True)) == "4'sh8"
    assert literal(2**40, HWType(41)) == "41'h10000000000"


def test_static_if_is_elaborated():
    out = v(
        """
        FAST = 1

        @module
        def f(a: UInt[8]) -> UInt[8]:
            if FAST:
                return a << 1
            return a
        """
    )
    assert "always" not in out
    assert "assign out = a << 1'b1;" in out or "a << 1'b1" in out


def test_warnings_are_collected():
    result = compile_snippet(
        """
        @module
        def f(a: SInt[8], b: SInt[8]) -> SInt[9]:
            return a // b
        """
    )
    assert any("round toward zero" in w.message for w in result.warnings)
