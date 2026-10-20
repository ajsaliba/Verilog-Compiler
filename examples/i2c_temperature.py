"""I2C master on open-drain pads, reading a TMP102 / LM75 temperature sensor.

I2C lines are *open drain*: devices only ever pull SCL and SDA low and pull-up
resistors make them high. `scl` and `sda` are `InOut` pads driven with
`tristate(0, pull_low)`; reading `self.sda` gives the level on the wire, so the
master sees acknowledgements, data from the sensor and clock stretching (a slave
holding SCL low).

`I2cMaster` executes one command at a time - START (or repeated start), WRITE a byte,
READ a byte, STOP - and `TempSensor` runs a small program from a ROM: point the
sensor at its temperature register, read two bytes, repeat.

    py2verilog compile examples/i2c_temperature.py -o i2c.v
    py2verilog pins examples/i2c_temperature.py -o basys3.xdc    # Pmod TMP on JB
"""

from enum import IntEnum

from py2verilog import (
    Bool,
    InOut,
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
    tristate,
)  # fmt: skip


class I2cCmd(IntEnum):
    START = 0
    WRITE = 1
    READ = 2
    STOP = 3


class I2cMaster(Module):
    """Pulse `go` with a command while `ready`; results appear when `ready` returns."""

    CLK_HZ: Param = 100_000_000
    I2C_HZ: Param = 100_000
    QUARTER: Param = max(1, CLK_HZ // (4 * I2C_HZ))  # a quarter of an SCL period

    go: Input[Bool]
    cmd: Input[I2cCmd]
    wdata: Input[UInt[8]]  # WRITE: the byte to send
    nack: Input[Bool]  # READ: 1 to answer the byte with NACK (the last byte of a read)
    ready: Output[Bool]
    rdata: Output[UInt[8]] = 0
    acked: Output[Bool] = 0  # WRITE: the slave acknowledged
    scl: InOut[Bool]
    sda: InOut[Bool]

    busy: Reg[Bool] = 0
    op: Reg[I2cCmd] = I2cCmd.STOP
    phase: Reg[UInt[2]] = 0
    bitpos: Reg[UInt[4]] = 0
    tx: Reg[UInt[9]] = 0  # bits to send, MSB first; 1 = release SDA
    rx: Reg[UInt[9]] = 0  # bits sampled while SCL was high
    timer: Reg[UInt[clog2(QUARTER + 1)]] = 0
    scl_low: Reg[Bool] = 0
    sda_low: Reg[Bool] = 0

    @comb
    def pads(self):
        self.scl = tristate(0, self.scl_low)
        self.sda = tristate(0, self.sda_low)
        self.ready = not self.busy

    @seq
    def run(self):
        if not self.busy:
            if self.go:
                self.busy = 1
                self.op = self.cmd
                self.phase = 0
                self.bitpos = 0
                self.timer = self.QUARTER - 1
                if self.cmd == I2cCmd.READ:
                    self.tx = cat(UInt[8](0xFF), self.nack)  # release SDA, then (N)ACK
                else:
                    self.tx = cat(self.wdata, 1)  # the data, then release SDA for the ACK
        elif self.timer != 0:
            self.timer = self.timer - 1
        else:
            self.timer = self.QUARTER - 1
            advance = True
            finished = False
            match self.op:
                case I2cCmd.START:  # SDA falls while SCL is high
                    match self.phase:
                        case 0:
                            self.sda_low = 0
                        case 1:
                            self.scl_low = 0
                        case 2:
                            if self.scl:
                                self.sda_low = 1
                            else:
                                advance = False  # clock stretching: wait for SCL
                        case _:
                            self.scl_low = 1
                            finished = True
                case I2cCmd.STOP:  # SDA rises while SCL is high
                    match self.phase:
                        case 0:
                            self.sda_low = 1
                        case 1:
                            self.scl_low = 0
                        case 2:
                            if self.scl:
                                self.sda_low = 0
                            else:
                                advance = False
                        case _:
                            finished = True
                case _:  # WRITE / READ: nine bits, the ninth is the acknowledgement
                    match self.phase:
                        case 0:
                            self.sda_low = not self.tx[8]
                        case 1:
                            self.scl_low = 0
                        case 2:
                            if self.scl:
                                self.rx = cat(self.rx[0:8], self.sda)
                            else:
                                advance = False
                        case _:
                            self.scl_low = 1
                            self.tx = self.tx << 1
                            self.bitpos = self.bitpos + 1
                            finished = self.bitpos == 8
            if advance:
                self.phase = self.phase + 1
            else:
                self.timer = 0
            if finished:
                self.busy = 0
                if self.op == I2cCmd.READ:
                    self.sda_low = 0
                    self.rdata = self.rx[1:9]
                elif self.op == I2cCmd.WRITE:
                    self.sda_low = 0
                    self.acked = not self.rx[0]


SENSOR = 0x48  # TMP102 / LM75 with A0 tied to ground
# (command << 9) | (nack << 8) | byte
PROGRAM = (
    I2cCmd.START << 9,
    I2cCmd.WRITE << 9 | SENSOR << 1,  # address + write
    I2cCmd.WRITE << 9 | 0x00,  # register pointer: temperature
    I2cCmd.START << 9,  # repeated start
    I2cCmd.WRITE << 9 | SENSOR << 1 | 1,  # address + read
    I2cCmd.READ << 9,  # MSB, ACK
    I2cCmd.READ << 9 | 1 << 8,  # LSB, NACK
    I2cCmd.STOP << 9,
)


class TempSensor(Module):
    """Reads the temperature (1/16 degree C steps) every `PERIOD` cycles."""

    CLK_HZ: Param = 100_000_000
    I2C_HZ: Param = 100_000
    PERIOD: Param = CLK_HZ // 4  # 4 readings per second

    temperature: Output[UInt[12]] = 0  # 12-bit two's complement, 0.0625 C per step
    ok: Output[Bool] = 0  # the sensor acknowledged its address on the last reading
    scl: InOut[Bool]
    sda: InOut[Bool]

    pc: Reg[UInt[clog2(len(PROGRAM) + 1)]] = 0
    issued: Reg[Bool] = 0
    msb: Reg[UInt[8]] = 0
    pause: Reg[UInt[clog2(PERIOD + 1)]] = 0
    all_acked: Reg[Bool] = 1
    go: Wire[Bool]
    ready: Wire[Bool]
    rdata: Wire[UInt[8]]
    acked: Wire[Bool]

    @comb
    def control(self):  # issue the next command once the master is idle
        self.go = self.ready and not self.issued and self.pause == 0

    @comb
    def bus(self):
        step = PROGRAM[self.pc]
        self.ready, self.rdata, self.acked = I2cMaster(
            CLK_HZ=self.CLK_HZ, I2C_HZ=self.I2C_HZ,
            go=self.go, cmd=step[9:11], wdata=step[0:8], nack=step[8],
            scl=self.scl, sda=self.sda,
        )  # fmt: skip

    @seq
    def sequence(self):
        if self.pause != 0:
            self.pause = self.pause - 1
        elif self.go:
            self.issued = 1
        elif self.issued and self.ready:  # the command has finished
            self.issued = 0
            step = PROGRAM[self.pc]
            if step[9:11] == I2cCmd.WRITE:
                self.all_acked = self.all_acked and self.acked
            if self.pc == 5:
                self.msb = self.rdata
            if self.pc == 6:
                self.temperature = cat(self.msb, self.rdata[4:8])
            if self.pc == len(PROGRAM) - 1:
                self.pc = 0
                self.pause = self.PERIOD
                self.ok = self.all_acked
                self.all_acked = 1
            else:
                self.pc = self.pc + 1


# fmt: off
PINS = {
    "clk": pin("W5", clock_mhz=100),
    "rst": pin("U18"),
    "temperature": pin([
        "U16", "E19", "U19", "V19", "W18", "U15", "U14", "V14", "V13", "V3", "W3", "U3",
    ]),
    "ok": pin("L1"),
    "scl": pin("B15", pull="up"),  # Pmod JB 3
    "sda": pin("B16", pull="up"),  # Pmod JB 4
}
# fmt: on
PINS_IO = "LVCMOS33"
