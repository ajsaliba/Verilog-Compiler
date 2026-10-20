"""PS/2 keyboard: frame receiver, make/break decoding and a scan code -> ASCII ROM.

The keyboard clocks 11-bit frames (start 0, eight data bits LSB first, odd parity,
stop 1) at 10-17 kHz; data is valid on the falling edge of the PS/2 clock. Releasing
a key sends 0xF0 then the key's code. `SCAN_TO_ASCII` is built from a list of
(scan code, character) pairs by a comprehension at compile time.

    py2verilog compile examples/ps2_keyboard.py -o ps2.v
    py2verilog pins examples/ps2_keyboard.py -o basys3.xdc    # the USB-HID PS/2 port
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
    popcount,
    seq,
)

KEYS = (
    (0x1C, "A"), (0x32, "B"), (0x21, "C"), (0x23, "D"), (0x24, "E"), (0x2B, "F"),
    (0x34, "G"), (0x33, "H"), (0x43, "I"), (0x3B, "J"), (0x42, "K"), (0x4B, "L"),
    (0x3A, "M"), (0x31, "N"), (0x44, "O"), (0x4D, "P"), (0x15, "Q"), (0x2D, "R"),
    (0x1B, "S"), (0x2C, "T"), (0x3C, "U"), (0x2A, "V"), (0x1D, "W"), (0x22, "X"),
    (0x35, "Y"), (0x1A, "Z"), (0x45, "0"), (0x16, "1"), (0x1E, "2"), (0x26, "3"),
    (0x25, "4"), (0x2E, "5"), (0x36, "6"), (0x3D, "7"), (0x3E, "8"), (0x46, "9"),
    (0x29, " "), (0x5A, "\r"), (0x66, "\b"), (0x0D, "\t"), (0x41, ","), (0x49, "."),
    (0x4A, "/"), (0x4E, "-"), (0x55, "="), (0x4C, ";"), (0x52, "'"),
)  # fmt: skip
SCAN_TO_ASCII = tuple(sum(ord(ch) for code, ch in KEYS if code == c) for c in range(128))


class Ps2Receiver(Module):
    """One byte per frame; `error` flags a bad start, stop or parity bit."""

    TIMEOUT: Param = 10_000  # 100 us at 100 MHz: drop a half-received frame

    ps2_clk: Input[Bool]
    ps2_data: Input[Bool]
    code: Output[UInt[8]] = 0
    valid: Output[Bool] = 0
    error: Output[Bool] = 0

    clk_sync: Reg[UInt[3]] = 0b111
    data_sync: Reg[UInt[2]] = 0b11
    frame: Reg[UInt[10]] = 0
    count: Reg[UInt[4]] = 0
    idle: Reg[UInt[clog2(TIMEOUT + 1)]] = 0

    @seq
    def run(self):
        self.clk_sync = cat(self.clk_sync[0:2], self.ps2_clk)
        self.data_sync = cat(self.data_sync[0], self.ps2_data)
        level = self.data_sync[1]
        falling = self.clk_sync[2] and not self.clk_sync[1]
        self.valid = 0
        self.error = 0
        if falling:
            self.idle = 0
            if self.count == 10:  # the stop bit: the frame is complete
                self.count = 0
                start_ok = self.frame[0] == 0
                parity_ok = (popcount(self.frame[1:10]) & 1) == 1
                if start_ok and parity_ok and level:
                    self.code = self.frame[1:9]
                    self.valid = 1
                else:
                    self.error = 1
            else:
                self.frame = cat(level, self.frame[1:10])  # LSB first
                self.count = self.count + 1
        elif self.count != 0:
            if self.idle == self.TIMEOUT:
                self.count = 0
            else:
                self.idle = self.idle + 1


class Keyboard(Module):
    """Key presses as ASCII (upper case); key releases and extended keys are filtered."""

    TIMEOUT: Param = 10_000

    ps2_clk: Input[Bool]
    ps2_data: Input[Bool]
    ascii: Output[UInt[7]] = 0
    pressed: Output[Bool] = 0  # one cycle per key press
    scancode: Output[UInt[8]] = 0
    released_next: Reg[Bool] = 0  # 0xF0 seen: the next code is a release
    extended: Reg[Bool] = 0  # 0xE0 seen: an extended key (arrows, ...)
    code: Wire[UInt[8]]
    got: Wire[Bool]

    @comb
    def receive(self):
        self.code, self.got, _error = Ps2Receiver(
            TIMEOUT=self.TIMEOUT, ps2_clk=self.ps2_clk, ps2_data=self.ps2_data
        )

    @seq
    def decode(self):
        self.pressed = 0
        if self.got:
            if self.code == 0xF0:
                self.released_next = 1
            elif self.code == 0xE0:
                self.extended = 1
            else:
                if not self.released_next and not self.extended:
                    self.ascii = SCAN_TO_ASCII[self.code]
                    self.scancode = self.code
                    self.pressed = SCAN_TO_ASCII[self.code] != 0
                self.released_next = 0
                self.extended = 0


class KeyLeds(Module):
    """The ASCII code of the last key on the LEDs."""

    ps2_clk: Input[Bool]
    ps2_data: Input[Bool]
    led: Output[UInt[8]] = 0
    key: Wire[UInt[7]]
    hit: Wire[Bool]

    @comb
    def kb(self):
        self.key, self.hit, _scan = Keyboard(ps2_clk=self.ps2_clk, ps2_data=self.ps2_data)

    @seq
    def show(self):
        if self.hit:
            self.led = self.key


PINS = {
    "clk": pin("W5", clock_mhz=100),
    "rst": pin("U18"),
    "ps2_clk": pin("C17", pull="up"),
    "ps2_data": pin("B17", pull="up"),
    "led": pin(["U16", "E19", "U19", "V19", "W18", "U15", "U14", "V14"]),
}
PINS_IO = "LVCMOS33"
