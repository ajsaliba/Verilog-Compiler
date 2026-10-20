"""PWM: a breathing LED with gamma correction and a hobby-servo pulse generator.

* `Pwm` compares a free-running counter with the duty cycle.
* `GAMMA` (a 256-entry ROM computed by a comprehension) makes the brightness ramp
  look even to the eye: perceived brightness is far from linear in duty cycle.
* `Servo` sends a 1.0-2.0 ms pulse every 20 ms; `PULSE_US` maps 0-180 degrees to
  the pulse width without any divider in the hardware.

    py2verilog compile examples/pwm.py -o pwm.v
    py2verilog pins examples/pwm.py -o basys3.xdc
"""

from py2verilog import Bool, Input, Module, Output, Param, Reg, UInt, clog2, comb, pin, seq

GAMMA = tuple((i * i + 254) // 255 for i in range(256))  # gamma 2.0, 0 -> 0, 255 -> 255
PULSE_US = tuple(1000 + angle * 1000 // 180 for angle in range(181))  # degrees -> us


class Pwm(Module):
    duty: Input[UInt[8]]  # 0 = off ... 255 = almost always on
    out: Output[Bool]
    counter: Reg[UInt[8]] = 0

    @seq
    def count(self):
        self.counter = self.counter + 1

    @comb
    def compare(self):
        self.out = self.counter < self.duty


class Breathing(Module):
    """Fades an LED in and out (about 2 s per breath at 100 MHz)."""

    STEP_DIV: Param = 390_625  # 100 MHz / 390625 = 256 brightness steps per second

    led: Output[Bool]
    prescale: Reg[UInt[clog2(STEP_DIV)]] = 0
    level: Reg[UInt[8]] = 0
    rising: Reg[Bool] = 1

    @seq
    def ramp(self):
        if self.prescale == self.STEP_DIV - 1:
            self.prescale = 0
            if self.rising:
                self.level = self.level + 1
                self.rising = self.level != 254
            else:
                self.level = self.level - 1
                self.rising = self.level == 1
        else:
            self.prescale = self.prescale + 1

    @comb
    def drive(self):
        self.led = Pwm(duty=GAMMA[self.level])


class Servo(Module):
    """Positions a hobby servo: `angle` in degrees (values above 180 are clamped)."""

    CYCLES_PER_US: Param = 100  # 100 MHz

    angle: Input[UInt[8]]
    pulse: Output[Bool] = 0
    prescale: Reg[UInt[clog2(CYCLES_PER_US)]] = 0
    us: Reg[UInt[15]] = 0  # position in the 20 ms frame

    @seq
    def run(self):
        if self.prescale == self.CYCLES_PER_US - 1:
            self.prescale = 0
            self.us = 0 if self.us == 19_999 else self.us + 1
        else:
            self.prescale = self.prescale + 1
        width = PULSE_US[min(self.angle, 180)]
        self.pulse = self.us < width


class PwmDemo(Module):
    sw: Input[UInt[8]]  # servo angle
    led: Output[Bool]
    servo: Output[Bool]

    @comb
    def wiring(self):
        self.led = Breathing()
        self.servo = Servo(angle=self.sw)


PINS = {
    "clk": pin("W5", clock_mhz=100),
    "rst": pin("U18"),
    "sw": pin(["V17", "V16", "W16", "W17", "W15", "V15", "W14", "W13"]),
    "led": pin("U16"),
    "servo": pin("K17"),  # Pmod JC 1
}
PINS_IO = "LVCMOS33"
