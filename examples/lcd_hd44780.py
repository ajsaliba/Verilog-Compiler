"""HD44780 character LCD (16x2) in 4-bit mode: initialisation, a message and a live value.

The whole conversation with the display is a ROM program, `STEPS`, built at compile
time from strings: the power-on initialisation, the two lines of text, and a refresh
loop that keeps rewriting the last four characters with `value` in hexadecimal.
Each step is `flags | byte`:

* `NIBBLE` - send only one 4-bit nibble (the initialisation's 8-bit function sets);
* `RS` - the byte is a character (data register) instead of a command;
* `WAIT_2MS` / `WAIT_5MS` - how long the command takes (default 50 us);
* `HEX` - a placeholder: the byte is the hex digit `k` of `value`.

All delays come from `CLK_HZ`, so the same code runs at any clock frequency. Use a
3.3 V LCD module (or level shifters); RW is tied low - the display is only written.

    py2verilog compile examples/lcd_hd44780.py -o lcd.v
    py2verilog pins examples/lcd_hd44780.py -o basys3.xdc    # LCD on Pmod JA
"""

from enum import IntEnum

from py2verilog import Bool, Input, Module, Output, Param, Reg, UInt, clog2, comb, pin, seq

NIBBLE = 1 << 12
RS = 1 << 11
HEX = 1 << 10
WAIT_2MS = 1 << 8
WAIT_5MS = 2 << 8

LINE1 = "Hello from FPGA!"
LINE2 = "py2verilog: "  # followed by four hex digits of `value`

INIT = (
    NIBBLE | WAIT_5MS | 0x3,  # function set (8-bit), three times: the reset-by-instruction
    NIBBLE | WAIT_5MS | 0x3,
    NIBBLE | 0x3,
    NIBBLE | 0x2,  # switch to 4-bit mode
    0x28,  # function set: 4-bit, 2 lines, 5x8 dots
    0x0C,  # display on, cursor off, blink off
    0x06,  # entry mode: increment, no shift
    WAIT_2MS | 0x01,  # clear display
    0x80,  # cursor to line 1, column 0
)
PROGRAM = INIT + tuple(RS | ord(c) for c in LINE1) + (0xC0,) + tuple(RS | ord(c) for c in LINE2)
REFRESH = (0xC0 + len(LINE2), *(RS | HEX | k for k in (3, 2, 1, 0)))
STEPS = PROGRAM + REFRESH
HEX_DIGITS = "0123456789ABCDEF"


class LcdState(IntEnum):
    POWER_ON = 0
    FETCH = 1  # decode the next step
    PUT_HI = 2  # high nibble (or the only nibble) on DB7..DB4
    E_HI = 3
    E_HI_END = 4
    PUT_LO = 5
    E_LO = 6
    E_LO_END = 7
    DELAY = 8  # let the display execute the command


class Hd44780(Module):
    """Drives RS, E and DB7..DB4 of an HD44780-compatible display.

    Every state acts once its timer has run out, so the bus is stable for `T_E`
    before E rises, E stays high for `T_E`, and the bus is held for `T_E` after it.
    """

    CLK_HZ: Param = 100_000_000
    T_E: Param = max(1, CLK_HZ // 1_000_000)  # 1 us: setup, enable pulse and hold time
    T_CMD: Param = max(1, CLK_HZ // 20_000)  # 50 us: most commands
    T_2MS: Param = max(1, CLK_HZ // 500)
    T_5MS: Param = max(1, CLK_HZ // 200)
    T_POWER: Param = max(1, CLK_HZ // 50)  # 20 ms after power-up

    value: Input[UInt[16]]
    lcd_rs: Output[Bool] = 0
    lcd_e: Output[Bool] = 0
    lcd_db: Output[UInt[4]] = 0  # DB7..DB4 (bit 3 = DB7)
    lcd_rw: Output[Bool]
    ready: Output[Bool]  # the text has been written; now refreshing the value

    state: Reg[LcdState] = LcdState.POWER_ON
    timer: Reg[UInt[clog2(T_POWER + 1)]] = T_POWER
    pc: Reg[UInt[clog2(len(STEPS))]] = 0
    data: Reg[UInt[8]] = 0
    nibble_only: Reg[Bool] = 0
    delay: Reg[UInt[2]] = 0
    done: Reg[Bool] = 0

    @seq
    def run(self):
        if self.timer != 0:
            self.timer = self.timer - 1
        else:
            self.timer = self.T_E - 1  # the default pause before the next state acts
            match self.state:
                case LcdState.POWER_ON:
                    self.state = LcdState.FETCH
                case LcdState.FETCH:
                    step = STEPS[self.pc]
                    if step[10]:  # HEX placeholder: digit k of the value
                        k = step[0:2]
                        self.data = HEX_DIGITS[(self.value >> (k << 2))[0:4]]
                    else:
                        self.data = step[0:8]
                    self.lcd_rs = step[11]
                    self.nibble_only = step[12]
                    self.delay = step[8:10]
                    self.state = LcdState.PUT_HI
                case LcdState.PUT_HI:
                    self.lcd_db = self.data[0:4] if self.nibble_only else self.data[4:8]
                    self.state = LcdState.E_HI
                case LcdState.E_HI:
                    self.lcd_e = 1
                    self.state = LcdState.E_HI_END
                case LcdState.E_HI_END:
                    self.lcd_e = 0
                    self.state = LcdState.DELAY if self.nibble_only else LcdState.PUT_LO
                case LcdState.PUT_LO:
                    self.lcd_db = self.data[0:4]
                    self.state = LcdState.E_LO
                case LcdState.E_LO:
                    self.lcd_e = 1
                    self.state = LcdState.E_LO_END
                case LcdState.E_LO_END:
                    self.lcd_e = 0
                    self.state = LcdState.DELAY
                case LcdState.DELAY:
                    match self.delay:
                        case 1:
                            self.timer = self.T_2MS - 1
                        case 2:
                            self.timer = self.T_5MS - 1
                        case _:
                            self.timer = self.T_CMD - 1
                    if self.pc == len(STEPS) - 1:
                        self.pc = len(PROGRAM)  # loop over the refresh steps
                        self.done = 1
                    else:
                        self.pc = self.pc + 1
                    self.state = LcdState.FETCH

    @comb
    def pins(self):
        self.lcd_rw = 0
        self.ready = self.done


PINS = {
    "clk": pin("W5", clock_mhz=100),
    "rst": pin("U18"),
    "value": pin(
        [  # the 16 slide switches
            "V17",
            "V16",
            "W16",
            "W17",
            "W15",
            "V15",
            "W14",
            "W13",
            "V2",
            "T3",
            "T2",
            "R3",
            "W2",
            "U1",
            "T1",
            "R2",
        ]
    ),
    "lcd_db": pin(["J1", "L2", "J2", "G2"]),  # Pmod JA 1-4: DB4..DB7
    "lcd_rs": pin("H1"),  # JA 7
    "lcd_rw": pin("K2"),  # JA 8
    "lcd_e": pin("H2"),  # JA 9
}
PINS_IO = "LVCMOS33"
