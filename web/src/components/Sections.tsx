import { type ReactNode, useState } from "react";
import {
  CopyButton,
  Em,
  IconArrow,
  IconBook,
  IconBranch,
  IconBug,
  IconChip,
  IconEye,
  IconFeather,
  IconFile,
  IconGithub,
  IconMonitor,
  IconPlay,
  IconShield,
  LinkButton,
  Magnetic,
  SectionHeader,
  Tabs,
  cx,
} from "./ui.tsx";
import { DOCS, INSTALL, REPO_URL } from "../lib/links.ts";

/** openclaw's rail: one centred column with hairline sides, sections split by hairlines. */
export function Rail({ children }: { children: ReactNode }) {
  return <div className="mx-auto w-full max-w-[1060px] px-5 md:border-x md:border-line md:px-10">{children}</div>;
}

const Section = ({ id, children, className }: { id?: string; children: ReactNode; className?: string }) => (
  <section id={id} data-reveal className={cx("scroll-mt-16 border-t border-line py-14 first:border-t-0 sm:py-16", className)}>
    {children}
  </section>
);

/* --- Quick start ---------------------------------------------------------------- */

type Os = "unix" | "windows";
type Method = "pip" | "source" | "ui";

const SCRIPTS: Record<Method, (os: Os) => string[]> = {
  pip: () => ["# Install (Python 3.10 or newer, nothing else)", INSTALL, "", "# Turn a Python script into Verilog", "py2verilog compile my_design.py -o my_design.v"],
  source: (os) => [
    `git clone ${REPO_URL}.git`,
    "cd Verilog-Compiler",
    "python -m venv .venv",
    os === "windows" ? ".venv\\Scripts\\activate" : "source .venv/bin/activate",
    "pip install -e .",
  ],
  ui: () => ["# Run this site and its playground locally (Node.js 22.18+)", "cd Verilog-Compiler/web", "npm ci", "npm run build", "npm start            # http://localhost:8765"],
};

export function QuickStart() {
  const [method, setMethod] = useState<Method>("pip");
  const [os, setOs] = useState<Os>("unix");
  const lines = SCRIPTS[method](os);
  const commands = lines.filter((l) => l && !l.startsWith("#")).join("\n");
  return (
    <Section id="quickstart">
      <SectionHeader title="Quick Start" link="All install options" href={DOCS.install} />
      <div data-spotlight className="spot-border overflow-hidden border border-line bg-surface">
        <div className="flex min-h-[46px] flex-wrap items-center gap-x-5 gap-y-2 border-b border-line px-4 py-2 sm:px-5">
          <span className="font-mono text-[0.72rem] font-semibold tracking-[0.08em] text-muted uppercase">install</span>
          <Tabs
            label="Install method"
            value={method}
            onChange={setMethod}
            items={[
              { id: "pip", label: "One-liner" },
              { id: "source", label: "Hackable" },
              { id: "ui", label: "Playground" },
            ]}
          />
          {method === "source" && (
            <div>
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
          )}
          <CopyButton text={commands} className="ml-auto" />
        </div>
        <div>
          <pre className="overflow-x-auto p-5 font-mono text-[0.86rem] leading-[1.7] text-fg-2 scrollbar-thin">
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
        </div>
      </div>
    </Section>
  );
}

/* --- What it does --------------------------------------------------------------- */

const FEATURES = [
  {
    icon: IconMonitor,
    title: "Runs on Your Machine",
    text: "Windows, macOS or Linux. Just Python: no cloud service, no account, no licence server. Your designs never leave your computer.",
    href: DOCS.install,
  },
  {
    icon: IconFeather,
    title: "Write Python, Get Hardware",
    text: "Describe counters, state machines and memories in the Python you already know, and get clean Verilog any FPGA tool accepts.",
    href: DOCS.language,
  },
  {
    icon: IconShield,
    title: "Checked Before You Build",
    text: "Every design runs as Python and in a real hardware simulator, and the two must agree on every tick of the clock.",
    href: DOCS.readme,
  },
  {
    icon: IconEye,
    title: "See Your Circuit",
    text: "Open an interactive drawing of the hardware your code turns into. Zoom in, follow a wire, see what drives what.",
    href: DOCS.visualization,
  },
  {
    icon: IconChip,
    title: "Ready for Real Boards",
    text: "Screens, sensors, LEDs, remotes and buttons, with the pin file for your board written for you.",
    href: DOCS.fpga,
  },
  {
    icon: IconPlay,
    title: "Try It in the Browser",
    text: "A playground compiles as you type. Pick an example, change a line, watch the hardware change with it.",
    href: "#playground",
  },
];

export function Features() {
  return (
    <Section id="features">
      <SectionHeader title="What It Does" />
      <div data-spotlight className="spot-grid grid gap-px border border-line bg-line md:grid-cols-2">
        {FEATURES.map(({ icon: Icon, title, text, href }) => (
          <a
            key={title}
            href={href}
            {...(href.startsWith("http") ? { target: "_blank", rel: "noreferrer" } : {})}
            data-spotlight
            className="spot-fill group block bg-page px-6 py-7 transition-colors hover:bg-surface/60"
          >
            <Icon className="size-7 text-muted transition-colors group-hover:text-accent" />
            <h3 className="mt-4 mb-2.5 font-mono text-[0.78rem] font-semibold tracking-[0.08em] text-accent uppercase">{title}</h3>
            <p className="text-[0.85rem] leading-[1.7] text-muted">{text}</p>
          </a>
        ))}
      </div>
    </Section>
  );
}

/* --- Works with ----------------------------------------------------------------- */

const TOOLS = [
  { name: "Basys 3", kind: "Board", text: "Pins included for every example." },
  { name: "Lattice iCE40", kind: "FPGA", text: "Small, cheap and fully open." },
  { name: "Lattice ECP5", kind: "FPGA", text: "More room, still open tools." },
  { name: "Gowin", kind: "FPGA", text: "Tang Nano and friends." },
  { name: "AMD 7-series", kind: "FPGA", text: "Artix-7, Spartan-7, Zynq." },
  { name: "Intel / Altera", kind: "FPGA", text: "Pin files for Quartus." },
  { name: "Icarus Verilog", kind: "Simulator", text: "Checks every design." },
  { name: "Verilator", kind: "Linter", text: "Keeps the Verilog clean." },
  { name: "Yosys", kind: "Synthesis", text: "Turns it into real gates." },
  { name: "nextpnr", kind: "Place & route", text: "Fits it onto the chip." },
];

export function WorksWith() {
  return (
    <Section id="works-with">
      <SectionHeader title="Works With Everything" link="Explore the FPGA guide" href={DOCS.fpga} />
      <div data-spotlight className="spot-grid grid grid-cols-2 gap-px border border-line bg-line sm:grid-cols-3 lg:grid-cols-5">
        {TOOLS.map((t) => (
          <div key={t.name} data-spotlight className="spot-fill bg-page px-4 py-5">
            <p className="font-semibold tracking-tight">{t.name}</p>
            <p className="mt-1 font-mono text-[0.66rem] tracking-[0.08em] text-accent uppercase">{t.kind}</p>
            <p className="mt-2 text-[0.8rem] leading-6 text-muted">{t.text}</p>
          </div>
        ))}
      </div>
      <div className="mt-8 flex flex-wrap justify-center gap-3">
        <LinkButton href={DOCS.fpga} target="_blank" rel="noreferrer">
          Browse supported boards
        </LinkButton>
        <LinkButton href={DOCS.examples} target="_blank" rel="noreferrer">
          See what's included
        </LinkButton>
      </div>
    </Section>
  );
}

/* --- What you can build ---------------------------------------------------------- */

const BUILDS = [
  { name: "vga", title: "A Retro Screen Over VGA", text: "Colour bars and a bouncing square on any monitor with a VGA port.", tags: ["display", "graphics"] },
  { name: "hdmi", title: "Pictures on Your TV Over HDMI", text: "The same picture, sent over the cable your TV already has.", tags: ["display", "video"] },
  { name: "ir_nec", title: "Your TV Remote, Decoded", text: "Read the buttons of an ordinary infrared remote, or send them yourself.", tags: ["infrared", "remote"] },
  { name: "ws2812", title: "A Rainbow LED Strip", text: "Drive a strip of colour LEDs with a scrolling rainbow.", tags: ["leds", "colour"] },
];

export function Builds() {
  return (
    <Section id="examples">
      <SectionHeader title="Examples" link="View all examples" href={DOCS.examples} />
      <h2 className="text-3xl font-semibold tracking-tight text-balance sm:text-4xl">
        What you can <Em>build</Em>.
      </h2>
      <p className="mt-3 text-[0.95rem] leading-7 text-muted">Complete, tested designs that ship with py2verilog. Open one in the playground.</p>
      <div className="mt-8 grid gap-3 md:grid-cols-2">
        {BUILDS.map((b) => (
          <a
            key={b.name}
            href={`#example=${b.name}`}
            data-spotlight
            className="spot-border spot-fill group flex flex-col border border-line bg-page p-6 transition-colors hover:border-line-strong"
          >
            <span className="flex items-center justify-between font-mono text-[0.66rem] font-semibold tracking-[0.1em] text-muted uppercase">
              Example
              <span className="inline-flex items-center gap-1 text-accent">
                Open <IconArrow className="size-3 transition-transform duration-300 group-hover:translate-x-0.5" />
              </span>
            </span>
            <h3 className="mt-4 text-lg font-semibold tracking-tight">{b.title}</h3>
            <p className="mt-2 flex-1 text-sm leading-6 text-muted">{b.text}</p>
            <span className="mt-4 flex flex-wrap gap-1.5">
              {b.tags.map((t) => (
                <span key={t} className="border border-line px-1.5 py-0.5 font-mono text-[10.5px] text-fg-2">
                  {t}
                </span>
              ))}
            </span>
          </a>
        ))}
      </div>
    </Section>
  );
}

/* --- Community links ----------------------------------------------------------- */

const CTAS = [
  { icon: IconBug, label: "Get support", sub: "Ask a question", href: DOCS.issues },
  { icon: IconBook, label: "Documentation", sub: "Learn the ropes", href: DOCS.readme },
  { icon: IconGithub, label: "GitHub", sub: "View the source", href: REPO_URL },
  { icon: IconBranch, label: "Contribute", sub: "Send a pull request", href: DOCS.contributing },
  { icon: IconFile, label: "Changelog", sub: "What's new", href: DOCS.changelog },
];

export function Links() {
  return (
    <nav aria-label="Community and resources" className="-mx-5 grid grid-cols-2 border-y border-dashed border-line md:-mx-10 lg:grid-cols-5">
      {CTAS.map(({ icon: Icon, label, sub, href }, i) => (
        <a
          key={label}
          href={href}
          target="_blank"
          rel="noreferrer"
          data-spotlight
          className={cx(
            "spot-fill group flex min-h-44 flex-col items-start border-line p-6 transition-colors hover:bg-surface/60 lg:min-h-64 lg:border-l lg:p-8 lg:first:border-l-0",
            i % 2 === 1 && "max-lg:border-l",
            i > 1 && "max-lg:border-t",
            i === CTAS.length - 1 && "max-lg:col-span-2",
          )}
        >
          <Icon className="size-6 text-muted transition-colors group-hover:text-accent" />
          <span className="mt-auto font-mono text-[0.78rem] font-semibold tracking-[0.08em] text-accent uppercase">{label}</span>
          <span className="mt-1.5 text-sm text-muted">{sub}</span>
        </a>
      ))}
    </nav>
  );
}

/* --- Who is behind it ----------------------------------------------------------- */

export function About() {
  return (
    <Section id="about" className="border-t-0">
      <SectionHeader title="Who is behind py2verilog" link="Read the license" href={DOCS.license} />
      <div className="max-w-[720px] space-y-4 text-[0.95rem] leading-[1.8] text-fg-2">
        <p>
          py2verilog is written and maintained by Antonios Saliba as an independent open-source project. All of it is{" "}
          <a href={DOCS.license} target="_blank" rel="noreferrer" className="text-accent underline-offset-4 hover:underline">
            MIT licensed
          </a>
          . There is no paid edition, no hosted tier and nothing locked behind a sign-up.
        </p>
        <p>
          It is built from scratch in plain Python, with no dependencies, and every change is checked against the same
          open-source simulators and synthesis tools that hardware engineers use every day.
        </p>
        <p>
          There is nothing to sell you. The compiler collects nothing, makes no network requests and runs entirely on
          your computer. The technical details (how it works, what Python it accepts and how to contribute) are all on{" "}
          <a href={REPO_URL} target="_blank" rel="noreferrer" className="text-accent underline-offset-4 hover:underline">
            GitHub
          </a>
          .
        </p>
      </div>
    </Section>
  );
}

/* --- Pull up a bench ------------------------------------------------------------- */

export function Invite() {
  return (
    <section id="community" data-spotlight className="relative overflow-hidden border-t border-line px-5 py-20 text-center sm:py-24">
      <div className="dot-grid pointer-events-none absolute inset-0 rotate-180" />
      <div className="dot-grid-lit pointer-events-none absolute inset-0" />
      <div data-reveal className="relative mx-auto max-w-xl">
        <h2 className="text-3xl font-semibold tracking-tight sm:text-4xl">
          Pull up a <Em>bench</Em>.
        </h2>
        <p className="mt-4 text-[0.95rem] leading-7 text-muted">
          There's a place for you in open hardware. Ask a question, share what you built or send a pull request on GitHub.
        </p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Magnetic>
            <LinkButton variant="primary" href={REPO_URL} target="_blank" rel="noreferrer">
              <IconGithub /> Star on GitHub
            </LinkButton>
          </Magnetic>
          <LinkButton href={DOCS.issues} target="_blank" rel="noreferrer">
            Join the discussion
          </LinkButton>
        </div>
      </div>
    </section>
  );
}
