"""Sequential logic: a Module subclass with registers, @seq and @comb methods."""

from py2verilog import Bool, Input, Module, Output, Reg, UInt, comb, seq


class Counter(Module):
    """An up/down counter with enable, synchronous load and wrap detection."""

    en: Input[Bool]
    up: Input[Bool]
    load: Input[Bool]
    value: Input[UInt[8]]
    count: Output[UInt[8]]
    wrapped: Output[Bool]

    state: Reg[UInt[8]] = 0  # reset value -> implicit synchronous `rst`

    @seq
    def tick(self):
        if self.load:
            self.state = self.value
        elif self.en:
            if self.up:
                self.state = self.state + 1
            else:
                self.state = self.state - 1

    @comb
    def outputs(self):
        self.count = self.state
        self.wrapped = (
            self.en
            and not self.load
            and ((self.up and self.state == 255) or (not self.up and self.state == 0))
        )
