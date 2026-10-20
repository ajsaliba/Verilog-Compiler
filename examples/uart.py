"""UART (8N1): a transmitter, a receiver and an echo top for the Basys 3 USB-UART.

`Param`s make the modules reusable: `UartTx(CLKS_PER_BIT=...)` specialises the module,
so one script can hold a 115200-baud and a 9600-baud port. The receiver synchronises
its input, samples every bit in the middle and checks the stop bit.

    py2verilog compile examples/uart.py -o uart.v
    py2verilog pins examples/uart.py -f xdc -o basys3.xdc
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

CLK_HZ = 100_000_000  # Basys 3 oscillator
BAUD = 115_200


class TxState(IntEnum):
    IDLE = 0
    START = 1
    DATA = 2
    STOP = 3


class UartTx(Module):
    """Send `data` when `send` is high and `busy` is low; `tx` idles high."""

    CLKS_PER_BIT: Param = CLK_HZ // BAUD

    send: Input[Bool]
    data: Input[UInt[8]]
    tx: Output[Bool] = 1
    busy: Output[Bool]

    state: Reg[TxState] = TxState.IDLE
    timer: Reg[UInt[clog2(CLKS_PER_BIT)]] = 0
    bitpos: Reg[UInt[3]] = 0
    shift: Reg[UInt[8]] = 0

    @seq
    def run(self):
        last = self.timer == self.CLKS_PER_BIT - 1
        if self.state != TxState.IDLE:
            self.timer = 0 if last else self.timer + 1
        match self.state:
            case TxState.IDLE:
                self.tx = 1
                if self.send:
                    self.shift = self.data
                    self.state = TxState.START
                    self.timer = 0
                    self.tx = 0
            case TxState.START:
                if last:
                    self.state = TxState.DATA
                    self.bitpos = 0
                    self.tx = self.shift[0]
            case TxState.DATA:
                if last:
                    if self.bitpos == 7:
                        self.state = TxState.STOP
                        self.tx = 1
                    else:
                        self.bitpos = self.bitpos + 1
                        self.shift = self.shift >> 1
                        self.tx = self.shift[1]
            case TxState.STOP:
                if last:
                    self.state = TxState.IDLE

    @comb
    def status(self):
        self.busy = self.state != TxState.IDLE


class RxState(IntEnum):
    IDLE = 0
    START = 1
    DATA = 2
    STOP = 3


class UartRx(Module):
    """Receive bytes on `rx`; `valid` pulses for one cycle with each good byte."""

    CLKS_PER_BIT: Param = CLK_HZ // BAUD

    rx: Input[Bool]
    data: Output[UInt[8]] = 0
    valid: Output[Bool] = 0
    frame_error: Output[Bool] = 0

    sync: Reg[UInt[2]] = 3  # two-flop synchroniser, idle high
    state: Reg[RxState] = RxState.IDLE
    timer: Reg[UInt[clog2(CLKS_PER_BIT)]] = 0
    bitpos: Reg[UInt[3]] = 0
    shift: Reg[UInt[8]] = 0

    @seq
    def run(self):
        self.sync = cat(self.sync[0], self.rx)
        line = self.sync[1]
        self.valid = 0
        match self.state:
            case RxState.IDLE:
                if not line:
                    self.state = RxState.START
                    self.timer = 0
            case RxState.START:
                if self.timer == self.CLKS_PER_BIT // 2 - 1:  # middle of the start bit
                    if line:
                        self.state = RxState.IDLE  # a glitch, not a start bit
                    else:
                        self.state = RxState.DATA
                        self.timer = 0
                        self.bitpos = 0
                else:
                    self.timer = self.timer + 1
            case RxState.DATA:
                if self.timer == self.CLKS_PER_BIT - 1:
                    self.timer = 0
                    self.shift = cat(line, self.shift[1:8])  # LSB first
                    if self.bitpos == 7:
                        self.state = RxState.STOP
                    else:
                        self.bitpos = self.bitpos + 1
                else:
                    self.timer = self.timer + 1
            case RxState.STOP:
                if self.timer == self.CLKS_PER_BIT - 1:
                    self.state = RxState.IDLE
                    self.frame_error = not line
                    if line:
                        self.data = self.shift
                        self.valid = 1
                else:
                    self.timer = self.timer + 1


class UartEcho(Module):
    """Echo every received byte back and show the last one on the LEDs."""

    rx: Input[Bool]
    tx: Output[Bool]
    led: Output[UInt[8]] = 0

    @comb
    def link(self):
        byte, got, _err = UartRx(rx=self.rx)
        self.tx, _busy = UartTx(send=got, data=byte)
        self.got = got
        self.last = byte

    got: Wire[Bool]
    last: Wire[UInt[8]]

    @seq
    def show(self):
        if self.got:
            self.led = self.last


PINS = {
    "clk": pin("W5", clock_mhz=100),
    "rst": pin("U18"),  # centre button
    "rx": pin("B18"),
    "tx": pin("A18"),
    "led": pin(["U16", "E19", "U19", "V19", "W18", "U15", "U14", "V14"]),
}
PINS_IO = "LVCMOS33"
