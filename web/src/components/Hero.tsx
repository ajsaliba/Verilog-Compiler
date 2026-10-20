import { useEffect, useMemo, useRef, useState } from "react";
import { H, W, drawChip, pulseFrame } from "../lib/asciiChip.ts";
import { pointerEffectsEnabled } from "../lib/pointer.ts";
import { CopyButton, Em, IconArrow, IconBook, IconGithub, LinkButton, Magnetic } from "./ui.tsx";
import { DOCS, INSTALL, REPO_URL } from "../lib/links.ts";

function AsciiChip() {
  const art = useMemo(drawChip, []);
  const [t, setT] = useState(0);
  const chip = useRef<HTMLDivElement>(null);
  const focus = useRef<[number, number]>(undefined);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const id = setInterval(() => {
      if (!document.hidden) setT((v) => v + 1);
    }, 90);
    return () => clearInterval(id);
  }, []);
  // The pointer lights up the traces under it, and the chip drifts slightly against it.
  useEffect(() => {
    if (!pointerEffectsEnabled()) return;
    const onMove = (e: PointerEvent) => {
      const el = chip.current;
      if (!el || e.pointerType !== "mouse") return;
      const r = el.getBoundingClientRect();
      const inside = e.clientY > r.top - 40 && e.clientY < r.bottom + 40;
      focus.current = inside ? [((e.clientX - r.left) / r.width) * W, ((e.clientY - r.top) / r.height) * H] : undefined;
      const dx = (e.clientX - innerWidth / 2) / innerWidth;
      const dy = (e.clientY - (r.top + r.height / 2)) / innerHeight;
      el.style.translate = `${(-dx * 14).toFixed(1)}px ${(-dy * 8).toFixed(1)}px`;
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    return () => window.removeEventListener("pointermove", onMove);
  }, []);
  // Recomputed every tick, so it picks up the latest focus without re-rendering on move.
  const pulses = useMemo(() => pulseFrame(art, t, focus.current), [art, t]);
  const pre = "m-0 shrink-0 font-mono text-[9px] leading-[1.3] tracking-[1.5px] sm:text-[11px] sm:tracking-[1px]";
  return (
    <div aria-hidden className="fade-y pointer-events-none relative flex h-[min(30vh,280px)] pt-4 select-none justify-center overflow-hidden">
      <div ref={chip} className="relative transition-[translate] duration-700 ease-out-soft">
        <pre className={`${pre} text-accent opacity-50`}>{art.rows.join("\n")}</pre>
        <pre className={`${pre} absolute inset-0 text-sea`}>{pulses.join("\n")}</pre>
      </div>
    </div>
  );
}

const TOOLS = ["Icarus Verilog", "Verilator", "Yosys", "nextpnr"];

/** The headline numbers, on a hairline grid. */
function Stats({ examples }: { examples?: number }) {
  const stats = [
    { value: examples ?? "—", label: "verified examples" },
    { value: 16, label: "FPGA peripherals" },
    { value: 4, label: "FPGA families" },
    { value: 0, label: "dependencies" },
  ];
  return (
    <dl className="mt-12 grid w-full max-w-3xl animate-fade-up grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line [animation-delay:320ms] sm:grid-cols-4">
      {stats.map((s) => (
        <div key={s.label} className="flex flex-col-reverse gap-1 bg-page/90 px-4 py-4 backdrop-blur">
          <dt className="font-mono text-[0.66rem] tracking-[0.08em] text-muted uppercase">{s.label}</dt>
          <dd className="text-2xl font-semibold tracking-tight tabular-nums">{s.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Hero({ version, examples }: { version?: string; examples?: number }) {
  return (
    <section data-spotlight className="relative overflow-hidden border-b border-line text-center">
      <div className="dot-grid pointer-events-none absolute inset-0" />
      <div className="dot-grid-lit pointer-events-none absolute inset-0" />
      <div className="relative z-10">
        <AsciiChip />
        <div className="relative mt-2 flex flex-col items-center px-5 pb-16 sm:-mt-2 sm:px-6 sm:pb-20">
          <a
            href={DOCS.changelog}
            target="_blank"
            rel="noreferrer"
            className="group inline-flex animate-fade-up items-center gap-2.5 rounded-full border border-line bg-page/70 py-1 pr-3 pl-1.5 font-mono text-[0.72rem] text-fg-2 backdrop-blur transition-colors hover:border-line-strong hover:text-fg"
          >
            <span className="inline-flex items-center gap-1.5 rounded-full border border-sea/40 bg-sea-soft px-2 py-0.5 font-semibold tracking-wider text-sea uppercase">
              <span className="relative flex size-1.5">
                <span className="absolute inset-0 animate-ping rounded-full bg-sea opacity-60" />
                <span className="relative size-1.5 rounded-full bg-sea" />
              </span>
              New
            </span>
            <span>
              FPGA peripherals<span className="hidden sm:inline">: VGA, HDMI, LCDs, IR and more</span>
            </span>
            <IconArrow className="size-3.5 transition-transform duration-300 group-hover:translate-x-0.5" />
          </a>
          <h1 className="mt-5 max-w-4xl animate-fade-up text-[2.6rem] leading-[1.04] font-semibold tracking-[-0.035em] text-balance [animation-delay:80ms] sm:text-6xl md:text-7xl">
            Python that <Em>really</Em> becomes hardware.
          </h1>
          <p className="mt-6 max-w-2xl animate-fade-up text-base leading-7 text-fg-2 text-pretty [animation-delay:160ms] sm:text-lg sm:leading-8">
            An open-source compiler from a statically sized subset of Python to readable, synthesizable
            Verilog-2005, with every design checked cycle by cycle against the Python it came from.
          </p>
          <div className="mt-9 flex animate-fade-up flex-wrap items-center justify-center gap-3 [animation-delay:240ms]">
            <Magnetic>
              <LinkButton variant="primary" href="#playground" className="group shadow-[0_8px_30px_-8px_var(--accent-border)]">
                Open the playground <IconArrow className="transition-transform duration-300 group-hover:translate-x-0.5" />
              </LinkButton>
            </Magnetic>
            <LinkButton href={DOCS.language} target="_blank" rel="noreferrer">
              <IconBook /> Documentation
            </LinkButton>
            <LinkButton href={REPO_URL} target="_blank" rel="noreferrer" aria-label={`GitHub${version ? `, version ${version}` : ""}`}>
              <IconGithub /> GitHub
            </LinkButton>
          </div>
          <div className="mt-6 flex w-full max-w-2xl animate-fade-up items-center gap-2 rounded-lg border border-line bg-surface/80 py-1 pr-1 pl-4 text-left backdrop-blur [animation-delay:280ms]">
            <span className="font-mono text-[13px] text-accent select-none" aria-hidden>
              $
            </span>
            <code className="min-w-0 flex-1 overflow-x-auto py-2 font-mono text-[12.5px] whitespace-nowrap text-fg-2 scrollbar-thin">{INSTALL}</code>
            <CopyButton text={INSTALL} label="Copy" />
          </div>
          <Stats examples={examples} />
          <p className="mt-6 flex animate-fade-up flex-wrap items-center justify-center gap-x-5 gap-y-2 font-mono text-[0.66rem] tracking-[0.08em] text-muted uppercase [animation-delay:360ms]">
            <span className="text-muted/70">Checked in CI with</span>
            {TOOLS.map((tool) => (
              <span key={tool} className="inline-flex items-center gap-2 text-fg-2">
                <span className="size-1 rounded-full bg-accent" />
                {tool}
              </span>
            ))}
          </p>
        </div>
      </div>
    </section>
  );
}
