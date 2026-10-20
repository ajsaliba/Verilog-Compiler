"""Four-digit 7-segment display: digit multiplexing, a segment ROM and binary-to-BCD.

The Basys 3 display has common anodes: a digit lights when its anode line is low
and a segment when its cathode line is low. `SevenSegment` shows one digit at a
time, fast enough (1 kHz per digit) that all four appear lit. `bcd4` converts a
binary number to four decimal digits with the double-dabble algorithm - a helper
function becomes a Verilog `function` whose loops are unrolled.

    py2verilog compile examples/seven_segment.py -o display.v
    py2verilog pins examples/seven_segment.py -o basys3.xdc
"""

from py2verilog import Bool, Input, Module, Output, Param, Reg, UInt, cat, clog2, comb, pin, seq

# Segments g..a (bit 0 = a) lit for each hexadecimal digit.
SEGMENTS = (
    0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07,
    0x7F, 0x6F, 0x77, 0x7C, 0x39, 0x5E, 0x79, 0x71,
)  # fmt: skip


def bcd4(value: UInt[14]) -> UInt[16]:
    """0..9999 in binary -> four BCD digits (shift-and-add-3, one input bit at a time)."""
    bcd: UInt[16] = 0
    for i in reversed(range(14)):
        for d in range(4):
            if bcd[4 * d : 4 * d + 4] >= 5:
                bcd[4 * d : 4 * d + 4] = bcd[4 * d : 4 * d + 4] + 3
        bcd = cat(bcd[0:15], value[i])
    return bcd


class SevenSegment(Module):
    """Shows four 4-bit digits (rightmost = bits 3..0) and their decimal points."""

    REFRESH_DIV: Param = 100_000  # clock cycles per digit (1 kHz at 100 MHz)

    digits: Input[UInt[16]]
    dots: Input[UInt[4]]
    seg: Output[UInt[7]] = 0x7F  # cathodes a..g, active low
    dp: Output[Bool] = 1
    an: Output[UInt[4]] = 0xF  # anodes, active low

    counter: Reg[UInt[clog2(REFRESH_DIV)]] = 0
    which: Reg[UInt[2]] = 0

    @seq
    def scan(self):
        if self.counter == self.REFRESH_DIV - 1:
            self.counter = 0
            self.which = self.which + 1
        else:
            self.counter = self.counter + 1
        digit = (self.digits >> (self.which << 2))[0:4]
        self.seg = ~SEGMENTS[digit]
        self.dp = not self.dots[self.which]
        self.an = ~UInt[4](1 << self.which)


class DecimalCounter(Module):
    """Counts up ten times a second and shows the count in decimal (0000-9999)."""

    TICK_DIV: Param = 10_000_000  # 10 Hz at 100 MHz
    REFRESH_DIV: Param = 100_000

    pause: Input[Bool]
    seg: Output[UInt[7]]
    dp: Output[Bool]
    an: Output[UInt[4]]

    prescale: Reg[UInt[clog2(TICK_DIV)]] = 0
    count: Reg[UInt[14]] = 0

    @seq
    def tick(self):
        if self.prescale == self.TICK_DIV - 1:
            self.prescale = 0
            if not self.pause:
                self.count = 0 if self.count == 9999 else self.count + 1
        else:
            self.prescale = self.prescale + 1

    @comb
    def show(self):
        self.seg, self.dp, self.an = SevenSegment(
            REFRESH_DIV=self.REFRESH_DIV, digits=bcd4(self.count), dots=0b0100
        )


PINS = {
    "clk": pin("W5", clock_mhz=100),
    "rst": pin("U18"),
    "pause": pin("R2"),  # switch 15
    "seg": pin(["W7", "W6", "U8", "V8", "U5", "V5", "U7"]),  # CA..CG
    "dp": pin("V7"),
    "an": pin(["U2", "U4", "V4", "W4"]),
}
PINS_IO = "LVCMOS33"
