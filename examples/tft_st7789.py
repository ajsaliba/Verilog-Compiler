"""SPI colour TFT (ST7789, 240x240, RGB565): reset, initialisation and a moving pattern.

The controller is configured by a command table, `INIT`: each entry is a byte with
a data/command flag (the DC pin) and an optional delay after it. After the table it
streams 240 x 240 pixels after a RAMWR command, frame after frame, each pixel two
bytes of RGB565 computed from its coordinates and the frame number.

`SpiByte` is a reusable SPI mode-0 transmitter (MSB first). The same structure drives
other SPI displays (ILI9341, ST7735, SSD1306 OLEDs) with a different `INIT` table.

    py2verilog compile examples/tft_st7789.py -o tft.v
    py2verilog pins examples/tft_st7789.py -o basys3.xdc    # display on Pmod JC
"""

from enum import IntEnum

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

WIDTH = 240
HEIGHT = 240
DATA = 1 << 8  # DC high: a parameter byte
WAIT_10MS = 1 << 9
WAIT_150MS = 2 << 9

INIT = (
    0x01 | WAIT_150MS,  # SWRESET
    0x11 | WAIT_150MS,  # SLPOUT: leave sleep mode
    0x3A, DATA | 0x55,  # COLMOD: 16 bits per pixel
    0x36, DATA | 0x00,  # MADCTL: row/column order
    0x2A, DATA | 0, DATA | 0, DATA | (WIDTH - 1) >> 8, DATA | (WIDTH - 1) & 0xFF,  # CASET
    0x2B, DATA | 0, DATA | 0, DATA | (HEIGHT - 1) >> 8, DATA | (HEIGHT - 1) & 0xFF,  # RASET
    0x21,  # INVON: these panels show the right colours inverted
    0x13 | WAIT_10MS,  # NORON
    0x29 | WAIT_10MS,  # DISPON
)  # fmt: skip
RAMWR = 0x2C


class SpiByte(Module):
    """Shifts out `data` (MSB first) on a `start` pulse; SCLK idles low (mode 0)."""

    HALF: Param = 2  # clock cycles per half SCLK period

    start: Input[Bool]
    data: Input[UInt[8]]
    sclk: Output[Bool] = 0
    mosi: Output[Bool] = 0
    busy: Output[Bool]

    active: Reg[Bool] = 0
    shift: Reg[UInt[8]] = 0
    bits: Reg[UInt[4]] = 0
    timer: Reg[UInt[clog2(HALF + 1)]] = 0

    @seq
    def run(self):
        if not self.active:
            if self.start:
                self.active = 1
                self.shift = self.data
                self.mosi = self.data[7]
                self.bits = 0
                self.timer = self.HALF - 1
        elif self.timer != 0:
            self.timer = self.timer - 1
        else:
            self.timer = self.HALF - 1
            if not self.sclk:
                self.sclk = 1  # the display samples MOSI on this rising edge
            else:
                self.sclk = 0
                self.bits = self.bits + 1
                self.shift = self.shift << 1
                self.mosi = self.shift[6]
                self.active = self.bits != 7

    @comb
    def status(self):
        self.busy = self.active


class TftState(IntEnum):
    RESET_LOW = 0
    RESET_WAIT = 1
    INIT = 2
    DELAY = 3
    RAMWR = 4
    PIXELS = 5


class St7789(Module):
    CLK_HZ: Param = 100_000_000
    SPI_HZ: Param = 20_000_000
    HALF: Param = max(1, CLK_HZ // (2 * SPI_HZ))
    T_10MS: Param = max(1, CLK_HZ // 100)
    T_150MS: Param = max(1, CLK_HZ * 15 // 100)

    tft_sclk: Output[Bool]
    tft_mosi: Output[Bool]
    tft_dc: Output[Bool] = 0
    tft_cs: Output[Bool] = 1
    tft_rst: Output[Bool] = 0
    tft_bl: Output[Bool]  # backlight

    state: Reg[TftState] = TftState.RESET_LOW
    timer: Reg[UInt[clog2(T_150MS + 1)]] = T_10MS
    pc: Reg[UInt[clog2(len(INIT) + 1)]] = 0
    x: Reg[UInt[8]] = 0
    y: Reg[UInt[8]] = 0
    low_byte: Reg[Bool] = 0  # second byte of the current pixel
    frame: Reg[UInt[8]] = 0
    sent: Reg[Bool] = 0  # a byte has been handed to the SPI transmitter

    send: Wire[Bool]
    data: Wire[UInt[8]]
    busy: Wire[Bool]
    colour: Wire[UInt[16]]

    @comb
    def spi(self):
        self.tft_sclk, self.tft_mosi, self.busy = SpiByte(
            HALF=self.HALF, start=self.send, data=self.data
        )
        self.tft_bl = self.state == TftState.PIXELS

    @comb
    def next_byte(self):
        # RGB565: a red gradient across, green down, blue scrolling with the frame.
        red = self.x[3:8]
        green = self.y[2:8]
        blue = UInt[8](self.x + self.y + self.frame)[3:8]
        self.colour = cat(red, green, blue)
        step = INIT[self.pc]
        self.data = step[0:8]
        if self.state == TftState.RAMWR:
            self.data = RAMWR
        elif self.state == TftState.PIXELS:
            self.data = self.colour[0:8] if self.low_byte else self.colour[8:16]
        idle = not self.busy and not self.sent
        self.send = idle and self.state in (TftState.INIT, TftState.RAMWR, TftState.PIXELS)

    @seq
    def run(self):
        if self.send:
            self.sent = 1
        match self.state:
            case TftState.RESET_LOW:  # hold the panel in reset for 10 ms
                if self.timer == 0:
                    self.tft_rst = 1
                    self.state = TftState.RESET_WAIT
                    self.timer = self.T_150MS
                else:
                    self.timer = self.timer - 1
            case TftState.RESET_WAIT:
                if self.timer == 0:
                    self.tft_cs = 0
                    self.state = TftState.INIT
                else:
                    self.timer = self.timer - 1
            case TftState.DELAY:
                if self.timer == 0:
                    self.state = TftState.RAMWR if self.pc == len(INIT) else TftState.INIT
                else:
                    self.timer = self.timer - 1
            case _:
                if self.send:
                    self.tft_dc = self.state == TftState.PIXELS or (
                        self.state == TftState.INIT and INIT[self.pc][8]
                    )
                if self.sent and not self.busy and not self.send:  # the byte is out
                    self.sent = 0
                    match self.state:
                        case TftState.INIT:
                            pause = INIT[self.pc][9:11]
                            self.pc = self.pc + 1
                            if pause != 0:
                                self.state = TftState.DELAY
                                self.timer = self.T_10MS if pause == 1 else self.T_150MS
                            elif self.pc == len(INIT) - 1:
                                self.state = TftState.RAMWR
                        case TftState.RAMWR:
                            self.state = TftState.PIXELS
                            self.x = 0
                            self.y = 0
                            self.low_byte = 0
                        case _:
                            self.low_byte = not self.low_byte
                            if self.low_byte:
                                if self.x == WIDTH - 1:
                                    self.x = 0
                                    if self.y == HEIGHT - 1:
                                        self.y = 0
                                        self.frame = self.frame + 1
                                        self.state = TftState.RAMWR
                                    else:
                                        self.y = self.y + 1
                                else:
                                    self.x = self.x + 1


PINS = {
    "clk": pin("W5", clock_mhz=100),
    "rst": pin("U18"),
    "tft_cs": pin("K17"),  # Pmod JC 1
    "tft_mosi": pin("M18"),  # JC 2
    "tft_sclk": pin("P18"),  # JC 4
    "tft_dc": pin("L17"),  # JC 7
    "tft_rst": pin("M19"),  # JC 8
    "tft_bl": pin("P17"),  # JC 9
}
PINS_IO = "LVCMOS33"
