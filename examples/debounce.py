"""Push buttons: synchronise, debounce and turn presses into one-cycle pulses.

Mechanical contacts bounce for a few milliseconds. `Debouncer` first passes the
button through a two-flop synchroniser (it is asynchronous to the clock), then only
accepts a new level once it has been stable for `STABLE` cycles, and reports the
changes as `pressed` / `released` pulses. `ButtonCounter` instantiates one per
button in a loop (the loop is unrolled at compile time).

    py2verilog compile examples/debounce.py -o buttons.v
    py2verilog pins examples/debounce.py -o basys3.xdc
"""

from py2verilog import (
    Bool,
    Input,
    Module,
    Output,
    Param,
    Reg,
    UInt,
    Wire,
    cat,
    clog2,
    comb,
    pin,
    seq,
)


class Debouncer(Module):
    STABLE: Param = 1_000_000  # 10 ms at 100 MHz

    button: Input[Bool]
    level: Output[Bool] = 0  # the debounced level
    pressed: Output[Bool] = 0  # one cycle when the level goes high
    released: Output[Bool] = 0  # one cycle when it goes low

    sync: Reg[UInt[2]] = 0
    count: Reg[UInt[clog2(STABLE + 1)]] = 0

    @seq
    def run(self):
        self.sync = cat(self.sync[0], self.button)
        self.pressed = 0
        self.released = 0
        if self.sync[1] == self.level:
            self.count = 0
        elif self.count == self.STABLE - 1:
            self.count = 0
            self.level = self.sync[1]
            self.pressed = self.sync[1]
            self.released = not self.sync[1]
        else:
            self.count = self.count + 1


class ButtonCounter(Module):
    """Up / down buttons change a counter shown on the LEDs; left clears, right sets."""

    STABLE: Param = 1_000_000

    btn: Input[UInt[4]]  # up, down, left, right
    led: Output[UInt[8]] = 0
    press: Wire[UInt[4]]

    @comb
    def buttons(self):
        p: UInt[4] = 0
        for i in range(4):
            _level, p[i], _released = Debouncer(STABLE=self.STABLE, button=self.btn[i])
        self.press = p

    @seq
    def count(self):
        if self.press[0]:
            self.led = self.led + 1
        elif self.press[1]:
            self.led = self.led - 1
        elif self.press[2]:
            self.led = 0
        elif self.press[3]:
            self.led = 0xFF


PINS = {
    "clk": pin("W5", clock_mhz=100),
    "rst": pin("U18"),  # centre button
    "btn": pin(["T18", "U17", "W19", "T17"]),  # up, down, left, right
    "led": pin(["U16", "E19", "U19", "V19", "W18", "U15", "U14", "V14"]),
}
PINS_IO = "LVCMOS33"
