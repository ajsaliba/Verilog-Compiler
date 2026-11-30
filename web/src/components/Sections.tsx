import { type ReactNode, useState } from "react";
import {
  CARD,
  CARD_HOVER,
  CONTAINER,
  CopyButton,
  Em,
  IconArrow,
  IconBook,
  IconBranch,
  IconBug,
  IconChip,
  IconCode,
  IconEye,
  IconFeather,
  IconFile,
  IconGithub,
  IconGlobe,
  IconLinkedin,
  IconLinktree,
  IconMail,
  IconMonitor,
  IconPlay,
  IconShield,
  IconYoutube,
  LinkButton,
  Magnetic,
  SectionHeader,
  Tabs,
  cx,
} from "./ui.tsx";
import { DOCS, INSTALL, REPO_URL } from "../lib/links.ts";

/** One centred column; sections are separated by whitespace and their headings, not rules. */
export function Rail({ children }: { children: ReactNode }) {
  return <div className={CONTAINER}>{children}</div>;
}

const Section = ({ id, children, className }: { id?: string; children: ReactNode; className?: string }) => (
  <section id={id} data-reveal className={cx("scroll-mt-16 py-12 sm:py-16", className)}>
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
      <div data-spotlight className={cx(CARD, "spot-border overflow-hidden shadow-sm")}>
        <div className="flex min-h-[52px] flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-surface px-3 py-2 sm:px-4">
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
          <pre className="overflow-x-auto p-5 font-mono text-[0.84rem] leading-[1.75] text-fg-2 scrollbar-thin">
            {lines.map((line, i) => (
              <div key={i}>
                {line === "" ? (
                  " "
                ) : line.startsWith("#") ? (
                  <span className="tok-comment">{line}</span>
                ) : (
                  <>
                    <span className="mr-3 select-none text-muted">$</span>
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
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {FEATURES.map(({ icon: Icon, title, text, href }) => (
          <a
            key={title}
            href={href}
            {...(href.startsWith("http") ? { target: "_blank", rel: "noreferrer" } : {})}
            data-spotlight
            className={cx(CARD, CARD_HOVER, "spot-fill group block p-[18px]")}
          >
            <span className="grid size-9 place-items-center rounded-md border border-line bg-surface text-muted transition-colors group-hover:border-accent-line group-hover:bg-accent-soft group-hover:text-accent">
              <Icon className="size-[18px]" />
            </span>
            <h3 className="mt-4 mb-1.5 text-[15px] font-semibold tracking-[-0.02em]">{title}</h3>
            <p className="text-[13.5px] leading-[1.65] text-muted">{text}</p>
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
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {TOOLS.map((t) => (
          <div key={t.name} data-spotlight className={cx(CARD, CARD_HOVER, "spot-fill px-4 py-4")}>
            <p className="text-[15px] font-semibold tracking-[-0.02em]">{t.name}</p>
            <p className="mt-1 text-[11px] font-semibold tracking-[0.06em] text-sea uppercase">{t.kind}</p>
            <p className="mt-2 text-[13px] leading-[1.6] text-muted">{t.text}</p>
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
      <h2 className="text-3xl font-semibold text-balance sm:text-4xl">
        What you can <Em>build</Em>.
      </h2>
      <p className="mt-3 text-[0.95rem] leading-7 text-muted">Complete, tested designs that ship with py2verilog. Open one in the playground.</p>
      <div className="mt-8 grid gap-3 md:grid-cols-2">
        {BUILDS.map((b) => (
          <a
            key={b.name}
            href={`#example=${b.name}`}
            data-spotlight
            className={cx(CARD, CARD_HOVER, "spot-border spot-fill group flex flex-col p-6")}
          >
            <span className="flex items-center justify-between text-[11px] font-semibold tracking-[0.06em] text-muted uppercase">
              Example
              <span className="inline-flex items-center gap-1 text-accent">
                Open <IconArrow className="size-3 transition-transform duration-300 group-hover:translate-x-0.5" />
              </span>
            </span>
            <h3 className="mt-4 text-lg font-semibold">{b.title}</h3>
            <p className="mt-2 flex-1 text-sm leading-6 text-muted">{b.text}</p>
            <span className="mt-4 flex flex-wrap gap-1.5">
              {b.tags.map((t) => (
                <span key={t} className="rounded-full border border-line bg-surface px-2.5 py-0.5 text-xs font-medium text-muted">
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
    <nav aria-label="Community and resources" className="mb-12 grid grid-cols-2 gap-3 sm:mb-16 lg:grid-cols-5">
      {CTAS.map(({ icon: Icon, label, sub, href }, i) => (
        <a
          key={label}
          href={href}
          target="_blank"
          rel="noreferrer"
          data-spotlight
          className={cx(
            CARD,
            CARD_HOVER,
            "spot-fill group flex min-h-40 flex-col items-start p-[18px] lg:min-h-48",
            i === CTAS.length - 1 && "max-lg:col-span-2",
          )}
        >
          <Icon className="size-6 text-muted transition-colors group-hover:text-accent" />
          <span className="mt-auto text-[15px] font-semibold tracking-[-0.02em]">{label}</span>
          <span className="mt-1 text-[13px] text-muted">{sub}</span>
        </a>
      ))}
    </nav>
  );
}

/* --- Who is behind it ----------------------------------------------------------- */

const AUTHOR = {
  name: "Antonios Saliba",
  role: "Computer Engineering student at LAU and software developer",
  photo: "/antonios-saliba.webp",
};

const SOCIALS = [
  { icon: IconGithub, label: "GitHub", href: "https://github.com/ajsaliba" },
  { icon: IconLinkedin, label: "LinkedIn", href: "https://www.linkedin.com/in/antonios-saliba-070a19299/" },
  { icon: IconYoutube, label: "YouTube", href: "https://www.youtube.com/@antoniosjsaliba" },
  { icon: IconCode, label: "LeetCode", href: "https://leetcode.com/u/AntoniosSaliba/" },
  { icon: IconCode, label: "LeetCode (2)", href: "https://leetcode.com/u/antoniosaliba/" },
  { icon: IconLinktree, label: "Linktree", href: "https://linktr.ee/antoniossaliba" },
  { icon: IconGlobe, label: "Website", href: "https://personal-website.ajsaliba.workers.dev" },
  { icon: IconMail, label: "Email", href: "mailto:antoniosjsaliba@gmail.com" },
];

function AuthorCard() {
  return (
    <figure data-spotlight className={cx(CARD, "spot-border overflow-hidden shadow-sm")}>
      <img
        src={AUTHOR.photo}
        alt={`Portrait of ${AUTHOR.name}`}
        width={920}
        height={1150}
        loading="lazy"
        decoding="async"
        className="aspect-[4/5] w-full object-cover max-md:aspect-square"
      />
      <figcaption className="p-[18px]">
        <p className="text-[11px] font-semibold tracking-[0.06em] text-sea uppercase">Built by</p>
        <p className="mt-1 text-lg font-semibold tracking-[-0.02em]">{AUTHOR.name}</p>
        <p className="mt-1 text-[13px] leading-[1.6] text-muted">{AUTHOR.role}</p>
        <ul aria-label={`${AUTHOR.name} online`} className="mt-4 flex flex-wrap gap-1.5">
          {SOCIALS.map(({ icon: Icon, label, href }) => (
            <li key={href}>
              <a
                href={href}
                {...(href.startsWith("http") ? { target: "_blank", rel: "noreferrer me" } : {})}
                className="inline-flex items-center gap-1.5 rounded-md border border-line bg-surface px-2.5 py-1.5 text-xs font-medium text-muted transition-colors hover:border-accent-line hover:bg-accent-soft hover:text-accent"
              >
                <Icon className="size-3.5" />
                {label}
              </a>
            </li>
          ))}
        </ul>
      </figcaption>
    </figure>
  );
}

export function About() {
  return (
    <Section id="about">
      <SectionHeader title="Who is behind py2verilog" link="Read the license" href={DOCS.license} />
      <div className="grid items-start gap-8 md:grid-cols-[minmax(0,280px)_minmax(0,1fr)] lg:gap-12">
      <AuthorCard />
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
      </div>
    </Section>
  );
}

/* --- Pull up a bench ------------------------------------------------------------- */

export function Invite() {
  return (
    <section id="community" className="pt-4 pb-16 sm:pb-24">
      <div data-spotlight className={cx(CARD, "relative overflow-hidden rounded-xl px-5 py-16 text-center shadow-sm sm:py-20")}>
        <div className="hero-glow pointer-events-none absolute inset-0" />
        <div className="line-grid pointer-events-none absolute inset-0" />
        <div className="line-grid-lit pointer-events-none absolute inset-0" />
        <div data-reveal className="relative mx-auto max-w-xl">
        <h2 className="text-3xl font-semibold sm:text-4xl">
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
      </div>
    </section>
  );
}
