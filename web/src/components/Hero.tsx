import { useEffect, useMemo, useRef, useState } from "react";
import { H, W, drawChip, pulseFrame } from "../lib/asciiChip.ts";
import { pointerEffectsEnabled } from "../lib/pointer.ts";
import { CONTAINER, Em, IconArrow, LinkButton, Magnetic, cx } from "./ui.tsx";
import { DOCS } from "../lib/links.ts";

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

export function Hero() {
  return (
    <section data-spotlight className="relative overflow-hidden text-center">
      <div className="hero-glow pointer-events-none absolute inset-0" />
      <div className="line-grid pointer-events-none absolute inset-0" />
      <div className="line-grid-lit pointer-events-none absolute inset-0" />
      <div className="relative z-10">
        <AsciiChip />
        <div className={cx(CONTAINER, "relative mt-2 flex flex-col items-center pb-16 sm:-mt-2 sm:pb-20")}>
          <p className="inline-flex animate-fade-up items-center gap-2 rounded-full border border-line bg-card/70 px-3 py-1 text-xs font-medium text-fg-2 text-balance shadow-sm">
            <span className="size-1.5 shrink-0 rounded-full bg-sea" />
            Open source · Runs on your machine · Free forever
          </p>
          <h1 className="mt-6 mb-6 max-w-4xl animate-fade-up text-[2.5rem] leading-[1.05] font-semibold tracking-[-0.035em] text-balance [animation-delay:80ms] sm:text-[4rem]">
            Python that <Em>really</Em> becomes hardware.
          </h1>
          <p className="max-w-[620px] animate-fade-up text-base leading-[1.75] text-fg-2 text-pretty [animation-delay:160ms]">
            Write a circuit the way you write a script, and get chip-ready Verilog back.
            <br className="max-sm:hidden" /> Light up LEDs, drive a screen or read a remote on a real FPGA board.
            <br className="max-sm:hidden" /> Learn hardware with it, or build your next project on it.
          </p>
          <p className="mt-[0.9rem] max-w-[620px] animate-fade-up text-[0.95rem] leading-[1.7] text-muted [animation-delay:200ms]">
            No account. No subscription. No vendor lock-in.
            <br />
            <span className="font-mono text-[0.78rem] tracking-[0.02em] text-fg-2">
              Your code. Your board. Your tools. Your hardware.
            </span>
          </p>
          <div className="mt-9 flex animate-fade-up flex-wrap items-center justify-center gap-3 [animation-delay:240ms]">
            <Magnetic>
              <LinkButton variant="primary" size="lg" href="#quickstart" className="group">
                Get started <IconArrow className="transition-transform duration-300 group-hover:translate-x-0.5" />
              </LinkButton>
            </Magnetic>
            <LinkButton size="lg" href="#playground">
              Try it in your browser
            </LinkButton>
            <LinkButton size="lg" variant="quiet" href={DOCS.readme} target="_blank" rel="noreferrer">
              Read the docs
            </LinkButton>
          </div>
        </div>
      </div>
    </section>
  );
}
