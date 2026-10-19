"""Functional behaviour of the examples, checked with the IR simulator against Python."""

import random

import pytest

from py2verilog.sim import SimulationError, Simulator

from conftest import example, sim_of

rng = random.Random(1234)


def sim(name: str, top: str) -> Simulator:
    return Simulator(example(name, top).design, top)


def test_adder_matches_python():
    s = sim("adder", "adder")
    for _ in range(200):
        a, b = rng.randrange(256), rng.randrange(256)
        assert s(a=a, b=b)["out"] == a + b


def test_add_sub():
    s = sim("adder", "add_sub")
    assert s(a=10, b=3, sub=1) == {"result": 7, "carry": 0}
    assert s(a=3, b=10, sub=1) == {"result": (3 - 10) & 0xFF, "carry": 1}
    assert s(a=200, b=100, sub=0) == {"result": 44, "carry": 1}


@pytest.mark.parametrize(
    ("op", "fn"),
    [
        (0, lambda a, b: a + b),
        (1, lambda a, b: a - b),
        (2, lambda a, b: a & b),
        (3, lambda a, b: a | b),
        (4, lambda a, b: a ^ b),
        (5, lambda a, b: a << 1),
        (6, lambda a, b: a >> 1),
        (7, lambda a, b: b),
    ],
)
def test_alu(op, fn):
    s = sim("alu", "alu")
    for _ in range(50):
        a, b = rng.randrange(256), rng.randrange(256)
        wide = fn(a, b) & 0x1FF
        out = s(op=op, a=a, b=b)
        assert out["y"] == wide & 0xFF
        assert out["zero"] == int(wide & 0xFF == 0)
        assert out["carry"] == wide >> 8


def test_popcount_and_priority_encoder():
    pc = sim("bit_tricks", "popcount")
    pe = sim("bit_tricks", "priority_encoder")
    for x in range(256):
        assert pc(x=x)["out"] == bin(x).count("1")
        out = pe(req=x)
        assert out["valid"] == int(x != 0)
        assert out["index"] == (x.bit_length() - 1 if x else 0)


def test_bit_reverse_parity_and_gray():
    br = sim("bit_tricks", "bit_reverse")
    gc = sim("bit_tricks", "gray_code")
    for x in range(256):
        out = br(x=x)
        assert out["rev"] == int(f"{x:08b}"[::-1], 2)
        assert out["par"] == bin(x).count("1") % 2
        g = gc(b=x)
        assert g["gray"] == x ^ (x >> 1)
        assert g["back"] == x


def test_counter_sequence():
    s = sim("counter", "Counter")
    s.reset()
    assert s.peek("count") == 0
    s.poke("en", 1)
    s.poke("up", 1)
    s.step(5)
    assert s.peek("count") == 5
    s.poke("up", 0)
    s.step(6)
    assert s.peek("count") == 255
    assert s.peek("wrapped") == 0
    s.poke("load", 1)
    s.poke("value", 255)
    s.step()
    s.poke("load", 0)
    s.poke("up", 1)
    assert s.peek("wrapped") == 1
    s.step()
    assert s.peek("count") == 0


def test_traffic_light_cycle():
    s = sim("traffic_light", "TrafficLight")
    s.poke("arst", 1)
    s.poke("arst", 0)
    assert s.peek("light") == 0  # RED
    s.step(3)
    assert s.peek("light") == 0  # stays red without cars
    s.poke("car_waiting", 1)
    s.step()
    assert s.peek("light") == 1  # GREEN
    seen = []
    for _ in range(12):
        s.step()
        seen.append(s.peek("light"))
    assert seen[:5] == [1, 1, 1, 1, 2]  # green for 5 cycles, then yellow
    assert 0 in seen


def test_async_reset_is_immediate():
    s = sim("traffic_light", "TrafficLight")
    s.poke("car_waiting", 1)
    s.step(2)
    assert s.peek("light") == 1
    s.poke("arst", 1)  # no clock edge needed
    assert s.peek("light") == 0


def test_register_file():
    s = sim("register_file", "RegisterFile")
    s.poke("we", 1)
    for addr in range(8):
        s.poke("waddr", addr)
        s.poke("wdata", 1000 + addr)
        s.step()
    s.poke("we", 0)
    for addr in range(8):
        s.poke("raddr_a", addr)
        s.poke("raddr_b", 7 - addr)
        assert s.peek("rdata_a") == (0 if addr == 0 else 1000 + addr)
        assert s.peek("rdata_b") == (0 if addr == 7 else 1000 + 7 - addr)


def test_ripple_carry_adder():
    s = sim("ripple_carry", "ripple_carry_adder")
    for a in range(16):
        for b in range(16):
            for cin in (0, 1):
                total = a + b + cin
                assert s(a=a, b=b, cin=cin) == {"sum": total & 0xF, "cout": total >> 4}


def test_signed_math():
    mac = sim("signed_math", "mac")
    clamp = sim("signed_math", "clamp_abs")
    mixed = sim("signed_math", "mixed")
    for _ in range(300):
        a, b, acc = rng.randint(-128, 127), rng.randint(-128, 127), rng.randint(-32768, 32767)
        assert mac(a=a, b=b, acc=acc)["out"] == acc + a * b
        lo, hi = sorted((rng.randint(-128, 127), rng.randint(-128, 127)))
        assert clamp(x=a, lo=lo, hi=hi) == {"clamped": min(max(a, lo), hi), "magnitude": abs(a)}
        u = rng.randrange(256)
        out = mixed(u=u, s=a)
        assert out == {"total": u + a, "bigger": int(u > a), "low": (u + a) & 0xF}


def test_poke_errors():
    s = sim("adder", "adder")
    with pytest.raises(SimulationError):
        s.poke("nope", 1)
    with pytest.raises(SimulationError):
        s.poke("out", 1)
    with pytest.raises(SimulationError):
        s.step()


def test_seq_locals_and_tuple_swap():
    s = sim_of(
        """
        class Swapper(Module):
            go: Input[Bool]
            x: Output[UInt[4]]
            y: Output[UInt[4]]
            a: Reg[UInt[4]] = 1
            b: Reg[UInt[4]] = 2
            total: Reg[UInt[5]] = 0

            @seq
            def tick(self):
                s = self.a + self.b
                if self.go:
                    self.a, self.b = self.b, self.a
                self.total = s

            @comb
            def out(self):
                self.x = self.a
                self.y = self.total
        """,
        "Swapper",
    )
    s.reset()
    s.poke("go", 1)
    s.step()
    assert (s.peek("x"), s.peek("y")) == (2, 3)
    s.step()
    assert s.peek("x") == 1


def test_registered_output_and_bit_writes():
    s = sim_of(
        """
        class Shift(Module):
            d: Input[Bool]
            q: Output[UInt[4]] = 0

            @seq
            def shift(self):
                self.q = cat(self.q[0:3], self.d)
        """,
        "Shift",
    )
    s.reset()
    for bit in (1, 0, 1, 1):
        s.poke("d", bit)
        s.step()
    assert s.peek("q") == 0b1011
