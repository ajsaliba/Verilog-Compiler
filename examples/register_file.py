"""Memories: `Mem[T, depth]` becomes `reg [..] mem [0:depth-1]` with a write port in @seq."""

from py2verilog import Bool, Input, Mem, Module, Output, UInt, Wire, comb, seq

DEPTH = 8


class RegisterFile(Module):
    """Two asynchronous read ports, one synchronous write port; register 0 reads as zero."""

    we: Input[Bool]
    waddr: Input[UInt[3]]
    wdata: Input[UInt[16]]
    raddr_a: Input[UInt[3]]
    raddr_b: Input[UInt[3]]
    rdata_a: Output[UInt[16]]
    rdata_b: Output[UInt[16]]
    same: Wire[Bool]

    regs: Mem[UInt[16], DEPTH]

    @seq
    def write(self):
        if self.we and self.waddr != 0:
            self.regs[self.waddr] = self.wdata

    @comb
    def read(self):
        self.same = self.raddr_a == self.raddr_b
        self.rdata_a = 0 if self.raddr_a == 0 else self.regs[self.raddr_a]
        self.rdata_b = (
            self.rdata_a if self.same else (0 if self.raddr_b == 0 else self.regs[self.raddr_b])
        )
