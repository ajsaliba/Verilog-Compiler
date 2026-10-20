---
name: fpga-peripherals
description: Design, test and ship py2verilog code for FPGA peripherals and boards — VGA/HDMI/LCD/TFT/7-segment displays, IR remotes, UART/I2C/SPI/PS-2 buses, LEDs (PWM, WS2812), buttons, keypads, encoders, servos, buzzers — with ROM tables, Params, clock domains, InOut pads, Extern vendor primitives (PLLs, OBUFDS) and board pin files (py2verilog pins). Use when asked to drive a device from an FPGA, add a peripheral example, port a design to another board or vendor, or generate constraints.
---

# FPGA peripherals with py2verilog

User guide: `docs/fpga-guide.md`; language rules: `docs/language-reference.md`
(Tables, Parameters, Clocks and resets, Inout pads, Extern modules, Board pins).
`examples/` has 16 reference designs - start from the closest one.

## Structure of a peripheral

1. **Timing from the clock**: `CLK_HZ: Param = 100_000_000` and derived
   `T_X: Param = max(1, CLK_HZ * us // 1_000_000)`; prescalers / clock enables,
   not divided clocks.
2. **Synchronise inputs** from the outside (`sync: Reg[UInt[2]]`, shift in, use bit 1).
3. **Sequences and data as tables**: init commands, fonts, messages, key maps,
   gamma curves are global tuples / strings / comprehensions with flag bits
   (`DATA = 1 << 8`, `WAIT_10MS = 1 << 9`); index them with a program counter.
4. **FSM** with an `IntEnum` state and a `timer` register: each state acts when the
   timer reaches 0, then reloads it (`lcd_hd44780.py`, `tft_st7789.py`).
5. **Pins**: a `PINS` table with `pin(...)` (and `PINS_IO`) for the board.

## Gotchas found while writing the examples

- Keyword names (`bit`, `byte`, `wait`, `repeat`, `inside`) are renamed; the compiler warns for ports.
- Feedback through an instance (an output that decides one of its inputs) needs two
  `@comb` methods: one instantiates with `x=self.wire`, the other drives `self.wire`.
- `1 << (n + 1)` on a 2-bit counter grows to 3 bits: wrap first (`UInt[2](n + 1)`).
- Change the data bus a full setup time before raising a strobe (LCD `E`, SPI `SCLK`).
- `tristate()` only as the unconditional driver of an `InOut` in `@comb`.
- Read big memories / tables in `@seq` so they map to block RAM.
- Vendor primitives: `class X(Extern)` with only the ports used; give buffers a
  `@comb` model so the core stays verifiable; keep PLLs in a thin top wrapper.

## Test it

- `compile_file(path, top="Mod", params={"CLK_HZ": 100_000})` + `Simulator`: small
  timing so a frame is a few thousand cycles; decode the protocol in Python
  (`tests/test_peripherals.py` has decoders for UART, LCD, SPI, NEC, WS2812, PS/2...).
- Two modules connected: compile `example source + wrapper class` with `compile_source`.
- Buses with another device: a behavioural model stepping each cycle and driving pads
  with `sim.set("sda", v)` (`tests/i2c_slave.py`).
- Then: `py2verilog verify`, `python scripts/update_golden.py`, the hardware checks of
  the `verify-hardware` skill and `python scripts/fpga_build.py --family xilinx <name>`.
- New example: add it to `NEW_EXAMPLES` in `tests/test_peripherals.py` (import + pins
  checks), to `CATEGORIES` in `web/server/app.ts`, to `PERIPHERALS` in
  `web/src/components/Sections.tsx`, and to the tables in README and `docs/fpga-guide.md`.

## Constraints

```sh
py2verilog pins design.py -o board.xdc      # xdc pcf lpf cst qsf sdc (format from -o or -f)
```

Buses list pins LSB first; every bit needs a pin; `clock_mhz=` adds the clock
constraint. Only write pins for boards whose pinout you are sure of (the examples use
the Basys 3 master XDC).
