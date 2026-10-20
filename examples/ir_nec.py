"""Infrared remote control, NEC protocol: a receiver, a transmitter and a demo top.

An NEC frame is a 9 ms burst of 38 kHz carrier (a *mark*) and a 4.5 ms *space*,
then 32 bits sent least significant bit first - address, inverted address,
command, inverted command - and a final 562.5 us mark. A bit is a 562.5 us mark
followed by a 562.5 us space (0) or a 1687.5 us space (1). Holding a button sends
*repeat codes*: a 9 ms mark, a 2.25 ms space and a 562.5 us mark.

Durations are measured in ticks of 562.5 us / 16 (about 35 us), so the receiver
tolerates the loose timing of cheap remotes. Connect a TSOP38238-style receiver
(output low during a burst) to `ir`, and an IR LED (with a transistor) to `ir_led`.

    py2verilog compile examples/ir_nec.py -o ir.v
    py2verilog pins examples/ir_nec.py -o basys3.xdc    # receiver on Pmod JB1, LED on JB2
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

# Lengths in ticks of 562.5 us / 16.
LEADER_MARK = 256  # 9 ms
LEADER_SPACE = 128  # 4.5 ms
REPEAT_SPACE = 64  # 2.25 ms
BIT_MARK = 16  # 562.5 us
ZERO_SPACE = 16
ONE_SPACE = 48  # 1687.5 us


def near(length: UInt[9], nominal: UInt[9]) -> Bool:
    """Within about -30% / +30% of the nominal length."""
    return (
        nominal - nominal // 4 - nominal // 16 <= length <= nominal + nominal // 4 + nominal // 16
    )


class NecState(IntEnum):
    IDLE = 0
    LEADER_MARK = 1
    LEADER_SPACE = 2
    BIT_MARK = 3
    BIT_SPACE = 4
    STOP_MARK = 5
    REPEAT_MARK = 6


class NecReceiver(Module):
    """Decodes NEC frames; `valid` (or `repeat_code`) pulses for one clock cycle."""

    CLK_HZ: Param = 100_000_000
    TICK_DIV: Param = max(1, CLK_HZ * 5625 // 160_000_000)  # clock cycles per tick

    ir: Input[Bool]  # from the IR receiver: low while the carrier is present
    address: Output[UInt[16]] = 0  # 8-bit address + its inverse, or a 16-bit extended address
    command: Output[UInt[8]] = 0
    valid: Output[Bool] = 0
    repeat_code: Output[Bool] = 0  # a held button: the last command again

    sync: Reg[UInt[2]] = 3
    mark: Reg[Bool] = 0  # level of the segment being measured
    prescale: Reg[UInt[clog2(TICK_DIV + 1)]] = 0
    length: Reg[UInt[9]] = 0  # ticks since the last edge (saturates)
    state: Reg[NecState] = NecState.IDLE
    bits: Reg[UInt[32]] = 0
    count: Reg[UInt[5]] = 0

    @seq
    def run(self):
        self.sync = cat(self.sync[0], self.ir)
        now = not self.sync[1]  # 1 while a burst is received
        self.valid = 0
        self.repeat_code = 0
        tick = self.prescale == self.TICK_DIV - 1
        self.prescale = 0 if tick else self.prescale + 1
        if now != self.mark:  # an edge: classify the segment that just ended
            self.mark = now
            self.length = 0
            if now:  # a space ended
                match self.state:
                    case NecState.IDLE:
                        self.state = NecState.LEADER_MARK
                    case NecState.LEADER_SPACE:
                        if near(self.length, LEADER_SPACE):
                            self.state = NecState.BIT_MARK
                            self.count = 0
                        elif near(self.length, REPEAT_SPACE):
                            self.state = NecState.REPEAT_MARK
                        else:
                            self.state = NecState.LEADER_MARK  # this mark may be a new leader
                    case NecState.BIT_SPACE:
                        one = near(self.length, ONE_SPACE)
                        if one or near(self.length, ZERO_SPACE):
                            self.bits = cat(one, self.bits[1:32])  # LSB first
                            self.count = self.count + 1
                            self.state = (
                                NecState.STOP_MARK if self.count == 31 else NecState.BIT_MARK
                            )
                        else:
                            self.state = NecState.LEADER_MARK
                    case _:
                        self.state = NecState.LEADER_MARK
            else:  # a mark ended
                match self.state:
                    case NecState.LEADER_MARK:
                        ok = near(self.length, LEADER_MARK)
                        self.state = NecState.LEADER_SPACE if ok else NecState.IDLE
                    case NecState.BIT_MARK:
                        ok = near(self.length, BIT_MARK)
                        self.state = NecState.BIT_SPACE if ok else NecState.IDLE
                    case NecState.STOP_MARK:
                        command = self.bits[16:24]
                        if near(self.length, BIT_MARK) and command == ~self.bits[24:32]:
                            self.address = self.bits[0:16]
                            self.command = command
                            self.valid = 1
                        self.state = NecState.IDLE
                    case NecState.REPEAT_MARK:
                        self.repeat_code = near(self.length, BIT_MARK)
                        self.state = NecState.IDLE
                    case _:
                        self.state = NecState.IDLE
        elif tick and self.length != 511:
            self.length = self.length + 1
        if self.length == 511 and not now:
            self.state = NecState.IDLE  # a long silence ends any frame


class NecTransmitter(Module):
    """Sends one NEC frame (address, command) on a rising `send`; `busy` while sending."""

    CLK_HZ: Param = 100_000_000
    TICK_DIV: Param = max(1, CLK_HZ * 5625 // 160_000_000)
    CARRIER_DIV: Param = max(1, CLK_HZ // 76_000)  # half a period of 38 kHz

    send: Input[Bool]
    address: Input[UInt[8]]
    command: Input[UInt[8]]
    ir_led: Output[Bool]  # carrier-modulated: drive the IR LED with this
    envelope: Output[Bool]  # 1 during marks (unmodulated)
    busy: Output[Bool]

    frame: Reg[UInt[32]] = 0
    segment: Reg[UInt[7]] = 67  # 0 leader mark, 1 leader space, 2 + 2k / 3 + 2k bit k, 66 stop
    remaining: Reg[UInt[9]] = 0
    prescale: Reg[UInt[clog2(TICK_DIV + 1)]] = 0
    carrier_count: Reg[UInt[clog2(CARRIER_DIV + 1)]] = 0
    carrier: Reg[Bool] = 0
    last_send: Reg[Bool] = 0

    @seq
    def run(self):
        self.last_send = self.send
        tick = self.prescale == self.TICK_DIV - 1
        self.prescale = 0 if tick else self.prescale + 1
        if self.carrier_count == self.CARRIER_DIV - 1:
            self.carrier_count = 0
            self.carrier = not self.carrier
        else:
            self.carrier_count = self.carrier_count + 1
        if self.segment == 67:
            if self.send and not self.last_send:
                self.frame = cat(~self.command, self.command, ~self.address, self.address)
                self.segment = 0
                self.remaining = LEADER_MARK - 1
                self.prescale = 0
        elif tick:
            if self.remaining != 0:
                self.remaining = self.remaining - 1
            else:
                nxt = self.segment + 1
                self.segment = nxt
                if nxt == 1:
                    self.remaining = LEADER_SPACE - 1
                elif nxt[0] == 1 and nxt < 66:  # a bit's space: long for a one
                    one = self.frame[(nxt - 3) >> 1]
                    self.remaining = (ONE_SPACE if one else ZERO_SPACE) - 1
                else:
                    self.remaining = BIT_MARK - 1

    @comb
    def drive(self):
        on = self.segment[0] == 0 and self.segment < 67  # even segments are marks
        self.envelope = on
        self.ir_led = on and self.carrier
        self.busy = self.segment != 67


class IrRemote(Module):
    """Shows received commands on the LEDs; the up button sends the switches as a command."""

    ir: Input[Bool]
    btn_send: Input[Bool]
    sw: Input[UInt[8]]
    led: Output[UInt[16]] = 0  # address (high byte) and command (low byte)
    ir_led: Output[Bool]
    address: Wire[UInt[16]]
    command: Wire[UInt[8]]
    got: Wire[Bool]

    @comb
    def wiring(self):
        self.address, self.command, self.got, _repeat = NecReceiver(ir=self.ir)
        self.ir_led, _env, _busy = NecTransmitter(send=self.btn_send, address=0x00, command=self.sw)

    @seq
    def show(self):
        if self.got:
            self.led = cat(self.address[0:8], self.command)


# fmt: off
PINS = {
    "clk": pin("W5", clock_mhz=100),
    "rst": pin("U18"),
    "btn_send": pin("T18"),
    "sw": pin(["V17", "V16", "W16", "W17", "W15", "V15", "W14", "W13"]),
    "led": pin([
        "U16", "E19", "U19", "V19", "W18", "U15", "U14", "V14",
        "V13", "V3", "W3", "U3", "P3", "N3", "P1", "L1",
    ]),
    "ir": pin("A14", pull="up"),  # Pmod JB 1
    "ir_led": pin("A16"),  # Pmod JB 2
}
# fmt: on
PINS_IO = "LVCMOS33"
