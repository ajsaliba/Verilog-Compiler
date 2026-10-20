"""The peripheral examples (displays, IR, UART, I2C, keyboards, LEDs, ...) speak their
protocols correctly: each is simulated with small timing parameters and its output
decoded in Python. test_iverilog.py separately checks the Verilog of every module.
"""

import itertools
import random
import runpy

import pytest

from i2c_slave import Tmp102
from py2verilog.compiler import compile_file, compile_source
from py2verilog.sim import Simulator

from conftest import EXAMPLES

NEW_EXAMPLES = [
    "buzzer", "debounce", "hdmi", "i2c_temperature", "ir_nec", "keypad", "lcd_hd44780",
    "ps2_keyboard", "pwm", "rotary_encoder", "seven_segment", "tft_st7789", "uart", "vga",
    "vga_text", "ws2812",
]  # fmt: skip


def small(name: str, top: str, **params: int) -> Simulator:
    r = compile_file(EXAMPLES / f"{name}.py", top=top, params=params or None)
    sim = Simulator(r.design)
    return sim


def with_wrapper(name: str, wrapper: str, top: str) -> Simulator:
    src = (EXAMPLES / f"{name}.py").read_text(encoding="utf-8") + wrapper
    return Simulator(compile_source(src, f"{name}_test.py", top=top).design)


@pytest.mark.parametrize("name", NEW_EXAMPLES)
def test_examples_are_plain_python(name):
    """Scripts import and run as ordinary Python (the DSL names exist at run time)."""
    runpy.run_path(str(EXAMPLES / f"{name}.py"), run_name="example")


@pytest.mark.parametrize("name", NEW_EXAMPLES)
def test_examples_have_board_pins(name):
    from py2verilog.pins import board_pins

    r = compile_file(EXAMPLES / f"{name}.py")
    if name == "hdmi":
        assert r.program is not None and r.program.pins_node is None  # board specific
        return
    assert r.program is not None
    assert board_pins(r.program, r.design.top)


# ---------------------------------------------------------------- UART


ECHO = """
class Echo4(Module):
    rx: Input[Bool]
    tx: Output[Bool]

    @comb
    def link(self):
        byte, got, _e = UartRx(CLKS_PER_BIT=4, rx=self.rx)
        self.tx, _b = UartTx(CLKS_PER_BIT=4, send=got, data=byte)
"""


def test_uart_echo():
    sim = with_wrapper("uart", ECHO, "Echo4")
    sim.poke("rx", 1)
    sim.reset(2)
    trace = []

    def tick():
        sim.step()
        trace.append(sim.peek("tx"))

    sent = [0x55, 0xA3, 0x00, 0xFF, 0x0F]
    for b in sent:
        for bit in [0] + [(b >> i) & 1 for i in range(8)] + [1]:
            sim.poke("rx", bit)
            for _ in range(4):
                tick()
        for _ in range(12):
            tick()
    for _ in range(60):  # let the last echo finish
        tick()
    out, i = [], 1
    while i < len(trace) - 40:
        if trace[i - 1] == 1 and trace[i] == 0:
            bits = [trace[i + 2 + 4 * k] for k in range(10)]
            assert bits[0] == 0 and bits[9] == 1
            out.append(sum(b << k for k, b in enumerate(bits[1:9])))
            i += 40
        else:
            i += 1
    assert out == sent


def test_uart_rx_rejects_glitch_and_flags_framing():
    sim = small("uart", "UartRx", CLKS_PER_BIT=8)
    sim.poke("rx", 1)
    sim.reset()
    sim.poke("rx", 0)
    sim.step(2)  # shorter than half a bit
    sim.poke("rx", 1)
    sim.step(40)
    assert sim.peek("valid") == 0 and sim.peek("frame_error") == 0
    for bit in [0] + [1] * 8 + [0]:  # stop bit missing
        sim.poke("rx", bit)
        sim.step(8)
    sim.poke("rx", 1)
    errors = 0
    for _ in range(10):
        sim.step()
        errors += sim.peek("frame_error")
    assert errors


# ----------------------------------------------------------------- VGA


def test_vga_timing_small_mode():
    sim = small("vga", "VgaTiming", H_ACTIVE=8, H_FRONT=2, H_SYNC=3, H_BACK=1, V_ACTIVE=4,
                V_FRONT=1, V_SYNC=2, V_BACK=1)  # fmt: skip
    sim.poke("tick", 1)
    sim.reset()
    rows = []
    for _ in range(8):
        row = ""
        for _ in range(14):
            o = sim.outputs()
            row += "A" if o["active"] else "h" if not o["hsync"] else "v" if not o["vsync"] else "."
            sim.step()
        rows.append(row)
    assert rows == ["AAAAAAAA..hhh."] * 4 + ["..........hhh."] + ["vvvvvvvvvvhhhv"] * 2 + [
        "..........hhh."
    ]


def test_vga_full_line_period():
    sim = small("vga", "VgaTiming")
    sim.poke("tick", 1)
    sim.reset()
    falls, prev = [], 1
    for c in range(1700):
        hs = sim.peek("hsync")
        if prev and not hs:
            falls.append(c)
        prev = hs
        sim.step()
    assert falls == [656, 656 + 800]


def test_vga_text_draws_the_banner():
    sim = small("vga_text", "TextMode", DIV=1)
    sim.reset()
    lines = []
    for _ in range(4):
        row = ""
        for _ in range(800):
            row += "#" if sim.peek("green") else "."
            sim.step()
        lines.append(row[3 : 3 + 640])  # three pipeline stages
    glyph_p = ["####.", "####.", "#...#", "#...#"]  # rows 0, 0, 1, 1 of "P", doubled
    for y, expected in enumerate(glyph_p):
        assert lines[y][1:6] == expected
    assert lines[0][8 + 1 : 8 + 6] == "#...#"  # "Y"


# ----------------------------------------------------------------- HDMI


def tmds_reference(stream):
    cnt, out = 0, []
    control = (0b1101010100, 0b0010101011, 0b0101010100, 0b1010101011)
    for d, c, de in stream:
        if not de:
            cnt = 0
            out.append(control[c])
            continue
        n1d = bin(d).count("1")
        xnor = n1d > 4 or (n1d == 4 and d & 1 == 0)
        q = [d & 1]
        for i in range(1, 8):
            b = q[i - 1] ^ ((d >> i) & 1)
            q.append(1 - b if xnor else b)
        q.append(0 if xnor else 1)
        n1 = sum(q[:8])
        n0 = 8 - n1
        word = sum(b << i for i, b in enumerate(q[:8]))
        inv = ~word & 0xFF
        if cnt == 0 or n1 == n0:
            top, low = (0b01, word) if q[8] else (0b10, inv)
            cnt += (n1 - n0) if q[8] else (n0 - n1)
        elif (cnt > 0 and n1 > n0) or (cnt < 0 and n0 > n1):
            top, low = 0b10 | q[8], inv
            cnt += 2 * q[8] + (n0 - n1)
        else:
            top, low = q[8], word
            cnt += -2 * (1 - q[8]) + (n1 - n0)
        out.append(top << 8 | low)
    return out


def test_tmds_encoder_matches_dvi_spec():
    sim = small("hdmi", "TmdsEncoder")
    sim.reset()
    rng = random.Random(5)
    stream = [(rng.randrange(256), rng.randrange(4), int(rng.random() > 0.2)) for _ in range(2000)]
    stream += [(0x00, 0, 1)] * 20 + [(0xFF, 0, 1)] * 20  # long runs exercise the disparity
    got = []
    for d, c, de in stream:
        sim.poke_many({"data": d, "ctrl": c, "de": de})
        sim.step()
        got.append(sim.peek("code"))
    assert got == tmds_reference(stream)


def test_tmds_serializer_sends_lsb_first():
    sim = small("hdmi", "TmdsSerializer")
    sim.reset()
    sim.poke("word", 0b1100101011)
    bits = []
    for _ in range(30):
        sim.step()
        bits.append(sim.peek("serial"))
    start = bits.index(1)  # first symbol bit after loading
    symbol = bits[start : start + 10]
    assert sum(b << i for i, b in enumerate(symbol)) == 0b1100101011


def test_hdmi_outputs_are_differential():
    sim = small("hdmi", "Hdmi")
    sim.reset()
    for _ in range(50):
        sim.step(clock="clk_tmds")
        sim.step()
        assert sim.peek("tmds_p") ^ sim.peek("tmds_n") == 0xF


# --------------------------------------------------------- character LCD


def test_lcd_hd44780_sequence():
    sim = small("lcd_hd44780", "Hd44780", CLK_HZ=100_000)
    sim.poke("value", 0xBEEF)
    sim.reset()
    events, prev = [], 0
    for _ in range(9000):
        sim.step()
        e = sim.peek("lcd_e")
        if prev and not e:
            events.append((sim.peek("lcd_rs"), sim.peek("lcd_db")))
        prev = e
    assert events[:4] == [(0, 3), (0, 3), (0, 3), (0, 2)]  # 8-bit resets, then 4-bit mode
    rest = events[4:]
    data = [(rest[i][0], rest[i][1] << 4 | rest[i + 1][1]) for i in range(0, len(rest) - 1, 2)]
    assert [b for _, b in data[:5]] == [0x28, 0x0C, 0x06, 0x01, 0x80]
    text = "".join(chr(b) if rs else f"<{b:02x}>" for rs, b in data[5:])
    assert text.startswith("Hello from FPGA!<c0>py2verilog: <cc>BEEF<cc>BEEF")
    assert sim.peek("ready") == 1 and sim.peek("lcd_rw") == 0


def test_lcd_enable_pulse_timing():
    sim = small("lcd_hd44780", "Hd44780", CLK_HZ=4_000_000)  # T_E = 4 cycles
    sim.reset()
    highs, run = [], 0
    for _ in range(200_000):
        sim.step()
        if sim.peek("lcd_e"):
            run += 1
        elif run:
            highs.append(run)
            run = 0
            if len(highs) > 5:
                break
    assert highs and all(h == 4 for h in highs)


# ---------------------------------------------------------------- TFT


def test_st7789_spi_stream():
    sim = small("tft_st7789", "St7789", CLK_HZ=20_000, SPI_HZ=10_000)
    sim.reset()
    got, bits, prev = [], [], 0
    for _ in range(12000):
        sim.step()
        sclk = sim.peek("tft_sclk")
        if sclk and not prev and not sim.peek("tft_cs"):
            bits.append(sim.peek("tft_mosi"))
            if len(bits) == 8:
                got.append((sim.peek("tft_dc"), sum(b << (7 - i) for i, b in enumerate(bits))))
                bits = []
        prev = sclk
    text = " ".join(("D" if dc else "C") + f"{b:02x}" for dc, b in got[:20])
    assert text == (
        "C01 C11 C3a D55 C36 D00 C2a D00 D00 D00 Def C2b D00 D00 D00 Def C21 C13 C29 C2c"
    )
    pixels = got[20:]
    assert all(dc for dc, _ in pixels) and len(pixels) > 100
    assert pixels[16] == (1, 0x08) and pixels[17] == (1, 0x01)  # x = 8: red 1, blue 1
    assert sim.peek("tft_rst") == 1 and sim.peek("tft_bl") == 1


# ----------------------------------------------------------------- IR


LOOP = """
class Loop(Module):
    send: Input[Bool]
    address: Input[UInt[8]]
    command: Input[UInt[8]]
    got_address: Output[UInt[16]]
    got_command: Output[UInt[8]]
    valid: Output[Bool]
    repeat_code: Output[Bool]
    busy: Output[Bool]

    @comb
    def link(self):
        _led, env, self.busy = NecTransmitter(
            TICK_DIV=1, send=self.send, address=self.address, command=self.command
        )
        self.got_address, self.got_command, self.valid, self.repeat_code = NecReceiver(
            TICK_DIV=1, ir=not env
        )
"""


def test_nec_transmitter_to_receiver():
    sim = with_wrapper("ir_nec", LOOP, "Loop")
    sim.reset()
    for addr, cmd in ((0x00, 0x45), (0x12, 0xA7), (0xFF, 0x00)):
        sim.poke_many({"address": addr, "command": cmd, "send": 1})
        sim.step()
        sim.poke("send", 0)
        got = None
        for _ in range(4000):
            sim.step()
            if sim.peek("valid"):
                got = (sim.peek("got_address"), sim.peek("got_command"))
            if got and not sim.peek("busy"):
                break
        assert got == ((~addr & 0xFF) << 8 | addr, cmd)


def nec_pulses(address, command, jitter, rng):
    """(level of the receiver output, ticks): a frame, a repeat code and silence."""

    def j(n):
        return max(1, round(n * (1 + rng.uniform(-jitter, jitter))))

    frame = [(0, j(256)), (1, j(128))]
    word = address | (~address & 0xFF) << 8 | command << 16 | (~command & 0xFF) << 24
    for i in range(32):
        frame += [(0, j(16)), (1, j(48 if word >> i & 1 else 16))]
    frame += [(0, j(16)), (1, 1500)]
    frame += [(0, j(256)), (1, j(64)), (0, j(16)), (1, 600)]  # repeat code
    return frame


def test_nec_receiver_with_jitter_and_repeat():
    sim = small("ir_nec", "NecReceiver", TICK_DIV=1)
    sim.poke("ir", 1)
    sim.reset()
    rng = random.Random(3)
    valid, repeats = [], 0
    for level, ticks in nec_pulses(0x5A, 0x3C, 0.15, rng):
        sim.poke("ir", level)
        for _ in range(ticks):
            sim.step()
            if sim.peek("valid"):
                valid.append((sim.peek("address"), sim.peek("command")))
            repeats += sim.peek("repeat_code")
    assert valid == [(0xA55A, 0x3C)]
    assert repeats == 1


def test_nec_receiver_ignores_bad_frames():
    sim = small("ir_nec", "NecReceiver", TICK_DIV=1)
    sim.poke("ir", 1)
    sim.reset()
    for level, ticks in [(0, 120), (1, 128), (0, 16), (1, 2000)]:  # leader far too short
        sim.poke("ir", level)
        for _ in range(ticks):
            sim.step()
            assert not sim.peek("valid") and not sim.peek("repeat_code")


def test_nec_carrier_frequency():
    sim = small("ir_nec", "NecTransmitter", TICK_DIV=50, CARRIER_DIV=13)
    sim.reset()
    sim.poke_many({"address": 1, "command": 2, "send": 1})
    sim.step()
    sim.poke("send", 0)
    edges, prev = [], 0
    for c in range(600):
        sim.step()
        led = sim.peek("ir_led")
        if led and not prev:
            edges.append(c)
        prev = led
    assert {b - a for a, b in itertools.pairwise(edges)} == {26}


# ----------------------------------------------------------------- I2C


def test_i2c_reads_the_temperature_with_clock_stretching():
    sim = small("i2c_temperature", "TempSensor", CLK_HZ=400_000, PERIOD=2000)
    slave = Tmp102(sim, stretch=7)
    slave.drive()
    sim.reset()
    for _ in range(4000):
        slave.step()
    assert slave.log[:8] == ["S", "A90+", "W00", "S", "A91+", "R19a", "R40n", "P"]
    assert sim.peek("temperature") == 0x194  # 25.25 C
    assert sim.peek("ok") == 1


def test_i2c_reports_a_missing_device():
    sim = small("i2c_temperature", "TempSensor", CLK_HZ=400_000, PERIOD=500)
    slave = Tmp102(sim, address=0x49)  # nobody answers 0x48
    slave.drive()
    sim.reset()
    for _ in range(3000):
        slave.step()
    assert "A90-" in slave.log and sim.peek("ok") == 0


# ---------------------------------------------------- buttons, knobs, keys


def test_bcd_and_seven_segment_scan():
    sim = small("seven_segment", "DecimalCounter", TICK_DIV=2, REFRESH_DIV=1)
    sim.poke("pause", 0)
    sim.reset()
    sim.step(2 * 1234)
    sim.poke("pause", 1)
    segs = {}
    for _ in range(8):
        sim.step()
        segs[sim.peek("an")] = sim.peek("seg")
    digits = (0x3F, 0x06, 0x5B, 0x4F, 0x66)  # 0..4
    assert segs == {0b1110: ~digits[4] & 0x7F, 0b1101: ~digits[3] & 0x7F,
                    0b1011: ~digits[2] & 0x7F, 0b0111: ~digits[1] & 0x7F}  # fmt: skip


def test_debouncer_ignores_bounces():
    sim = small("debounce", "Debouncer", STABLE=10)
    sim.reset()
    rng = random.Random(2)
    presses = 0
    for level in (1, 0, 1):
        for _ in range(30):  # bouncing contact
            sim.poke("button", rng.randint(0, 1))
            sim.step()
            presses += sim.peek("pressed")
        sim.poke("button", level)
        for _ in range(20):
            sim.step()
            presses += sim.peek("pressed")
        assert sim.peek("level") == level
    assert presses == 2


def test_quadrature_counts_both_ways():
    sim = small("rotary_encoder", "QuadratureDecoder")
    sim.reset()
    seq = [(0, 0), (1, 0), (1, 1), (0, 1)]
    for a, b in seq * 3 + [(0, 0)]:  # three full cycles clockwise...
        sim.poke_many({"a": a, "b": b})
        sim.step(3)
    assert sim.peek("position") == 12
    for a, b in list(reversed(seq)) * 5:  # ...then five counter-clockwise
        sim.poke_many({"a": a, "b": b})
        sim.step(3)
    assert sim.peek("position") == 12 - 20


def test_keypad_scans_and_debounces():
    sim = small("keypad", "Keypad", SCAN_DIV=2, STABLE=2)
    sim.reset()

    def run(cycles, key=None):
        out = []
        for _ in range(cycles):
            rows = 0xF
            if key is not None and not (sim.peek("cols") >> key[0]) & 1:
                rows &= ~(1 << key[1])
            sim.poke("rows", rows)
            sim.step()
            if sim.peek("pressed"):
                out.append(sim.peek("key"))
        return out

    assert run(40) == []
    assert run(60, (1, 2)) == [0x8]
    assert run(40) == []
    assert run(60, (3, 3)) == [0xD]
    assert run(40) == [] and run(60, (0, 0)) == [0x1]


def ps2_frame(code):
    bits = [0] + [(code >> i) & 1 for i in range(8)] + [1 - bin(code).count("1") % 2, 1]
    return bits


def test_ps2_keyboard_make_and_break_codes():
    sim = small("ps2_keyboard", "Keyboard", TIMEOUT=200)
    sim.poke_many({"ps2_clk": 1, "ps2_data": 1})
    sim.reset()
    pressed = []

    def send(code, corrupt=False):
        bits = ps2_frame(code)
        if corrupt:
            bits[9] ^= 1  # bad parity
        for bit in bits:
            sim.poke("ps2_data", bit)
            sim.step(5)
            sim.poke("ps2_clk", 0)
            for _ in range(10):
                sim.step()
                if sim.peek("pressed"):
                    pressed.append(chr(sim.peek("ascii")))
            sim.poke("ps2_clk", 1)
            sim.step(5)
        sim.step(30)

    for code in (0x33, 0xF0, 0x33, 0x24, 0xF0, 0x24, 0x4B, 0xE0, 0x75, 0xF0, 0x4B):
        send(code)  # H, E, L, an extended key (up arrow)
    send(0x1C, corrupt=True)  # A with a parity error: dropped
    assert pressed == ["H", "E", "L"]


# ------------------------------------------------------------- LEDs, PWM


def test_ws2812_bit_timing():
    sim = small("ws2812", "Ws2812", CLK_HZ=20_000_000, LEDS=2)  # T0H 8, T1H 16, T_BIT 25
    sim.poke("colour", 0xF0_0F_81)
    sim.reset()
    highs, lows, run, level = [], [], 0, 0
    for _ in range(3500):
        sim.step()
        d = sim.peek("dout")
        if d == level:
            run += 1
        else:
            (highs if level else lows).append(run)
            level, run = d, 1
    bits = [1 if h == 16 else 0 for h in highs[:24]]
    assert sum(b << (23 - i) for i, b in enumerate(bits)) == 0xF00F81
    assert set(highs[:48]) == {8, 16}
    periods = [h + lw for h, lw in zip(highs[:47], lows[1:48], strict=True)]
    assert set(periods) <= {25, 26}  # 1.25 us (one cycle longer between LEDs)
    assert max(lows) >= 1600  # the 80 us latch


def test_pwm_duty_and_gamma():
    sim = small("pwm", "Pwm")
    sim.reset()
    for duty in (0, 1, 64, 255):
        sim.poke("duty", duty)
        on = 0
        for _ in range(256):
            sim.step()
            on += sim.peek("out")
        assert on == duty


def test_servo_pulse_width():
    sim = small("pwm", "Servo", CYCLES_PER_US=1)
    sim.reset()
    for angle, width in ((0, 1000), (90, 1500), (180, 2000), (250, 2000)):
        sim.poke("angle", angle)
        sim.step(20_000)  # finish the current frame
        highs, run = [], 0
        for _ in range(20_000):
            sim.step()
            if sim.peek("pulse"):
                run += 1
            elif run:
                highs.append(run)
                run = 0
        assert highs == [width]


def test_buzzer_plays_the_right_notes():
    sim = small("buzzer", "MelodyPlayer", CYCLES_PER_US=1, EIGHTH_US=4000, GAP_US=500)
    sim.reset()
    sim.poke("play", 1)
    edges, prev = [], 0
    for c in range(40_000):
        sim.step()
        b = sim.peek("buzzer")
        if b and not prev:
            edges.append(c)
        prev = b
    periods = [b - a for a, b in itertools.pairwise(edges) if b - a < 5000]
    c4, g4 = 2 * (500_000 // 262), 2 * (500_000 // 392)
    assert periods.count(c4) >= 2 and periods.count(g4) >= 2
    sim.poke("play", 0)
    sim.step(5000)
    assert sim.peek("buzzer") == 0
