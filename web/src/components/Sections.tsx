import { type ReactNode, useState } from "react";
import {
  CopyButton,
  Em,
  IconChip,
  IconClock,
  IconEye,
  IconFeather,
  IconShield,
  IconTree,
  LinkButton,
  Magnetic,
  SectionHeader,
  Tabs,
  cx,
} from "./ui.tsx";
import { highlightPython, highlightVerilog, type Token } from "../lib/highlight.ts";
import { DOCS } from "../lib/links.ts";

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
    "# Clone and install (Python 3.10+, no runtime dependencies)",
    "git clone https://github.com/ajsaliba/Verilog-Compiler.git",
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
];

export function Features() {
  return (
    <Section id="features">
      <SectionHeader eyebrow="What it does" title={<>A compiler, not a <Em>translator</Em>.</>}>
        Exact bit widths, signedness unified in the frontend, legalised IR, and a test suite that runs
        every example through real Verilog tools.
      </SectionHeader>
      <div data-spotlight data-reveal className="spot-grid grid gap-px overflow-hidden rounded-xl border border-line sm:grid-cols-2 lg:grid-cols-3">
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

/* --- Closing call to action ------------------------------------------------------ */

export function Closing() {
  return (
    <section data-spotlight className="relative overflow-hidden px-4 py-24 text-center sm:px-6">
      <div className="dot-grid pointer-events-none absolute inset-0 rotate-180" />
      <div className="dot-grid-lit pointer-events-none absolute inset-0" />
      <div data-reveal className="relative">
        <span className="eyebrow">Open source · MIT</span>
        <h2 className="mt-3 text-3xl font-semibold tracking-tight sm:text-5xl">
          Pull up a <Em>bench</Em>.
        </h2>
        <p className="mx-auto mt-4 max-w-xl text-muted">
          Found a construct that should compile? Open an issue with the Python you wrote and the Verilog you
          expected — or send a pull request.
        </p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Magnetic>
            <LinkButton variant="primary" href={DOCS.issues} target="_blank" rel="noreferrer">
              Open an issue
            </LinkButton>
          </Magnetic>
          <LinkButton href={DOCS.contributing} target="_blank" rel="noreferrer">
            Contributing guide
          </LinkButton>
        </div>
      </div>
    </section>
  );
}
