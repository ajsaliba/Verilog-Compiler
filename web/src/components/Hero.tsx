import { useEffect, useMemo, useState } from "react";
import { drawChip, pulseFrame } from "../lib/asciiChip.ts";
import { Em, IconArrow, IconGithub, LinkButton } from "./ui.tsx";
import { REPO_URL } from "../lib/links.ts";

function AsciiChip() {
  const art = useMemo(drawChip, []);
  const [t, setT] = useState(0);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const id = setInterval(() => {
      if (!document.hidden) setT((v) => v + 1);
    }, 90);
    return () => clearInterval(id);
  }, []);
  const pulses = useMemo(() => pulseFrame(art, t), [art, t]);
  const pre = "m-0 shrink-0 font-mono text-[9px] leading-[1.3] tracking-[1.5px] sm:text-[11px] sm:tracking-[1px]";
  return (
    <div aria-hidden className="fade-y pointer-events-none relative flex h-[min(30vh,280px)] pt-4 select-none justify-center overflow-hidden">
      <div className="relative">
        <pre className={`${pre} text-accent opacity-50`}>{art.rows.join("\n")}</pre>
        <pre className={`${pre} absolute inset-0 text-sea`}>{pulses.join("\n")}</pre>
      </div>
    </div>
  );
}

export function Hero({ version }: { version?: string }) {
  return (
    <section className="relative overflow-hidden border-b border-line text-center">
      <div className="dot-grid pointer-events-none absolute inset-0" />
      <div className="relative z-10">
        <AsciiChip />
        <div className="relative -mt-6 flex flex-col items-center px-5 pb-16 sm:-mt-10 sm:px-6 sm:pb-[68px]">
          <span className="eyebrow animate-fade-up">Python → Verilog-2005{version ? ` · v${version}` : ""}</span>
          <h1 className="mt-4 max-w-4xl animate-fade-up text-[2.6rem] leading-[1.05] font-semibold tracking-tight text-balance [animation-delay:80ms] sm:text-6xl md:text-7xl">
            Python that <Em>really</Em> becomes hardware.
          </h1>
          <p className="mt-6 max-w-2xl animate-fade-up text-base leading-7 text-fg-2 text-pretty [animation-delay:160ms] sm:text-lg">
            py2verilog compiles a statically sized subset of Python into synthesizable Verilog. Functions
            become modules, <code className="font-mono text-[0.9em] text-fg">match</code> becomes{" "}
            <code className="font-mono text-[0.9em] text-fg">case</code>, registers become flip-flops, and every
            design is checked cycle by cycle against Python.
          </p>
          <p className="mt-3.5 max-w-xl animate-fade-up text-[0.95rem] leading-7 text-muted italic [animation-delay:200ms]">
            Pure Python <span className="text-line-strong not-italic">·</span> Runs on your machine{" "}
            <span className="text-line-strong not-italic">·</span>{" "}
            <span className="font-mono text-[0.78rem] tracking-[0.04em] text-accent not-italic">zero runtime dependencies</span>
          </p>
          <div className="mt-9 flex animate-fade-up flex-wrap items-center justify-center gap-3 [animation-delay:260ms]">
            <LinkButton variant="primary" href="#playground">
              Open the playground <IconArrow />
            </LinkButton>
            <LinkButton href="#quickstart">Quick start</LinkButton>
            <LinkButton href={REPO_URL} target="_blank" rel="noreferrer">
              <IconGithub /> GitHub
            </LinkButton>
          </div>
        </div>
      </div>
    </section>
  );
}
