import { type ReactNode, useState } from "react";
import {
  CopyButton,
  Em,
  IconArrow,
  IconBranch,
  IconBug,
  IconBulb,
  IconBus,
  IconGithub,
  IconChip,
  IconClock,
  IconEye,
  IconFeather,
  IconMonitor,
  IconPin,
  IconShield,
  IconSignal,
  IconTree,
  LinkButton,
  Magnetic,
  SectionHeader,
  Tabs,
  cx,
} from "./ui.tsx";
import { highlightPython, highlightVerilog, type Token } from "../lib/highlight.ts";
import { DOCS, INSTALL, REPO_URL } from "../lib/links.ts";

const Section = ({ id, children, className }: { id: string; children: ReactNode; className?: string }) => (
  <section id={id} className={cx("border-b border-line px-4 py-20 sm:px-6 sm:py-24", className)}>
    <div className="mx-auto max-w-[75rem]">{children}</div>
  </section>
);

/* --- Quick start ---------------------------------------------------------------- */

type Os = "unix" | "windows";
type Method = "pip" | "cli" | "verify" | "ui";

const ACTIVATE: Record<Os, string> = {
  unix: "source .venv/bin/activate",
  windows: ".venv\\Scripts\\activate",
};

const SCRIPTS: Record<Method, (os: Os) => string[]> = {
  pip: (os) => [
    "# Install (Python 3.10+, no runtime dependencies)",
    INSTALL,
    "",
    "# Or from source, to work on the compiler",
    `git clone ${REPO_URL}.git`,
    "cd Verilog-Compiler",
    "python -m venv .venv",
    ACTIVATE[os],
    'pip install -e ".[dev]"',
  ],
  cli: () => [
    "# Compile a script to Verilog",
    "py2verilog compile examples/counter.py -o counter.v",
    "",
    "# Only one module (and what it instantiates)",
    "py2verilog compile examples/alu.py --top alu",
    "",
    "# Draw the circuit",
    "py2verilog viz examples/counter.py --open",
  ],
  verify: (os) => [
    "# Check the Verilog against Python, cycle by cycle, in Icarus Verilog",
    ...(os === "windows" ? ["$env:PY2VERILOG_TOOLS = 'C:\\msys64\\ucrt64\\bin'"] : []),
    "py2verilog verify examples/traffic_light.py --cycles 2000",
    "",
    "# Board pins for your toolchain: xdc, pcf, lpf, cst, qsf or sdc",
    "py2verilog pins examples/vga.py -o basys3.xdc",
  ],
  ui: () => [
    "# Run this playground locally (Node.js 22.18+)",
    "cd web",
    "npm ci",
    "npm run build",
    "npm start            # http://localhost:8765",
  ],
};

export function QuickStart() {
  const [method, setMethod] = useState<Method>("pip");
  const [os, setOs] = useState<Os>("unix");
  const lines = SCRIPTS[method](os);
  const commands = lines.filter((l) => l && !l.startsWith("#")).join("\n");
  return (
    <Section id="quickstart">
      <SectionHeader eyebrow="Quick start" title={<>From <Em>clone</Em> to gates in a minute.</>}>
        Install the compiler, then compile, verify or draw any script. Icarus Verilog is optional and only
        needed for <code className="font-mono text-fg-2">verify</code>.
      </SectionHeader>
      <div data-spotlight data-reveal className="spot-border mx-auto max-w-3xl overflow-hidden rounded-xl border border-line bg-surface shadow-panel">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-3 py-2">
          <Tabs
            label="Install method"
            value={method}
            onChange={setMethod}
            items={[
              { id: "pip", label: "Install" },
              { id: "cli", label: "Compile" },
              { id: "verify", label: "Verify" },
              { id: "ui", label: "Playground" },
            ]}
          />
          <Tabs
            label="Operating system"
            value={os}
            onChange={setOs}
            items={[
              { id: "unix", label: "macOS & Linux" },
              { id: "windows", label: "Windows" },
            ]}
          />
        </div>
        <div className="relative">
          <pre className="overflow-x-auto px-5 py-5 font-mono text-[13px] leading-7 scrollbar-thin">
            {lines.map((line, i) => (
              <div key={i}>
                {line === "" ? (
                  " "
                ) : line.startsWith("#") ? (
                  <span className="tok-comment">{line}</span>
                ) : (
                  <>
                    <span className="mr-3 select-none text-accent">$</span>
                    {line}
                  </>
                )}
              </div>
            ))}
          </pre>
          <CopyButton text={commands} className="absolute top-3 right-3" />
        </div>
      </div>
      <p className="mt-5 text-center text-sm text-muted">
        Prefer the terminal? Everything here is the <code className="rounded border border-line bg-surface px-1.5 py-0.5 font-mono text-[0.8rem] text-fg-2">py2verilog</code> CLI underneath.
      </p>
    </Section>
  );
}

/* --- Features ------------------------------------------------------------------- */

const FEATURES = [
  {
    icon: IconFeather,
    title: "Plain Python in",
    text: "Type-annotated functions and classes. The compiler parses with ast — your script is never executed.",
  },
  {
    icon: IconChip,
    title: "Verilog-2005 out",
    text: "Readable, deterministic, synthesizable Verilog: ports, assigns, always blocks, case statements and functions.",
  },
  {
    icon: IconShield,
    title: "Verified cycle by cycle",
    text: "A reference simulator shares the compiler's semantics; every design is diffed against Icarus Verilog.",
  },
  {
    icon: IconClock,
    title: "Clocks, registers, FSMs",
    text: "Reg fields become flip-flops with synchronous reset; IntEnum states and match make clean state machines.",
  },
  {
    icon: IconTree,
    title: "Hierarchy & memories",
    text: "Calling a module instantiates it. Mem[T, depth] becomes a register array with a write port.",
  },
  {
    icon: IconEye,
    title: "See the circuit",
    text: "An interactive schematic of every module, drawn from the same IR the Verilog is printed from.",
  },
  {
    icon: IconBus,
    title: "ROMs, clocks & pads",
    text: "Tuples and strings become ROMs, Param specialises modules, @seq(clock=...) adds clock domains, InOut + tristate() drives buses.",
  },
  {
    icon: IconPin,
    title: "Ready for the board",
    text: "Extern wraps vendor primitives (PLLs, OBUFDS, ODDR); py2verilog pins writes XDC, PCF, LPF, CST or QSF from one table.",
  },
];

export function Features() {
  return (
    <Section id="features">
      <SectionHeader eyebrow="What it does" title={<>A compiler, not a <Em>translator</Em>.</>}>
        Exact bit widths, signedness unified in the frontend, legalised IR, and a test suite that runs
        every example through real Verilog tools.
      </SectionHeader>
      <div data-spotlight data-reveal className="spot-grid grid gap-px overflow-hidden rounded-xl border border-line sm:grid-cols-2 lg:grid-cols-4">
        {FEATURES.map(({ icon: Icon, title, text }, i) => (
          <article key={title} data-spotlight className="spot-fill group bg-page px-6 py-7">
            <div className="flex items-center justify-between">
              <span className="grid size-9 place-items-center rounded-lg border border-accent-line bg-accent-soft text-accent transition-transform duration-300 ease-out-soft group-hover:-translate-y-0.5 group-hover:scale-105">
                <Icon />
              </span>
              <span className="font-mono text-xs text-muted/70 transition-colors group-hover:text-accent">{String(i + 1).padStart(2, "0")}</span>
            </div>
            <h3 className="mt-5 font-semibold tracking-tight">{title}</h3>
            <p className="mt-2 text-sm leading-6 text-muted">{text}</p>
          </article>
        ))}
      </div>
    </Section>
  );
}

/* --- Peripherals ---------------------------------------------------------------- */

const PERIPHERALS = [
  {
    icon: IconMonitor,
    group: "Displays",
    items: [
      { name: "vga", title: "VGA 640x480", text: "Sync timing, colour bars from a ROM, a bouncing square.", tags: ["Param", "ROM"] },
      { name: "vga_text", title: "VGA text mode", text: "80x30 characters; the font is ASCII art compiled to a ROM.", tags: ["Mem init", "2-D ROM"] },
      { name: "hdmi", title: "HDMI / DVI", text: "TMDS 8b/10b encoding, 10:1 serialiser, differential pins.", tags: ["2 clocks", "Extern"] },
      { name: "lcd_hd44780", title: "Character LCD", text: "HD44780 16x2 in 4-bit mode: init, text and a live value.", tags: ["string ROM"] },
      { name: "tft_st7789", title: "SPI colour TFT", text: "ST7789 240x240: command table, then RGB565 pixels.", tags: ["SPI"] },
      { name: "seven_segment", title: "7-segment display", text: "Multiplexed digits with a double-dabble BCD helper.", tags: ["function"] },
    ],
  },
  {
    icon: IconSignal,
    group: "Communication",
    items: [
      { name: "ir_nec", title: "IR remote (NEC)", text: "Receiver with tolerant timing, 38 kHz transmitter.", tags: ["FSM"] },
      { name: "uart", title: "UART", text: "Transmitter, receiver and an echo top, any baud rate.", tags: ["Param"] },
      { name: "i2c_temperature", title: "I2C sensor", text: "Open-drain master reading a TMP102, clock stretching.", tags: ["InOut", "tristate"] },
      { name: "ps2_keyboard", title: "PS/2 keyboard", text: "Frames, make/break codes and scan code to ASCII.", tags: ["popcount"] },
    ],
  },
  {
    icon: IconBulb,
    group: "Input & output",
    items: [
      { name: "ws2812", title: "WS2812 LEDs", text: "NeoPixel strip timing with a scrolling rainbow.", tags: ["ROM"] },
      { name: "pwm", title: "PWM & servo", text: "Gamma-corrected breathing LED, 1-2 ms servo pulses.", tags: ["ROM"] },
      { name: "rotary_encoder", title: "Rotary encoder", text: "Quadrature decoding from a signed lookup table.", tags: ["signed ROM"] },
      { name: "keypad", title: "4x4 keypad", text: "Column scanning and debouncing of a key matrix.", tags: ["2-D ROM"] },
      { name: "debounce", title: "Buttons", text: "Synchroniser, debouncer, press and release pulses.", tags: ["Param"] },
      { name: "buzzer", title: "Buzzer", text: "A melody from note and duration tables.", tags: ["ROM"] },
    ],
  },
];

export function Peripherals() {
  return (
    <Section id="peripherals">
      <SectionHeader eyebrow="Peripherals" title={<>From LEDs to <Em>HDMI</Em>.</>}>
        Sixteen complete designs for the parts you wire to an FPGA, each verified in Icarus Verilog, synthesised
        for iCE40, ECP5, Gowin and AMD 7-series, and shipped with Basys 3 pins. Click one to open it in the playground.
      </SectionHeader>
      <div className="grid gap-8">
        {PERIPHERALS.map(({ icon: Icon, group, items }) => (
          <div key={group} data-reveal>
            <h3 className="mb-3 flex items-center gap-2 font-mono text-xs font-semibold tracking-[0.12em] text-muted uppercase">
              <Icon className="text-accent" /> {group}
            </h3>
            <div
              data-spotlight
              className={cx("spot-grid grid gap-px overflow-hidden rounded-xl border border-line sm:grid-cols-2", items.length % 3 ? "lg:grid-cols-4" : "lg:grid-cols-3")}
            >
              {items.map((p) => (
                <a key={p.name} href={`#example=${p.name}`} data-spotlight className="spot-fill group block bg-page px-5 py-5 transition-colors hover:bg-surface/60">
                  <div className="flex items-start justify-between gap-3">
                    <h4 className="font-semibold tracking-tight">{p.title}</h4>
                    <IconArrow className="mt-0.5 size-3.5 text-muted transition-[translate,color] duration-300 group-hover:translate-x-0.5 group-hover:text-accent" />
                  </div>
                  <p className="mt-1.5 text-sm leading-6 text-muted">{p.text}</p>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    <span className="rounded border border-line px-1.5 py-0.5 font-mono text-[10.5px] text-fg-2">{p.name}.py</span>
                    {p.tags.map((t) => (
                      <span key={t} className="rounded border border-accent-line bg-accent-soft px-1.5 py-0.5 font-mono text-[10.5px] text-accent">
                        {t}
                      </span>
                    ))}
                  </div>
                </a>
              ))}
            </div>
          </div>
        ))}
      </div>
    </Section>
  );
}

/* --- Pipeline ------------------------------------------------------------------- */

const STAGES = [
  { name: "Parse", file: "frontend/program.py", text: "Collect modules, enums, constants and helpers from the AST." },
  { name: "Lower", file: "frontend/lower.py", text: "Typed SSA for combinational code, regions for procedural blocks." },
  { name: "Check", file: "passes/check.py", text: "Drivers, widths, latches and combinational loops." },
  { name: "Legalise", file: "passes/legalize.py", text: "Rewrite the IR into forms Verilog prints exactly." },
  { name: "Emit", file: "backend/verilog.py", text: "Deterministic, synthesizable Verilog-2005." },
];

export function Pipeline() {
  return (
    <Section id="pipeline">
      <SectionHeader eyebrow="Pipeline" title={<>Five passes, <Em>one</Em> source of truth.</>}>
        <code className="font-mono text-fg-2">semantics.py</code> defines every type rule once; the frontend, the
        simulator and the verifier all use it, so the Python model and the Verilog can't disagree silently.
      </SectionHeader>
      {/* The track: a signal runs through every stage, like data through the passes. */}
      <div aria-hidden className="relative mb-4 hidden h-px overflow-hidden bg-line md:block">
        <span className="signal absolute inset-y-0 left-0 w-1/5" />
      </div>
      <ol data-reveal className="grid gap-3 md:grid-cols-5">
        {STAGES.map((s, i) => (
          <li
            key={s.name}
            data-spotlight
            className="spot-border spot-fill group relative rounded-xl border border-line bg-surface/60 p-5 transition-[translate,border-color] duration-300 ease-out-soft hover:-translate-y-1 hover:border-line-strong"
          >
            <span className="flex items-center gap-2 font-mono text-xs text-accent">
              <span className="size-1.5 rounded-full bg-accent transition-shadow duration-300 group-hover:shadow-[0_0_0_4px_var(--accent-soft)]" />
              {String(i + 1).padStart(2, "0")}
            </span>
            <h3 className="mt-2 font-semibold">{s.name}</h3>
            <p className="mt-1 font-mono text-[11px] text-sea">{s.file}</p>
            <p className="mt-3 text-sm leading-6 text-muted">{s.text}</p>
          </li>
        ))}
      </ol>
    </Section>
  );
}

/* --- Language at a glance ------------------------------------------------------- */

const MAPPING: [string, string, string][] = [
  ["@module def f(a: UInt[8]) -> ...", "module f (input wire [7:0] a, ...)", "Functions are modules, parameters are ports"],
  ["return {\"sum\": s, \"carry\": c}", "output wire [..] sum, output wire carry", "Return values become named outputs"],
  ["x if sel else y", "assign y = sel ? x : y;", "Expressions become continuous assignments"],
  ["match op: case Op.ADD: ...", "case (op) ADD: ... endcase", "match becomes case; IntEnum becomes localparam"],
  ["state: Reg[UInt[8]] = 0", "always @(posedge clk) if (rst) state <= 0;", "Registers are flip-flops with synchronous reset"],
  ["for i in range(8): ...", "(unrolled)", "Loops are unrolled at compile time"],
  ["mem: Mem[UInt[8], 16]", "reg [7:0] mem [0:15];", "Memories are register arrays"],
  ["full_adder(a, b, cin)", "full_adder u0 (.a(a), .b(b), .cin(cin), ...);", "Calling a module instantiates it"],
  ["FONT[ch][row]  # a global tuple", "FONT(addr)  // a ROM function", "Tables indexed by signals become ROMs"],
  ["UartTx(CLKS_PER_BIT=434, ...)", "UartTx_CLKS_PER_BIT_434 u_UartTx (...);", "Param values specialise a module"],
  ["@seq(clock=\"pix_clk\", edge=\"falling\")", "always @(negedge pix_clk) ...", "Several clock domains and edges"],
  ["self.sda = tristate(0, pull_low)", "assign sda = pull_low ? 1'b0 : 1'bz;", "InOut pads drive open-drain buses"],
  ["OBUFDS(I=bit, IOSTANDARD=\"TMDS_33\")", "OBUFDS #(.IOSTANDARD(\"TMDS_33\")) u_OBUFDS (...);", "Extern modules are vendor primitives"],
];

export function Language() {
  return (
    <Section id="language">
      <SectionHeader eyebrow="Language at a glance" title={<>What your Python <Em>becomes</Em>.</>}>
        A statically sized subset: every value has a bit width known at compile time. The full rules are in the{" "}
        <a className="text-accent underline-offset-4 hover:underline" href={DOCS.language} target="_blank" rel="noreferrer">
          language reference
        </a>
        .
      </SectionHeader>
      <div data-spotlight data-reveal className="spot-border overflow-hidden rounded-xl border border-line">
        <div className="hidden grid-cols-[1fr_1fr_0.9fr] border-b border-line bg-surface px-5 py-3 font-mono text-[0.7rem] font-semibold tracking-[0.1em] text-muted uppercase md:grid">
          <span>Python</span>
          <span>Verilog</span>
          <span>Rule</span>
        </div>
        {MAPPING.map(([py, v, rule]) => (
          <div key={py} className="grid gap-2 border-b border-line px-5 py-4 transition-colors duration-200 last:border-b-0 hover:bg-surface/60 md:grid-cols-[1fr_1fr_0.9fr] md:items-center md:gap-4">
            <code className="font-mono text-[12.5px] break-words">{render(highlightPython(py))}</code>
            <code className="font-mono text-[12.5px] break-words">{render(highlightVerilog(v))}</code>
            <span className="text-sm text-muted">{rule}</span>
          </div>
        ))}
      </div>
    </Section>
  );
}

const render = (tokens: Token[]) =>
  tokens.map((t, i) => (
    <span key={i} className={t.kind === "plain" ? undefined : `tok-${t.kind}`}>
      {t.text}
    </span>
  ));

/* --- Community ------------------------------------------------------------------- */

const COMMUNITY = [
  {
    icon: IconBug,
    title: "Report a miscompile",
    text: "Verilog that simulates differently from your Python, or a crash. Paste the script; the template asks for the rest.",
    cta: "File a bug",
    href: DOCS.bugReport,
  },
  {
    icon: IconFeather,
    title: "Ask for a construct",
    text: "A Python feature or builtin that should compile but doesn't yet. Show what you wrote and the hardware you expected.",
    cta: "Request a feature",
    href: DOCS.featureRequest,
  },
  {
    icon: IconBranch,
    title: "Send a pull request",
    text: "Every feature lands with a simulation test, a codegen test and an Icarus cross-check. The guide walks you through it.",
    cta: "Contributing guide",
    href: DOCS.contributing,
  },
];

export function Community() {
  return (
    <section id="community" data-spotlight className="relative overflow-hidden px-4 py-20 sm:px-6 sm:py-24">
      <div className="dot-grid pointer-events-none absolute inset-0 rotate-180" />
      <div className="dot-grid-lit pointer-events-none absolute inset-0" />
      <div className="relative mx-auto max-w-[75rem]">
        <SectionHeader eyebrow="Open source · MIT" title={<>Pull up a <Em>bench</Em>.</>}>
          py2verilog is built in the open. Bugs, ideas and pull requests are all welcome, and every report
          with a script that reproduces it gets looked at.
        </SectionHeader>
        <div data-reveal className="grid gap-3 md:grid-cols-3">
          {COMMUNITY.map(({ icon: Icon, title, text, cta, href }) => (
            <a
              key={title}
              href={href}
              target="_blank"
              rel="noreferrer"
              data-spotlight
              className="spot-border spot-fill group flex flex-col rounded-xl border border-line bg-page/80 p-6 backdrop-blur transition-colors hover:border-line-strong"
            >
              <span className="grid size-9 place-items-center rounded-lg border border-accent-line bg-accent-soft text-accent">
                <Icon />
              </span>
              <h3 className="mt-5 font-semibold tracking-tight">{title}</h3>
              <p className="mt-2 flex-1 text-sm leading-6 text-muted">{text}</p>
              <span className="mt-5 inline-flex items-center gap-1.5 font-mono text-xs font-medium text-accent">
                {cta}
                <IconArrow className="size-3.5 transition-transform duration-300 group-hover:translate-x-0.5" />
              </span>
            </a>
          ))}
        </div>
        <div className="mt-10 flex flex-wrap justify-center gap-3">
          <Magnetic>
            <LinkButton variant="primary" href={REPO_URL} target="_blank" rel="noreferrer">
              <IconGithub /> View on GitHub
            </LinkButton>
          </Magnetic>
          <LinkButton href={DOCS.changelog} target="_blank" rel="noreferrer">
            What's new
          </LinkButton>
        </div>
      </div>
    </section>
  );
}
