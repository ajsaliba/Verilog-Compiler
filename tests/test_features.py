"""Language features for real FPGA designs: tables (ROMs), memory contents, parameters,
extern (vendor) modules, several clocks, active-low resets, inout pads and pin files.

Each feature is checked three ways: the simulator against plain Python, the shape of
the Verilog, and (in test_iverilog.py, through the examples) Icarus Verilog.
"""

import pytest

from py2verilog.backend.verilog import emit_verilog
from py2verilog.cli import main
from py2verilog.errors import CompileError
from py2verilog.irdump import dump_design
from py2verilog.pins import board_pins, render_pins
from py2verilog.sim import Simulator
from py2verilog.verify import iverilog_available, verify

from conftest import compile_snippet, sim_of

# ------------------------------------------------------------------ tables


TABLES = """
SQUARES = tuple(i * i for i in range(10))
MSG = "HELLO"
GRID = ((1, 2, 3), (4, 5, 6))
NEG: Rom[SInt[8]] = (-3, 7, -128, 0)
BYTES = b"\\x01\\x80"
A, B = 3, (9, 8)


class Lut(Module):
    a: Input[UInt[4]]
    r: Input[UInt[1]]
    c: Input[UInt[2]]
    sq: Output[UInt[7]]
    ch: Output[UInt[7]]
    g: Output[UInt[3]]
    n: Output[SInt[8]]
    first: Output[UInt[8]]
    member: Output[Bool]
    total: Output[UInt[10]]
    lsb: Output[Bool]

    @comb
    def go(self):
        self.sq = SQUARES[self.a]
        self.ch = MSG[self.a]
        self.g = GRID[self.r][self.c]
        self.n = NEG[self.c]
        self.first = BYTES[0] + A + B[1]
        self.member = self.a in SQUARES
        t: UInt[10] = 0
        for v in SQUARES:
            t = t + v
        self.total = t + len(MSG) + ord("A") + len(GRID[1])
        self.lsb = SQUARES[self.a][0]
"""


def test_tables_simulate_like_python():
    s = sim_of(TABLES)
    for a in range(16):
        out = s(a=a, r=a & 1, c=a % 4)
        assert out["sq"] == (a * a if a < 10 else 0)  # outside the table: 0
        assert out["ch"] == (ord("HELLO"[a]) if a < 5 else 0)
        assert out["g"] == (((1, 2, 3), (4, 5, 6))[a & 1][a % 4] if a % 4 < 3 else 0)
        assert out["n"] == (-3, 7, -128, 0)[a % 4]
        assert out["member"] == int(a in (0, 1, 4, 9))
        assert out["lsb"] == ((a * a) & 1 if a < 10 else 0)
    assert out["first"] == 1 + 3 + 8
    assert out["total"] == sum(i * i for i in range(10)) + 5 + 65 + 3


def test_tables_become_rom_functions():
    v = compile_snippet(TABLES).verilog
    assert "// ROM SQUARES: 10 words of UInt[7] (0 outside the table)" in v
    assert "function [6:0] SQUARES;" in v and "4'd9: SQUARES = 7'd81;" in v
    assert "4'd0: SQUARES" not in v  # zero words come from `default`
    assert "function signed [7:0] NEG;" in v and "2'd0: NEG = -8'sd3;" in v
    assert "assign sq = SQUARES(a);" in v
    # A 5-entry table read with a 4-bit index is guarded; a 10-entry one needs no guard.
    assert "assign ch = (a < 4'd5) ? MSG(a[2:0]) : 7'd0;" in v
    assert "// ROM GRID: 2x3 words" in v


def test_table_in_seq_and_helper():
    s = sim_of(
        """
        T = (5, 6, 7, 8)

        def pick(i: UInt[2]) -> UInt[4]:
            return T[i]

        class R(Module):
            i: Input[UInt[2]]
            q: Output[UInt[4]] = 0

            @seq
            def run(self):
                self.q = pick(self.i)
        """
    )
    s.reset()
    for i in range(4):
        s.poke("i", i)
        s.step()
        assert s.peek("q") == 5 + i


def test_string_art_comprehension():
    s = sim_of(
        """
        ART = ("#..#", ".##.")
        ROWS = tuple(sum(1 << i for i in range(4) if row[i] == "#") for row in ART)

        @module
        def art(r: UInt[1]) -> UInt[4]:
            return ROWS[r]
        """
    )
    assert s(r=0)["out"] == 0b1001 and s(r=1)["out"] == 0b0110


def test_memory_initial_contents():
    src = """
        class Ram(Module):
            addr: Input[UInt[3]]
            we: Input[Bool]
            d: Input[UInt[8]]
            q: Output[UInt[8]]
            ram: Mem[UInt[8], 8] = "Hi"

            @seq
            def write(self):
                if self.we:
                    self.ram[self.addr] = self.d

            @comb
            def read(self):
                self.q = self.ram[self.addr]
        """
    s = sim_of(src)
    assert s(addr=0)["q"] == ord("H") and s(addr=1)["q"] == ord("i") and s(addr=2)["q"] == 0
    s.poke_many({"addr": 2, "we": 1, "d": 42})
    s.step()
    assert s.peek("q") == 42
    v = compile_snippet(src).verilog
    assert "initial begin" in v and "ram[0] = 8'd72; ram[1] = 8'd105; ram[2] = 8'd0;" in v
    assert "Ram" in dump_design(compile_snippet(src).design) and "init[8]" in dump_design(
        compile_snippet(src).design
    )


def test_popcount():
    s = sim_of(
        """
        @module
        def ones(x: UInt[10]) -> UInt[4]:
            return popcount(x)
        """
    )
    for x in (0, 1, 0x3FF, 0x155, 0x200):
        assert s(x=x)["out"] == bin(x).count("1")


# -------------------------------------------------------------- parameters


PARAMS = """
class Divider(Module):
    LIMIT: Param = 3
    HALF: Param = LIMIT // 2
    tick: Output[Bool]
    half: Output[Bool]
    count: Reg[UInt[clog2(LIMIT + 1)]] = 0

    @seq
    def run(self):
        self.count = 0 if self.count == self.LIMIT else self.count + 1

    @comb
    def out(self):
        self.tick = self.count == LIMIT
        self.half = self.count == self.HALF


class Top(Module):
    a: Output[Bool]
    b: Output[Bool]
    c: Output[Bool]

    @comb
    def go(self):
        self.a, _h = Divider()
        self.b, _h2 = Divider(LIMIT=5)
        self.c, _h3 = Divider(LIMIT=3)  # the default: shares the plain module
"""


def test_parameters_specialise_modules():
    r = compile_snippet(PARAMS)
    names = [m.name for m in r.design.modules]
    assert names == ["Divider", "Divider_LIMIT_5", "Top"]
    v = r.verilog
    assert "localparam [2:0] LIMIT = 3'd5;" in v and "localparam [1:0] LIMIT = 2'd3;" in v
    assert "localparam [1:0] HALF = 2'd2;" in v  # derived from the override
    assert "reg [2:0] count;" in v and "reg [1:0] count;" in v


def test_specialised_module_counts_to_its_limit():
    r = compile_snippet(PARAMS, top="Divider")
    assert r.design.top.name == "Divider"
    from py2verilog.compiler import compile_source

    from conftest import HEADER

    r = compile_source(HEADER + PARAMS, "p.py", top="Divider", params={"LIMIT": 6})
    s = Simulator(r.design)
    s.reset()
    ticks = []
    for _ in range(14):
        ticks.append(s.peek("tick"))
        s.step()
    assert ticks == [0, 0, 0, 0, 0, 0, 1] * 2


# ------------------------------------------------------------------ externs


EXTERN = """
class Obuf(Extern):
    IOSTANDARD: Param = "DEFAULT"
    I: Input[Bool]
    O: Output[Bool]
    OB: Output[Bool]

    @comb
    def model(self):
        self.O = self.I
        self.OB = not self.I


class Pll(Extern):
    MULT: Param = 10.0
    INIT: Param = UInt[16](0xBEEF)
    CLKIN: Input[Bool]
    CLKOUT: Output[Bool]


class Top(Module):
    a: Input[Bool]
    p: Output[Bool]
    n: Output[Bool]

    @comb
    def go(self):
        self.p, self.n = Obuf(I=self.a, IOSTANDARD="TMDS_33")


class WithPll(Module):
    clk: Clock
    fast: Output[Bool]

    @comb
    def go(self):
        self.fast = Pll(CLKIN=self.clk, MULT=12.5)
"""


def test_extern_emission_modes():
    r = compile_snippet(EXTERN)
    v = r.verilog
    assert "module Obuf" not in v and "module Pll" not in v
    assert "// Extern modules, provided by the vendor library or your own IP: Obuf, Pll." in v
    assert 'Obuf #(.IOSTANDARD("TMDS_33")) u_Obuf (' in v
    assert "Pll #(.MULT(12.5)) u_Pll (" in v
    stub = emit_verilog(r.design, externs="stub")
    assert "(* blackbox *)" in stub and "module Obuf #(" in stub
    assert 'parameter IOSTANDARD = "DEFAULT"' in stub and "parameter INIT = 16'hbeef" in stub
    assert "/* verilator lint_off UNDRIVEN */" in stub
    model = emit_verilog(r.design, externs="model")
    assert "// Simulation model of an extern module (not for synthesis)." in model
    assert "assign OB = !I;" in model
    assert "(* blackbox *)" in model  # Pll has no model: still a stub
    assert r.design.top.name == "WithPll"  # externs are never the top


def test_extern_model_simulates_and_blackbox_is_skipped():
    r = compile_snippet(EXTERN)
    s = Simulator(r.design, "Top")
    assert s(a=1) == {"p": 1, "n": 0}
    assert s(a=0) == {"p": 0, "n": 1}
    res = verify(r.design, r.verilog, "WithPll")
    assert res.skipped and "Pll" in res.skipped
    assert verify(r.design, r.verilog, "Pll").skipped


@pytest.mark.skipif(not iverilog_available(), reason="Icarus Verilog not installed")
def test_extern_model_verifies_in_icarus():
    r = compile_snippet(EXTERN)
    res = verify(r.design, r.verilog, "Top", cycles=50)
    assert res.ok and not res.skipped, res.log


# ----------------------------------------------------------- clocks & resets


CLOCKS = """
class Domains(Module):
    clk: Clock
    pix_clk: Clock
    rst_n: AsyncResetN
    d: Input[UInt[4]]
    fast: Output[UInt[4]] = 0
    pix: Output[UInt[4]] = 0
    fall: Output[UInt[4]] = 0

    @seq
    def a(self):
        self.fast = self.d

    @seq(clock="pix_clk")
    def b(self):
        self.pix = self.fast

    @seq(edge="falling")
    def c(self):
        self.fall = self.fall + 1


class Child(Module):
    rst: Reset
    q: Output[UInt[4]] = 0

    @seq
    def run(self):
        self.q = self.q + 1


class Parent(Module):
    rst_n: ResetN
    q: Output[UInt[4]]

    @comb
    def go(self):
        self.q = Child()
"""


def test_several_clocks_falling_edge_and_active_low_reset():
    v = compile_snippet(CLOCKS).verilog
    assert "always @(posedge clk or negedge rst_n) begin" in v
    assert "always @(posedge pix_clk or negedge rst_n) begin" in v
    assert "always @(negedge clk or negedge rst_n) begin" in v
    assert "if (!rst_n) begin" in v
    s = sim_of(CLOCKS, "Domains")
    s.reset()
    s.poke("d", 5)
    s.step()  # rising edge of clk: fast <- 5; falling edge: fall += 1
    assert (s.peek("fast"), s.peek("pix"), s.peek("fall")) == (5, 0, 1)
    s.step(clock="pix_clk")
    assert s.peek("pix") == 5
    s.poke("rst_n", 0)  # asynchronous: takes effect without a clock edge
    assert (s.peek("fast"), s.peek("pix"), s.peek("fall")) == (0, 0, 0)


def test_reset_polarity_is_adapted_for_submodules():
    v = compile_snippet(CLOCKS, "Parent").verilog
    assert "assign u_Child_rst = !rst_n;" in v or ".rst(!rst_n)" in v
    s = sim_of(CLOCKS, "Parent")
    s.reset()
    s.step(3)
    assert s.peek("q") == 3


def test_clock_passed_by_keyword():
    v = compile_snippet(
        """
        class Reg1(Module):
            d: Input[Bool]
            q: Output[Bool] = 0

            @seq
            def run(self):
                self.q = self.d

        class Top(Module):
            clk: Clock
            clk2: Clock
            d: Input[Bool]
            q: Output[Bool]

            @comb
            def go(self):
                self.q = Reg1(clk=self.clk2, d=self.d)
        """
    ).verilog
    assert ".clk(clk2)" in v


# ---------------------------------------------------------------- inout pads


PADS = """
class Pad(Module):
    sda: InOut[Bool]
    bus: InOut[UInt[4]]
    drive: Input[Bool]
    val: Input[UInt[4]]
    seen: Output[UInt[4]]
    sda_in: Output[Bool]

    @comb
    def pads(self):
        self.bus = tristate(self.val, self.drive)
        self.sda = tristate(0, self.drive)
        self.seen = self.bus
        self.sda_in = self.sda


class Top(Module):
    sda: InOut[Bool]
    bus: InOut[UInt[4]]
    en: Input[Bool]
    v: Input[UInt[4]]
    seen: Output[UInt[4]]

    @comb
    def go(self):
        self.seen, _s = Pad(sda=self.sda, bus=self.bus, drive=self.en, val=self.v)
"""


def test_tristate_codegen():
    v = compile_snippet(PADS).verilog
    assert "inout  wire sda," in v and "inout  wire [3:0] bus" in v
    assert "assign bus = drive ? val : 4'bz;" in v
    assert "assign sda = drive ? 1'b0 : 1'bz;" in v
    assert ".sda(sda)," in v and ".bus(bus)" in v


@pytest.mark.parametrize("top", ["Pad", "Top"])
def test_pads_resolve_like_open_drain(top):
    s = sim_of(PADS, top)
    names = {"Pad": ("drive", "val"), "Top": ("en", "v")}[top]
    s.poke_many({"bus": 0b1010, names[0]: 0, names[1]: 0b0110})
    assert s.peek("bus") == 0b1010 and s.peek("seen") == 0b1010  # released: outside value
    s.poke(names[0], 1)
    assert s.peek("bus") == 0b0110 and s.peek("seen") == 0b0110  # driven
    assert s.outputs()["sda"] == 0


def test_pin_files():
    src = """
        class Top(Module):
            clk: Clock
            led: Output[UInt[2]] = 0
            btn: Input[Bool]
            sda: InOut[Bool]

            @seq
            def run(self):
                self.led = cat(self.btn, self.sda)

        PINS = {
            "clk": pin("E3", clock_mhz=100),
            "led": pin(["H17", "K15"], io="LVCMOS18", drive=8),
            "btn": "N17",
            "sda": pin("C14", pull="up"),
        }
        PINS_IO = "LVCMOS33"
        """
    r = compile_snippet(src)
    assert r.program is not None
    pins = board_pins(r.program, r.design.top)
    xdc = render_pins(pins, "xdc", r.design.top)
    assert "set_property -dict { PACKAGE_PIN E3 IOSTANDARD LVCMOS33 } [get_ports {clk}]" in xdc
    assert "create_clock -period 10.000 -name clk [get_ports {clk}]" in xdc
    assert "PACKAGE_PIN K15 IOSTANDARD LVCMOS18 } [get_ports {led[1]}]" in xdc
    assert "set_property DRIVE 8 [get_ports {led[0]}]" in xdc
    assert "set_property PULLTYPE PULLUP [get_ports {sda}]" in xdc
    assert "Ports without a pin: rst" in xdc
    pcf = render_pins(pins, "pcf", r.design.top)
    assert "set_io clk E3" in pcf and "set_frequency clk 100" in pcf
    assert "set_io -pullup yes sda C14" in pcf and "set_io led[1] K15" in pcf
    lpf = render_pins(pins, "lpf", r.design.top)
    assert 'LOCATE COMP "led[0]" SITE "H17";' in lpf and 'FREQUENCY PORT "clk" 100 MHZ;' in lpf
    assert 'IOBUF PORT "sda" IO_TYPE=LVCMOS33 PULLMODE=UP;' in lpf
    cst = render_pins(pins, "cst", r.design.top)
    assert 'IO_LOC "btn" N17;' in cst and 'IO_PORT "sda" IO_TYPE=LVCMOS33 PULL_MODE=UP;' in cst
    qsf = render_pins(pins, "qsf", r.design.top)
    assert "set_location_assignment PIN_E3 -to clk" in qsf
    assert 'set_instance_assignment -name IO_STANDARD "LVCMOS18" -to led[0]' in qsf
    sdc = render_pins(pins, "sdc", r.design.top)
    assert "create_clock -name clk -period 10.000 [get_ports {clk}]" in sdc


@pytest.mark.parametrize(
    ("pins", "fragment"),
    [
        ('{"nope": "A1"}', "has no port 'nope'"),
        ('{"led": "A1"}', "2 bit(s) wide but 1 pin(s)"),
        ('{"led": pin(["A1", "A1"])}', "pin A1 is used by both"),
        ('{"btn": pin("A1", pull="sideways")}', "pull= is one of"),
        ('{"btn": pin("A1", color=1)}', "unknown pin() option"),
        ('{"led": pin(["A1", "A2"], clock_mhz=10)}', "clock_mhz= applies to 1-bit"),
        ('{"btn": 5}', "a pin location is a string"),
    ],
)
def test_pin_errors(pins, fragment):
    r = compile_snippet(
        f"""
        class Top(Module):
            btn: Input[Bool]
            led: Output[UInt[2]]

            @comb
            def go(self):
                self.led = cat(self.btn, self.btn)

        PINS = {pins}
        """
    )
    assert r.program is not None
    with pytest.raises(CompileError, match=fragment.replace("(", r"\(").replace(")", r"\)")):
        board_pins(r.program, r.design.top)


def test_no_pins_table():
    r = compile_snippet("@module\ndef f(a: UInt[2]) -> UInt[2]:\n    return a\n")
    assert r.program is not None
    with pytest.raises(CompileError, match="no PINS table"):
        board_pins(r.program, r.design.top)


# ---------------------------------------------------------------------- CLI


def test_cli_pins_param_and_externs(tmp_path, capsys):
    src = tmp_path / "design.py"
    src.write_text(
        "from py2verilog import *\n" + PARAMS + EXTERN.replace("class Top(", "class Top2(")
        + '\nPINS = {"a": pin("A1")}\n',
        encoding="utf-8",
    )  # fmt: skip
    assert main(["compile", str(src), "--top", "Divider", "-P", "LIMIT=9"]) == 0
    assert "module Divider_LIMIT_9 (" in capsys.readouterr().out
    assert main(["compile", str(src), "--externs", "stub"]) == 0
    assert "(* blackbox *)" in capsys.readouterr().out
    out = tmp_path / "top.xdc"
    assert main(["pins", str(src), "--top", "Top", "-o", str(out)]) == 0
    assert "PACKAGE_PIN A1" in out.read_text()
    assert main(["pins", str(src), "--top", "Top"]) == 2  # no format and no -o suffix
    assert main(["compile", str(src), "-P", "LIMIT=9"]) == 1  # --param needs --top
    assert "--param needs --top" in capsys.readouterr().err
    assert main(["compile", str(src), "--top", "Divider", "-P", "LIMIT"]) == 1


def test_renamed_port_warns():
    r = compile_snippet(
        """
        @module
        def f(reg: UInt[2]) -> UInt[2]:
            return reg
        """
    )
    assert "input  wire [1:0] reg_" in r.verilog
    assert any("port 'reg' is called 'reg_'" in w.message for w in r.warnings)
