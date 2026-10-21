# From Python to an FPGA board

This guide is about real hardware: driving displays, talking to sensors and remote
controls, and getting a bitstream onto a board. The language rules are in
[language-reference.md](language-reference.md); this page shows how to use them.

- [The peripheral examples](#the-peripheral-examples)
- [The workflow](#the-workflow)
- [Toolchains](#toolchains)
- [Vendor primitives](#vendor-primitives)
- [Design tips](#design-tips)
- [Testing a peripheral](#testing-a-peripheral)

## The peripheral examples

Every file in `examples/` is a complete design. Its Verilog is checked against the
Python model in Icarus Verilog, linted by Verilator, synthesised for iCE40, ECP5,
Gowin and AMD 7-series in CI, and (except `hdmi.py`, which is board specific) has
pins for a Digilent **Basys 3** (Artix-7, 100 MHz clock). Pmod connectors are named
in the comments next to the pins.

| Example | What it drives | Language features it uses |
| --- | --- | --- |
| [`vga.py`](../examples/vga.py) | VGA 640x480 @ 60 Hz: timing, colour bars, a bouncing square | `Param` timing, ROM, pixel enable |
| [`vga_text.py`](../examples/vga_text.py) | 80x30 text console with an ASCII-art font | `Mem` with contents, 2-D ROM, pipeline |
| [`hdmi.py`](../examples/hdmi.py) | HDMI/DVI 640x480: TMDS encoder, serialiser, differential pins | two clock domains, `Extern` with models, MMCM |
| [`lcd_hd44780.py`](../examples/lcd_hd44780.py) | 16x2 character LCD, 4-bit bus: init, text, a live hex value | ROM program built from strings |
| [`tft_st7789.py`](../examples/tft_st7789.py) | 240x240 SPI colour TFT: init table, RGB565 pixel stream | reusable `SpiByte` |
| [`seven_segment.py`](../examples/seven_segment.py) | multiplexed 4-digit 7-segment display | helper function (double dabble), ROM |
| [`ir_nec.py`](../examples/ir_nec.py) | NEC infrared remote: receiver and 38 kHz transmitter | tolerant timing windows, repeat codes |
| [`uart.py`](../examples/uart.py) | UART receiver, transmitter, echo through the USB-UART | `Param` baud rate |
| [`i2c_temperature.py`](../examples/i2c_temperature.py) | I2C master reading a TMP102/LM75 | `InOut` + `tristate`, clock stretching |
| [`ps2_keyboard.py`](../examples/ps2_keyboard.py) | PS/2 keyboard to ASCII | `popcount` parity, scan-code ROM |
| [`ws2812.py`](../examples/ws2812.py) | WS2812B ("NeoPixel") strip, scrolling rainbow | timing from `CLK_HZ`, colour-wheel ROM |
| [`pwm.py`](../examples/pwm.py) | breathing LED, hobby servo | gamma ROM, angle ROM |
| [`rotary_encoder.py`](../examples/rotary_encoder.py) | quadrature knob | signed ROM (`Rom[SInt[2]]`) |
| [`keypad.py`](../examples/keypad.py) | 4x4 matrix keypad (Pmod KYPD) | 2-D key map, scanning |
| [`debounce.py`](../examples/debounce.py) | push buttons | synchroniser, instances in a loop |
| [`buzzer.py`](../examples/buzzer.py) | piezo buzzer playing a melody | note and song tables |

## The workflow

```sh
py2verilog verify examples/uart.py                 # 1. the Verilog matches the Python model
py2verilog compile examples/uart.py -o uart.v      # 2. the design
py2verilog pins examples/uart.py -o basys3.xdc     # 3. the board constraints
py2verilog viz examples/uart.py --open             # (optional) look at the circuit
```

Then hand `uart.v` and the constraints to your FPGA tools. Change the clock frequency
or the baud rate in one place - the `Param` defaults - and every timer follows.

Pins come from the script's `PINS` table ([reference](language-reference.md#board-pins)).
For another board, replace the locations; the same table produces every format:

| `-f` | Tool | Boards |
| --- | --- | --- |
| `xdc` | AMD/Xilinx Vivado | Basys 3, Arty, Nexys, Zybo, Cmod |
| `pcf` | nextpnr-ice40 / icestorm | iCEBreaker, iCEstick, UPduino, Alchitry Cu |
| `lpf` | nextpnr-ecp5 / Lattice Diamond | ULX3S, OrangeCrab, Colorlight i5 |
| `cst` | Gowin EDA / nextpnr-himbaechel | Tang Nano 9K / 20K, Tang Primer |
| `qsf` | Intel/Altera Quartus | DE10-Lite, DE0-Nano, DE1-SoC |
| `sdc` | clock constraints for Quartus and Gowin | any |

## Toolchains

**AMD/Xilinx (Vivado)**, non-project mode:

```tcl
read_verilog uart.v
read_xdc basys3.xdc
synth_design -top UartEcho -part xc7a35tcpg236-1
place_design; route_design
write_bitstream -force uart.bit
```

**Lattice iCE40 (open source)**:

```sh
yosys -p "read_verilog blinky.v; synth_ice40 -top Top -json blinky.json"
nextpnr-ice40 --up5k --package sg48 --json blinky.json --pcf icebreaker.pcf --asc blinky.asc
icepack blinky.asc blinky.bin && iceprog blinky.bin
```

**Lattice ECP5**: `synth_ecp5`, `nextpnr-ecp5 --85k --package CABGA381 --lpf ulx3s.lpf
--textcfg out.config`, `ecppack out.config out.bit`, `openFPGALoader -b ulx3s out.bit`.

**Gowin**: `synth_gowin`, `nextpnr-himbaechel --device GW1NR-LV9QN88PC6/I5 --vopt
cst=tangnano9k.cst`, `gowin_pack`, `openFPGALoader -b tangnano9k`. Or open the Verilog
and the `.cst` in Gowin EDA.

**Intel (Quartus)**: add the `.v`, `.qsf` assignments and `.sdc` to a project and
compile; `quartus_pgm` programs the board.

The **FPGA builds** workflow (`.github/workflows/fpga.yml`) runs
`scripts/fpga_build.py` for each family on every change: Yosys synthesis, nextpnr
place and route for iCE40 (HX8K, CT256 package) and ECP5 (25K, CABGA381) with the pins
left unconstrained, and a table of LUTs, flip-flops, block RAMs and Fmax in the run
summary. `hdmi` is built from its portable `Hdmi` core on the Lattice and Gowin
families (the `OBUFDS` models become plain logic), since `HdmiXilinx`'s MMCM and BUFGs
exist only on AMD parts. Run it locally with
`python scripts/fpga_build.py --family ice40 uart vga`.

## Vendor primitives

Clocking, differential I/O, DDR outputs and serialisers are vendor-specific; declare
them as `Extern` modules ([reference](language-reference.md#extern-modules-vendor-primitives))
with only the ports you use. `hdmi.py` shows the AMD 7-series set. Common ones:

| Need | AMD 7-series | Lattice iCE40 | Lattice ECP5 | Gowin | Intel |
| --- | --- | --- | --- | --- | --- |
| PLL | `MMCME2_BASE`, `PLLE2_BASE` | `SB_PLL40_PAD`, `SB_PLL40_CORE` | `EHXPLLL` | `rPLL` | `altpll` (IP) |
| global clock buffer | `BUFG` | `SB_GB` | `DCCA` | automatic | automatic |
| differential output | `OBUFDS` | (pseudo-differential pins) | `OLVDS` | `ELVDS_OBUF`, `TLVDS_OBUF` | `ALT_OUTBUF_DIFF` |
| DDR output | `ODDR` | `SB_IO` (DDR mode) | `ODDRX1F` | `ODDR` | `altddio_out` |
| 10:1 serialiser | `OSERDESE2` (x2, cascaded) | - | `ODDRX1F` + fabric | `OSER10` | `ALTLVDS_TX` |
| pad with tristate | `IOBUF` (or `InOut` + `tristate`) | `SB_IO` | `BB` | `IOBUF` | `ALT_IOBUF` |

Give each extern a small `@comb` model when it has simple behaviour (buffers, LVDS
outputs): the design then stays verifiable in Icarus. PLLs have none: `verify` skips
the module that instantiates them, so keep the PLL in a thin top wrapper (like
`HdmiXilinx`) around the verified core (`Hdmi`).

`py2verilog compile --externs stub` emits `(* blackbox *)` declarations so Verilator
and generic Yosys can check a design that uses primitives; Vivado and the open
toolchains know the real ones, so keep the default `omit` for the final build.

## Design tips

- **Clock enables beat divided clocks.** Run everything on the board clock and advance
  slow logic only when a counter wraps (`vga.py`'s pixel enable, the prescalers in
  `ir_nec.py`). A clock made by a register is legal (`@seq(clock="slow")`) but costs
  clock-routing resources and timing analysis.
- **Synchronise every asynchronous input** - buttons, UART RX, PS/2, IR receivers -
  through two flip-flops before using it (`sync: Reg[UInt[2]]`, see `debounce.py`).
- **Several clock domains**: give each `@seq` its clock. When the clocks are unrelated,
  only pass single bits through a synchroniser, or use a FIFO; `hdmi.py` relies on its
  two clocks being generated in phase by the same MMCM.
- **Timing from the clock frequency**: compute every delay from a `CLK_HZ` parameter
  with `max(1, CLK_HZ // ...)`, so the same file runs at 12, 27, 50 or 100 MHz and the
  tests can run it at a few kHz.
- **Block RAM**: read memories and large tables in `@seq` (a registered read), as in
  `vga_text.py`; combinational reads become LUT RAM or LUT logic.
- **Bidirectional pins** should normally be tristated only at the top level of the
  design (`InOut` ports are passed down to the module that drives them). FPGA I/O
  cells implement the tristate; inside the fabric there are none.
- **Voltage levels**: FPGA pins are 3.3 V (or lower). 5 V parts - HD44780 LCDs, long
  WS2812 strips, PS/2 keyboards - may need level shifters or a 3.3 V variant.
- **Port names**: names that are Verilog/SystemVerilog keywords (`bit`, `wait`,
  `repeat`, `inside`...) are renamed with a trailing `_`; the compiler warns for ports.

## Testing a peripheral

The simulator runs the design without any HDL tool, so protocols are tested in plain
Python ([tests/test_peripherals.py](../tests/test_peripherals.py) does this for every
example):

```python
from py2verilog.compiler import compile_file
from py2verilog.sim import Simulator

r = compile_file("examples/lcd_hd44780.py", top="Hd44780", params={"CLK_HZ": 100_000})
sim = Simulator(r.design)
sim.reset()
for _ in range(9000):
    sim.step()
    ...  # record (lcd_rs, lcd_db) on each falling edge of lcd_e and decode the bytes
```

- Specialise the top with small timing parameters so a frame takes thousands of
  cycles, not millions.
- `sim.poke_many({...})` changes several inputs at once; `sim.step(clock="clk_tmds")`
  toggles a secondary clock.
- For buses, write a behavioural model of the other side that reacts every cycle:
  [tests/i2c_slave.py](../tests/i2c_slave.py) is a TMP102 that answers through the
  `sda` / `scl` pads with `sim.set(...)`.
