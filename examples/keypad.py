"""4x4 matrix keypad scanner (Digilent Pmod KYPD layout).

The 16 keys sit on the crossings of 4 column lines (driven by the FPGA) and 4 row
lines (read back, with pull-ups). One column at a time is pulled low; a pressed key
in that column pulls its row low. A key is reported once it has been seen on
`STABLE` consecutive scans, which also debounces it. `KEYMAP` gives each crossing
its label.

    py2verilog compile examples/keypad.py -o keypad.v
    py2verilog pins examples/keypad.py -o basys3.xdc    # Pmod KYPD on JA
"""

from py2verilog import Bool, Input, Module, Output, Param, Reg, UInt, clog2, pin, seq

# KEYMAP[column][row]: the hexadecimal value printed on each key.
KEYMAP = (
    (0x1, 0x4, 0x7, 0x0),
    (0x2, 0x5, 0x8, 0xF),
    (0x3, 0x6, 0x9, 0xE),
    (0xA, 0xB, 0xC, 0xD),
)


class Keypad(Module):
    SCAN_DIV: Param = 100_000  # 1 ms per column at 100 MHz
    STABLE: Param = 4  # scans a key must be seen in a row

    rows: Input[UInt[4]]  # active low
    cols: Output[UInt[4]] = 0b1110  # active low, one at a time
    key: Output[UInt[4]] = 0
    pressed: Output[Bool] = 0  # one cycle per key press

    column: Reg[UInt[2]] = 0
    timer: Reg[UInt[clog2(SCAN_DIV)]] = 0
    candidate: Reg[UInt[4]] = 0
    seen: Reg[UInt[clog2(STABLE + 1)]] = 0
    any_down: Reg[Bool] = 0  # a key was found during the current sweep
    held: Reg[Bool] = 0  # the reported key is still held

    @seq
    def scan(self):
        self.pressed = 0
        if self.timer != self.SCAN_DIV - 1:
            self.timer = self.timer + 1
        else:
            self.timer = 0
            # The rows have settled for a whole period: look at this column.
            row = 0
            hit = False
            for r in range(4):
                if not self.rows[r]:
                    row = r
                    hit = True
            if hit:
                code = KEYMAP[self.column][row]
                if code == self.candidate:
                    if self.seen == self.STABLE - 1 and not self.held:
                        self.key = code
                        self.pressed = 1
                        self.held = 1
                    if self.seen != self.STABLE:
                        self.seen = self.seen + 1
                else:
                    self.candidate = code
                    self.seen = 1
            down = self.any_down or hit
            if self.column == 3:
                if not down:  # a full sweep without keys: everything is released
                    self.held = 0
                    self.seen = 0
                self.any_down = 0
            else:
                self.any_down = down
            following = UInt[2](self.column + 1)
            self.column = following
            self.cols = ~UInt[4](1 << following)


PINS = {
    "clk": pin("W5", clock_mhz=100),
    "rst": pin("U18"),
    "cols": pin(["J1", "L2", "J2", "G2"]),  # Pmod JA 1-4: COL4..COL1
    "rows": pin(["H1", "K2", "H2", "G3"], pull="up"),  # JA 7-10: ROW4..ROW1
    "key": pin(["U16", "E19", "U19", "V19"]),
    "pressed": pin("L1"),
}
PINS_IO = "LVCMOS33"
