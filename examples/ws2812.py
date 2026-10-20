"""WS2812B ("NeoPixel") LED strip driver with a scrolling rainbow.

Each LED takes 24 bits, green-red-blue, most significant bit first, on a single
wire: a 1.25 us bit period that starts high for 0.4 us (a 0) or 0.8 us (a 1).
Holding the line low for more than 50 us latches the colours. `Ws2812` asks for the
colour of each LED by index (`index` -> `colour`), so the pixels can come from a
memory, a ROM or, as here, a function of the index and the frame number.

    py2verilog compile examples/ws2812.py -o ws2812.v
    py2verilog pins examples/ws2812.py -o basys3.xdc    # strip data on Pmod JC 1
"""

from enum import IntEnum

from py2verilog import Bool, Input, Module, Output, Param, Reg, UInt, Wire, clog2, comb, pin, seq

# Colour wheel: red -> green -> blue -> red, as GRB words (computed at compile time).
WHEEL = tuple(
    ((3 * p) << 16 | (255 - 3 * p) << 8)
    if p < 85
    else ((255 - 3 * (p - 85)) << 16 | 3 * (p - 85))
    if p < 170
    else ((3 * (p - 170)) << 8 | (255 - 3 * (p - 170)))
    for p in range(256)
)


class StripState(IntEnum):
    LATCH = 0  # line low: the strip shows the colours just sent
    LOAD = 1  # fetch the next LED's colour
    HIGH = 2
    LOW = 3


class Ws2812(Module):
    CLK_HZ: Param = 100_000_000
    LEDS: Param = 60
    T0H: Param = max(1, CLK_HZ * 4 // 10_000_000)  # 0.40 us
    T1H: Param = max(2, CLK_HZ * 8 // 10_000_000)  # 0.80 us
    T_BIT: Param = max(3, CLK_HZ * 125 // 100_000_000)  # 1.25 us
    T_LATCH: Param = max(1, CLK_HZ // 12_500)  # 80 us

    colour: Input[UInt[24]]  # GRB of LED `index`
    index: Output[UInt[clog2(LEDS)]]
    frame_done: Output[Bool]  # one cycle after each complete update
    dout: Output[Bool] = 0

    state: Reg[StripState] = StripState.LATCH
    timer: Reg[UInt[clog2(T_LATCH + 1)]] = 0
    led: Reg[UInt[clog2(LEDS)]] = 0
    bitpos: Reg[UInt[5]] = 0
    shift: Reg[UInt[24]] = 0
    done: Reg[Bool] = 0

    @seq
    def run(self):
        self.done = 0
        if self.timer != 0:
            self.timer = self.timer - 1
        else:
            match self.state:
                case StripState.LATCH:
                    self.led = 0
                    self.state = StripState.LOAD
                case StripState.LOAD:
                    self.shift = self.colour
                    self.bitpos = 23
                    self.dout = 1
                    self.state = StripState.HIGH
                    self.timer = (self.T1H if self.colour[23] else self.T0H) - 1
                case StripState.HIGH:
                    self.dout = 0
                    self.state = StripState.LOW
                    one = self.shift[23]
                    self.timer = self.T_BIT - (self.T1H if one else self.T0H) - 1
                case StripState.LOW:
                    if self.bitpos == 0:
                        if self.led == self.LEDS - 1:
                            self.state = StripState.LATCH
                            self.timer = self.T_LATCH - 1
                            self.done = 1
                        else:
                            self.led = self.led + 1
                            self.state = StripState.LOAD
                    else:
                        self.bitpos = self.bitpos - 1
                        self.shift = self.shift << 1
                        self.dout = 1
                        self.state = StripState.HIGH
                        self.timer = (self.T1H if self.shift[22] else self.T0H) - 1

    @comb
    def outputs(self):
        self.index = self.led
        self.frame_done = self.done


class Rainbow(Module):
    """A rainbow that scrolls along the strip by one hue step per frame."""

    LEDS: Param = 60

    dout: Output[Bool]
    offset: Reg[UInt[8]] = 0
    index: Wire[UInt[clog2(LEDS)]]
    done: Wire[Bool]
    colour: Wire[UInt[24]]

    @comb
    def strip(self):
        self.index, self.done, self.dout = Ws2812(LEDS=self.LEDS, colour=self.colour)

    @comb
    def pixels(self):  # the driver asks for LED `index`; answer with its colour
        self.colour = WHEEL[UInt[8](self.index * 4 + self.offset)]

    @seq
    def animate(self):
        if self.done:
            self.offset = self.offset + 1


PINS = {
    "clk": pin("W5", clock_mhz=100),
    "rst": pin("U18"),
    "dout": pin("K17"),  # Pmod JC 1 (use a 3.3 V -> 5 V level shifter for long strips)
}
PINS_IO = "LVCMOS33"
