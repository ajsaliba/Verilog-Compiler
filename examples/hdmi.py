"""HDMI / DVI output, 640x480 @ 60 Hz: TMDS encoding, serialisation, differential pins.

* `TmdsEncoder` is the DVI 1.0 8b/10b encoder (transition minimising + DC balancing
  with a running disparity), straight from the specification's flowchart.
* `TmdsSerializer` shifts each 10-bit symbol out least significant bit first in the
  bit-clock domain (10x the pixel clock): the design has two clock domains.
* `OBUFDS` and `BUFG` are AMD/Xilinx primitives declared as `Extern` modules with a
  Python simulation model, so the whole `Hdmi` core is verified in Icarus Verilog.
* `HdmiXilinx` adds the clocking: an `MMCME2_BASE` (a black-box extern) makes the
  25 MHz pixel clock and the 250 MHz bit clock from a 100 MHz oscillator.

On other FPGAs swap the externs for the local primitives (Lattice `EHXPLLL` /
`ODDRX1F`, Gowin `rPLL` / `ELVDS_OBUF`, Intel `altpll` / `ALTLVDS_TX`).

    py2verilog compile examples/hdmi.py -o hdmi.v           # externs left to Vivado
    py2verilog verify examples/hdmi.py --top Hdmi           # simulated with the models
"""

from py2verilog import (
    Bool,
    Clock,
    Extern,
    Input,
    Module,
    Output,
    Param,
    Reg,
    Reset,
    SInt,
    UInt,
    Wire,
    cat,
    comb,
    popcount,
    seq,
)

# Colour bars, 0xRRGGBB, 64 pixels each.
BARS = (
    0xFFFFFF, 0xFFFF00, 0x00FFFF, 0x00FF00, 0xFF00FF,
    0xFF0000, 0x0000FF, 0x000000, 0x808080, 0x404040,
)  # fmt: skip
# DVI control symbols for (c1, c0) = 00, 01, 10, 11.
CONTROL = (0b1101010100, 0b0010101011, 0b0101010100, 0b1010101011)
CLOCK_SYMBOL = 0b0000011111  # the clock channel: five ones, five zeros per pixel


class TmdsEncoder(Module):
    """One TMDS channel: 8-bit pixel data or 2 control bits -> a 10-bit symbol."""

    data: Input[UInt[8]]
    ctrl: Input[UInt[2]]  # (c1, c0); blue carries (vsync, hsync)
    de: Input[Bool]  # data enable: high inside the visible picture
    code: Output[UInt[10]] = 0
    disparity: Reg[SInt[6]] = 0  # ones minus zeros sent so far

    @seq
    def encode(self):
        d = self.data
        # Stage 1: transition-minimised 9-bit word (XOR or XNOR chain).
        n = popcount(d)
        use_xnor = n > 4 or (n == 4 and not d[0])
        qm: UInt[9] = 0
        qm[0] = d[0]
        for i in range(1, 8):
            qm[i] = qm[i - 1] ^ d[i] ^ use_xnor
        qm[8] = not use_xnor
        ones = popcount(qm[0:8])
        diff = SInt[6](ones) * 2 - 8  # ones minus zeros of this symbol
        # Stage 2: invert the word when that brings the line back towards DC balance.
        if not self.de:
            self.code = CONTROL[self.ctrl]
            self.disparity = 0
        elif self.disparity == 0 or ones == 4:
            if qm[8]:
                self.code = cat(0, 1, qm[0:8])
                self.disparity = self.disparity + diff
            else:
                self.code = cat(1, 0, ~qm[0:8])
                self.disparity = self.disparity - diff
        elif (self.disparity > 0 and ones > 4) or (self.disparity < 0 and ones < 4):
            self.code = cat(1, qm[8], ~qm[0:8])
            self.disparity = self.disparity + (2 if qm[8] else 0) - diff
        else:
            self.code = cat(0, qm[8], qm[0:8])
            self.disparity = self.disparity - (0 if qm[8] else 2) + diff


class TmdsSerializer(Module):
    """10:1 serialiser clocked by the bit clock; loads a new symbol every 10 bits."""

    word: Input[UInt[10]]  # from the pixel domain (a related clock, 10x slower)
    serial: Output[Bool]
    shift: Reg[UInt[10]] = 0
    count: Reg[UInt[4]] = 0

    @seq
    def run(self):
        if self.count == 9:
            self.count = 0
            self.shift = self.word
        else:
            self.count = self.count + 1
            self.shift = self.shift >> 1

    @comb
    def out(self):
        self.serial = self.shift[0]


class OBUFDS(Extern):
    """AMD/Xilinx differential output buffer."""

    IOSTANDARD: Param = "DEFAULT"
    I: Input[Bool]
    O: Output[Bool]
    OB: Output[Bool]

    @comb
    def model(self):
        self.O = self.I
        self.OB = not self.I


class BUFG(Extern):
    """AMD/Xilinx global clock buffer."""

    I: Input[Bool]
    O: Output[Bool]

    @comb
    def model(self):
        self.O = self.I


class MMCME2_BASE(Extern):
    """AMD/Xilinx 7-series clock manager (only the ports used here are declared)."""

    CLKIN1_PERIOD: Param = 10.0
    DIVCLK_DIVIDE: Param = 1
    CLKFBOUT_MULT_F: Param = 10.0
    CLKOUT0_DIVIDE_F: Param = 4.0
    CLKOUT1_DIVIDE: Param = 40
    CLKIN1: Input[Bool]
    CLKFBIN: Input[Bool]
    RST: Input[Bool]
    PWRDWN: Input[Bool]
    CLKOUT0: Output[Bool]
    CLKOUT1: Output[Bool]
    CLKFBOUT: Output[Bool]
    LOCKED: Output[Bool]


class VideoTiming(Module):
    """640x480 @ 60 Hz timing: position, active area and sync pulses (active low)."""

    hsync: Output[Bool]
    vsync: Output[Bool]
    active: Output[Bool]
    x: Output[UInt[10]]
    y: Output[UInt[10]]
    h: Reg[UInt[10]] = 0
    v: Reg[UInt[10]] = 0

    @seq
    def count(self):
        if self.h == 799:
            self.h = 0
            self.v = 0 if self.v == 524 else self.v + 1
        else:
            self.h = self.h + 1

    @comb
    def decode(self):
        self.hsync = not (656 <= self.h < 752)
        self.vsync = not (490 <= self.v < 492)
        self.active = self.h < 640 and self.v < 480
        self.x = self.h
        self.y = self.v


class Hdmi(Module):
    """Colour bars over DVI. Channel 0 = blue, 1 = green, 2 = red, 3 = the pixel clock."""

    clk_pixel: Clock  # 25 MHz (the first clock: the default for @seq and submodules)
    clk_tmds: Clock  # 250 MHz, in phase with clk_pixel
    rst: Reset
    tmds_p: Output[UInt[4]]
    tmds_n: Output[UInt[4]]

    @comb
    def video(self):
        hs, vs, active, x, _y = VideoTiming()
        colour = BARS[x >> 6]
        blue = TmdsEncoder(data=colour[0:8], ctrl=cat(vs, hs), de=active)
        green = TmdsEncoder(data=colour[8:16], ctrl=0, de=active)
        red = TmdsEncoder(data=colour[16:24], ctrl=0, de=active)
        b0 = TmdsSerializer(clk=self.clk_tmds, word=blue)
        b1 = TmdsSerializer(clk=self.clk_tmds, word=green)
        b2 = TmdsSerializer(clk=self.clk_tmds, word=red)
        b3 = TmdsSerializer(clk=self.clk_tmds, word=CLOCK_SYMBOL)
        p0, n0 = OBUFDS(I=b0, IOSTANDARD="TMDS_33")
        p1, n1 = OBUFDS(I=b1, IOSTANDARD="TMDS_33")
        p2, n2 = OBUFDS(I=b2, IOSTANDARD="TMDS_33")
        p3, n3 = OBUFDS(I=b3, IOSTANDARD="TMDS_33")
        self.tmds_p = cat(p3, p2, p1, p0)
        self.tmds_n = cat(n3, n2, n1, n0)


class HdmiXilinx(Module):
    """`Hdmi` with its clocks made by an MMCM from a 100 MHz board oscillator."""

    clk: Clock
    btn_rst: Input[Bool]
    tmds_p: Output[UInt[4]]
    tmds_n: Output[UInt[4]]
    feedback: Wire[Bool]
    fb_out: Wire[Bool]

    @comb
    def clocks(self):
        bit_clk, pix_clk, self.fb_out, locked = MMCME2_BASE(
            CLKIN1=self.clk, CLKFBIN=self.feedback, RST=self.btn_rst, PWRDWN=0,
            CLKFBOUT_MULT_F=10.0, CLKOUT0_DIVIDE_F=4.0, CLKOUT1_DIVIDE=40,
        )  # fmt: skip
        pixel = BUFG(I=pix_clk)
        tmds = BUFG(I=bit_clk)
        self.tmds_p, self.tmds_n = Hdmi(clk_pixel=pixel, clk_tmds=tmds, rst=not locked)

    @comb
    def loop(self):
        self.feedback = self.fb_out  # the MMCM's feedback path
