"""Rotary (quadrature) encoder: direction and position from the two phase signals.

Turning the knob makes the A and B contacts produce two square waves 90 degrees
apart. Every change of (A, B) is a step forwards or backwards; `STEP` is a signed
lookup table indexed by the previous and the current (A, B), with 0 for "no change"
and for impossible jumps (contact bounce). Most knobs have four steps per detent.

    py2verilog compile examples/rotary_encoder.py -o encoder.v
    py2verilog pins examples/rotary_encoder.py -o basys3.xdc    # Pmod ENC on JA
"""

from py2verilog import Bool, Input, Module, Output, Reg, Rom, SInt, UInt, cat, comb, pin, seq

# STEP[(old_a, old_b, a, b)]: +1 clockwise, -1 counter-clockwise.
STEP: Rom[SInt[2]] = (0, -1, 1, 0, 1, 0, 0, -1, -1, 0, 0, 1, 0, 1, -1, 0)


class QuadratureDecoder(Module):
    a: Input[Bool]
    b: Input[Bool]
    position: Output[SInt[16]] = 0  # steps since reset (4 per detent on most knobs)
    step: Output[Bool] = 0  # one cycle per step ...
    clockwise: Output[Bool] = 0  # ... in this direction

    sync: Reg[UInt[4]] = 0  # two synchroniser stages for (a, b)
    last: Reg[UInt[2]] = 0

    @seq
    def run(self):
        self.sync = cat(self.sync[0:2], self.a, self.b)
        now = self.sync[2:4]
        delta = STEP[cat(self.last, now)]
        self.last = now
        self.position = self.position + delta
        self.step = delta != 0
        self.clockwise = delta > 0


class KnobLeds(Module):
    """A knob moves a lit LED along the row of 16 LEDs (one detent per LED)."""

    enc_a: Input[Bool]
    enc_b: Input[Bool]
    led: Output[UInt[16]]

    @comb
    def show(self):
        position, _step, _cw = QuadratureDecoder(a=self.enc_a, b=self.enc_b)
        detent = position[2:6]  # position // 4, modulo 16
        self.led = UInt[16](1 << detent)


# fmt: off
PINS = {
    "clk": pin("W5", clock_mhz=100),
    "rst": pin("U18"),
    "enc_a": pin("J1"),  # Pmod JA 1
    "enc_b": pin("L2"),  # Pmod JA 2
    "led": pin([
        "U16", "E19", "U19", "V19", "W18", "U15", "U14", "V14",
        "V13", "V3", "W3", "U3", "P3", "N3", "P1", "L1",
    ]),
}
# fmt: on
PINS_IO = "LVCMOS33"
