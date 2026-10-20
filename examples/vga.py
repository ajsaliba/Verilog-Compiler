"""VGA 640x480 @ 60 Hz: timing generator, colour bars and a bouncing square.

Runs on a Basys 3 (100 MHz clock, 12-bit VGA connector): a pixel enable every fourth
cycle gives the 25 MHz pixel rate, so no PLL is needed. `VgaTiming` is reusable for
any mode through its parameters (e.g. 800x600 @ 72 Hz with a 50 MHz pixel clock).

    py2verilog compile examples/vga.py -o vga.v
    py2verilog pins examples/vga.py -o basys3.xdc
"""

from py2verilog import Bool, Input, Module, Output, Param, Reg, UInt, Wire, clog2, comb, pin, seq

# 12-bit colours (0xRGB) of the ten 64-pixel colour bars.
BARS = (0xFFF, 0xFF0, 0x0FF, 0x0F0, 0xF0F, 0xF00, 0x00F, 0x000, 0x888, 0x444)
BOX = 32  # size of the bouncing square, in pixels


class VgaTiming(Module):
    """Sync pulses (active low) and the pixel position; advances on cycles with `tick`."""

    H_ACTIVE: Param = 640
    H_FRONT: Param = 16
    H_SYNC: Param = 96
    H_BACK: Param = 48
    V_ACTIVE: Param = 480
    V_FRONT: Param = 10
    V_SYNC: Param = 2
    V_BACK: Param = 33
    H_TOTAL: Param = H_ACTIVE + H_FRONT + H_SYNC + H_BACK
    V_TOTAL: Param = V_ACTIVE + V_FRONT + V_SYNC + V_BACK

    tick: Input[Bool]
    hsync: Output[Bool]
    vsync: Output[Bool]
    active: Output[Bool]  # inside the visible picture
    x: Output[UInt[clog2(H_TOTAL)]]
    y: Output[UInt[clog2(V_TOTAL)]]
    frame: Output[Bool]  # high for the first pixel of every frame

    h: Reg[UInt[clog2(H_TOTAL)]] = 0
    v: Reg[UInt[clog2(V_TOTAL)]] = 0

    @seq
    def count(self):
        if self.tick:
            if self.h == self.H_TOTAL - 1:
                self.h = 0
                self.v = 0 if self.v == self.V_TOTAL - 1 else self.v + 1
            else:
                self.h = self.h + 1

    @comb
    def decode(self):
        hs_start = self.H_ACTIVE + self.H_FRONT
        vs_start = self.V_ACTIVE + self.V_FRONT
        self.hsync = not (hs_start <= self.h < hs_start + self.H_SYNC)
        self.vsync = not (vs_start <= self.v < vs_start + self.V_SYNC)
        self.active = self.h < self.H_ACTIVE and self.v < self.V_ACTIVE
        self.x = self.h
        self.y = self.v
        self.frame = self.tick and self.h == 0 and self.v == 0


class Vga(Module):
    """Colour bars with a white square bouncing off the screen edges."""

    DIV: Param = 4  # clock cycles per pixel (100 MHz / 4 = 25 MHz)

    red: Output[UInt[4]] = 0
    green: Output[UInt[4]] = 0
    blue: Output[UInt[4]] = 0
    hsync: Output[Bool] = 1
    vsync: Output[Bool] = 1

    phase: Reg[UInt[clog2(DIV)]] = 0
    box_x: Reg[UInt[10]] = 100
    box_y: Reg[UInt[10]] = 60
    right: Reg[Bool] = 1
    down: Reg[Bool] = 1

    tick: Wire[Bool]
    frame: Wire[Bool]
    hs: Wire[Bool]
    vs: Wire[Bool]
    colour: Wire[UInt[12]]

    @comb
    def picture(self):
        self.tick = self.phase == self.DIV - 1
        self.hs, self.vs, active, x, y, self.frame = VgaTiming(tick=self.tick)
        in_box = self.box_x <= x < self.box_x + BOX and self.box_y <= y < self.box_y + BOX
        if not active:
            self.colour = 0  # blank during the porches and sync pulses
        elif in_box:
            self.colour = 0xFFF
        else:
            self.colour = BARS[x >> 6]

    @seq
    def output(self):
        self.phase = 0 if self.tick else self.phase + 1
        if self.tick:  # register the pins so they change together, glitch-free
            self.red = self.colour[8:12]
            self.green = self.colour[4:8]
            self.blue = self.colour[0:4]
            self.hsync = self.hs
            self.vsync = self.vs

    @seq
    def bounce(self):
        if self.frame:
            if self.right:
                self.box_x = self.box_x + 2
                if self.box_x >= 640 - BOX - 2:
                    self.right = 0
            else:
                self.box_x = self.box_x - 2
                if self.box_x <= 2:
                    self.right = 1
            if self.down:
                self.box_y = self.box_y + 1
                if self.box_y >= 480 - BOX - 1:
                    self.down = 0
            else:
                self.box_y = self.box_y - 1
                if self.box_y <= 1:
                    self.down = 1


PINS = {
    "clk": pin("W5", clock_mhz=100),
    "rst": pin("U18"),  # centre button
    "red": pin(["G19", "H19", "J19", "N19"]),
    "green": pin(["J17", "H17", "G17", "D17"]),
    "blue": pin(["N18", "L18", "K18", "J18"]),
    "hsync": pin("P19"),
    "vsync": pin("R19"),
}
PINS_IO = "LVCMOS33"
