"""A finite state machine: enum-typed state register, `match` on the state."""

from enum import IntEnum

from py2verilog import AsyncReset, Bool, Clock, Input, Module, Output, Reg, UInt, comb, seq


class Light(IntEnum):
    RED = 0
    GREEN = 1
    YELLOW = 2


GREEN_TIME = 5
YELLOW_TIME = 2
RED_TIME = 4


class TrafficLight(Module):
    clk: Clock
    arst: AsyncReset  # explicit asynchronous, active-high reset port

    car_waiting: Input[Bool]
    light: Output[Light]
    walk: Output[Bool]

    state: Reg[Light] = Light.RED
    timer: Reg[UInt[4]] = 0

    @seq
    def step(self):
        if self.timer != 0:
            self.timer = self.timer - 1
        else:
            match self.state:
                case Light.RED:
                    if self.car_waiting:
                        self.state = Light.GREEN
                        self.timer = GREEN_TIME - 1
                case Light.GREEN:
                    self.state = Light.YELLOW
                    self.timer = YELLOW_TIME - 1
                case Light.YELLOW:
                    self.state = Light.RED
                    self.timer = RED_TIME - 1

    @comb
    def drive(self):
        self.light = self.state
        self.walk = self.state == Light.RED and self.timer != 0
