"""VGA text mode: an 80x30 character screen with a font ROM drawn from ASCII art.

* The screen is a `Mem` with initial contents (the banner below), written through a
  simple port (`we`, `waddr`, `wdata`) - connect a UART or a CPU to it.
* The font is ASCII art turned into a 2-D ROM table at compile time by a
  comprehension: `FONT[glyph][row]` is one 8-pixel row of a 5x7 glyph.
* Reads are registered (a three-stage pipeline), so the screen and the font map onto
  block RAM. Each glyph row is shown twice: cells are 8x16 pixels.

    py2verilog compile examples/vga_text.py -o vga_text.v
    py2verilog pins examples/vga_text.py -o basys3.xdc
"""

from py2verilog import (
    Bool,
    Input,
    Mem,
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
)  # fmt: skip

COLS = 80
ROWS = 30

FONT_ART = (
    (" ", ".....", ".....", ".....", ".....", ".....", ".....", "....."),
    ("0", ".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."),
    ("1", "..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."),
    ("2", ".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"),
    ("3", "#####", "...#.", "..#..", "...#.", "....#", "#...#", ".###."),
    ("4", "...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."),
    ("5", "#####", "#....", "####.", "....#", "....#", "#...#", ".###."),
    ("6", "..##.", ".#...", "#....", "####.", "#...#", "#...#", ".###."),
    ("7", "#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."),
    ("8", ".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."),
    ("9", ".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."),
    ("A", ".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    ("B", "####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."),
    ("C", ".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."),
    ("D", "###..", "#..#.", "#...#", "#...#", "#...#", "#..#.", "###.."),
    ("E", "#####", "#....", "#....", "####.", "#....", "#....", "#####"),
    ("F", "#####", "#....", "#....", "####.", "#....", "#....", "#...."),
    ("G", ".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".####"),
    ("H", "#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    ("I", ".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."),
    ("J", "..###", "...#.", "...#.", "...#.", "...#.", "#..#.", ".##.."),
    ("K", "#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"),
    ("L", "#....", "#....", "#....", "#....", "#....", "#....", "#####"),
    ("M", "#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"),
    ("N", "#...#", "#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#"),
    ("O", ".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    ("P", "####.", "#...#", "#...#", "####.", "#....", "#....", "#...."),
    ("Q", ".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"),
    ("R", "####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"),
    ("S", ".####", "#....", "#....", ".###.", "....#", "....#", "####."),
    ("T", "#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."),
    ("U", "#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    ("V", "#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."),
    ("W", "#...#", "#...#", "#...#", "#.#.#", "#.#.#", "#.#.#", ".#.#."),
    ("X", "#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"),
    ("Y", "#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."),
    ("Z", "#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"),
    ("!", "..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."),
    (".", ".....", ".....", ".....", ".....", ".....", ".##..", ".##.."),
    (",", ".....", ".....", ".....", ".....", ".##..", "..#..", ".#..."),
    (":", ".....", ".##..", ".##..", ".....", ".##..", ".##..", "....."),
    (";", ".....", ".##..", ".##..", ".....", ".##..", "..#..", ".#..."),
    ("-", ".....", ".....", ".....", "#####", ".....", ".....", "....."),
    ("+", ".....", "..#..", "..#..", "#####", "..#..", "..#..", "....."),
    ("=", ".....", ".....", "#####", ".....", "#####", ".....", "....."),
    ("?", ".###.", "#...#", "....#", "...#.", "..#..", ".....", "..#.."),
    ("/", ".....", "....#", "...#.", "..#..", ".#...", "#....", "....."),
    ("(", "...#.", "..#..", ".#...", ".#...", ".#...", "..#..", "...#."),
    (")", ".#...", "..#..", "...#.", "...#.", "...#.", "..#..", ".#..."),
    ("'", "..#..", "..#..", ".#...", ".....", ".....", ".....", "....."),
    ("*", ".....", "..#..", "#.#.#", ".###.", "#.#.#", "..#..", "....."),
    ("<", "...#.", "..#..", ".#...", "#....", ".#...", "..#..", "...#."),
    (">", ".#...", "..#..", "...#.", "....#", "...#.", "..#..", ".#..."),
    ("_", ".....", ".....", ".....", ".....", ".....", ".....", "#####"),
)

# FONT[glyph][row]: the 5 pixels of a glyph row in bits 6..2 (bit 7 is the left edge).
FONT = tuple(
    (*(sum(1 << (6 - i) for i in range(5) if row[i] == "#") for row in g[1:]), 0) for g in FONT_ART
)
CHARSET = tuple(ord(g[0]) for g in FONT_ART)
# ASCII code -> glyph number; lower case uses the capitals, unknown characters are blank.
GLYPH_OF = tuple(
    sum(k for k in range(len(CHARSET)) if CHARSET[k] == (c - 32 if 97 <= c <= 122 else c))
    for c in range(128)
)


TITLE = "PY2VERILOG TEXT MODE - 80 X 30 CHARACTERS OF 8 X 16 PIXELS"
LINE2 = "This screen is a memory with initial contents; the font is a ROM table."
LINE3 = "Write characters through the we / waddr / wdata port (address = row * 80 + col)."
SCREEN = (
    TITLE + " " * (COLS - len(TITLE))
    + " " * COLS
    + LINE2 + " " * (COLS - len(LINE2))
    + " " * COLS
    + LINE3
)  # fmt: skip


class VgaTiming(Module):
    """640x480 @ 60 Hz sync pulses (active low) and pixel position, advancing on `tick`."""

    tick: Input[Bool]
    hsync: Output[Bool]
    vsync: Output[Bool]
    active: Output[Bool]
    x: Output[UInt[10]]
    y: Output[UInt[10]]

    h: Reg[UInt[10]] = 0
    v: Reg[UInt[10]] = 0

    @seq
    def count(self):
        if self.tick:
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


class TextMode(Module):
    """Characters from `text`, glyphs from `FONT`, green on black."""

    DIV: Param = 4  # clock cycles per pixel

    we: Input[Bool]
    waddr: Input[UInt[clog2(COLS * ROWS)]]
    wdata: Input[UInt[7]]
    red: Output[UInt[4]] = 0
    green: Output[UInt[4]] = 0
    blue: Output[UInt[4]] = 0
    hsync: Output[Bool] = 1
    vsync: Output[Bool] = 1

    text: Mem[UInt[7], COLS * ROWS] = SCREEN

    phase: Reg[UInt[clog2(DIV)]] = 0
    # pipeline stage 1: character code; stage 2: glyph row; stage 3: pins
    char: Reg[UInt[7]] = 0
    glyph_row: Reg[UInt[3]] = 0
    col1: Reg[UInt[3]] = 0
    sync1: Reg[UInt[3]] = 0b011  # active, vsync, hsync
    bits: Reg[UInt[8]] = 0
    col2: Reg[UInt[3]] = 0
    sync2: Reg[UInt[3]] = 0b011

    tick: Wire[Bool]
    x: Wire[UInt[10]]
    y: Wire[UInt[10]]
    sync0: Wire[UInt[3]]

    @comb
    def scan(self):
        self.tick = self.phase == self.DIV - 1
        hs, vs, active, self.x, self.y = VgaTiming(tick=self.tick)
        self.sync0 = cat(active, vs, hs)

    @seq
    def write(self):
        if self.we:
            self.text[self.waddr] = self.wdata

    @seq
    def pipeline(self):
        self.phase = 0 if self.tick else self.phase + 1
        if self.tick:
            # 1: fetch the character under the beam
            self.char = self.text[(self.y >> 4) * COLS + (self.x >> 3)]
            self.glyph_row = self.y[1:4]
            self.col1 = self.x[0:3]
            self.sync1 = self.sync0
            # 2: fetch its glyph row from the font ROM
            self.bits = FONT[GLYPH_OF[self.char]][self.glyph_row]
            self.col2 = self.col1
            self.sync2 = self.sync1
            # 3: one pixel per tick, left to right
            lit = self.bits[7 - self.col2] and self.sync2[2]
            self.red = 0
            self.green = 0xF if lit else 0
            self.blue = 0x4 if lit else 0
            self.hsync = self.sync2[0]
            self.vsync = self.sync2[1]


PINS = {
    "clk": pin("W5", clock_mhz=100),
    "rst": pin("U18"),
    "red": pin(["G19", "H19", "J19", "N19"]),
    "green": pin(["J17", "H17", "G17", "D17"]),
    "blue": pin(["N18", "L18", "K18", "J18"]),
    "hsync": pin("P19"),
    "vsync": pin("R19"),
}
PINS_IO = "LVCMOS33"
