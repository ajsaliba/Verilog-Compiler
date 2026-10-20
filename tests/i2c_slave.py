"""A behavioural I2C slave for the simulator: a TMP102-style temperature sensor.

It watches the resolved SCL / SDA pads of a simulated design every clock cycle and
answers through the external drivers of the pads (1 = released, 0 = pulled low).
"""

from __future__ import annotations

from py2verilog.sim import Simulator


class Tmp102:
    def __init__(self, sim: Simulator, address: int = 0x48, value: tuple[int, int] = (0x19, 0x40),
                 stretch: int = 0) -> None:  # fmt: skip
        self.sim, self.address, self.value = sim, address, value
        self.stretch = stretch  # cycles to hold SCL low after the first address byte
        self.prev = (1, 1)
        self.mode = "idle"  # idle | addr | write | read | ignore
        self.k = 0  # falling SCL edges since the start of the current byte
        self.shift = 0
        self.byte = 0
        self.sent = 0  # bytes sent in this read
        self.master_ack = False
        self.sda = 1
        self.scl = 1
        self.hold = 0
        self.pointer: int | None = None
        self.log: list[str] = []

    def drive(self) -> None:
        self.sim.set("sda", self.sda)
        self.sim.set("scl", 0 if self.hold else 1)

    def step(self) -> None:
        """Advance one clock cycle, then react to what the master did."""
        self.sim.step()
        if self.hold:
            self.hold -= 1
        scl, sda = self.sim.peek("scl"), self.sim.peek("sda")
        pscl, psda = self.prev
        self.prev = (scl, sda)
        if pscl and scl and psda and not sda:
            self.log.append("S")
            # SCL falls once more to end the START condition: that edge starts the byte.
            self.mode, self.k, self.shift, self.sda = "addr", -1, 0, 1
        elif pscl and scl and not psda and sda:
            self.log.append("P")
            self.mode, self.sda = "idle", 1
        elif not pscl and scl and self.mode != "idle":
            if self.k < 8 and self.mode in ("addr", "write"):
                self.shift = (self.shift << 1) | sda
            elif self.k == 8 and self.mode == "read":
                self.master_ack = sda == 0
        elif pscl and not scl and self.mode != "idle":
            self.falling()
        self.drive()

    def falling(self) -> None:
        self.k += 1
        if self.k == 8:
            if self.mode == "addr":
                ok = self.shift >> 1 == self.address
                self.sda = 0 if ok else 1
                self.log.append(f"A{self.shift:02x}{'+' if ok else '-'}")
                if ok and self.stretch:
                    self.hold, self.stretch = self.stretch, 0
            elif self.mode == "write":
                self.sda = 0
                self.log.append(f"W{self.shift:02x}")
                self.pointer = self.shift
            else:
                self.sda = 1  # release SDA for the master's (N)ACK
        elif self.k == 9:
            self.k = 0
            if self.mode == "addr":
                if self.sda == 0:
                    self.mode = "read" if self.shift & 1 else "write"
                    self.sent = 0
                else:
                    self.mode = "ignore"
            elif self.mode == "read":
                self.log.append(f"R{self.byte:02x}{'a' if self.master_ack else 'n'}")
                if not self.master_ack:
                    self.mode = "ignore"
            self.shift = 0
            self.sda = 1
            if self.mode == "read":
                self.byte = self.value[min(self.sent, len(self.value) - 1)]
                self.sent += 1
                self.sda = (self.byte >> 7) & 1
        elif self.mode == "read" and self.k < 8:
            self.sda = (self.byte >> (7 - self.k)) & 1
