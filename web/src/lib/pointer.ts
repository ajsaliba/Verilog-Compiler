// Pointer-driven effects, all fed by one rAF-throttled listener:
//   [data-spotlight]  gets --sx/--sy: the pointer position relative to the element, for the
//                     .spot-border / .spot-fill / .spot-grid glows in index.css;
//   [data-magnetic]   leans towards the pointer while it is close;
//   #cursor-glow      eases after the pointer across the page background.
// Only for a mouse (hover + fine pointer) and only without prefers-reduced-motion; touch
// devices get the static page.
import { useEffect } from "react";

const MAGNET_RADIUS = 110;
const MAGNET_PULL = 0.22;
const MAGNET_MAX = 6;
const GLOW_EASE = 0.14;

export function pointerEffectsEnabled() {
  return (
    window.matchMedia("(hover: hover) and (pointer: fine)").matches &&
    !window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

export function usePointerEffects() {
  useEffect(() => {
    if (!pointerEffectsEnabled()) return;
    const root = document.documentElement;
    root.classList.add("pointer-fx");
    const glow = document.getElementById("cursor-glow");

    let x = -1e4;
    let y = -1e4;
    let gx = x;
    let gy = y;
    let frame = 0;

    const update = () => {
      frame = 0;
      for (const el of document.querySelectorAll<HTMLElement>("[data-spotlight]")) {
        const r = el.getBoundingClientRect();
        if (r.bottom < -400 || r.top > innerHeight + 400) continue;
        el.style.setProperty("--sx", `${(x - r.left).toFixed(1)}px`);
        el.style.setProperty("--sy", `${(y - r.top).toFixed(1)}px`);
      }
      for (const el of document.querySelectorAll<HTMLElement>("[data-magnetic]")) {
        // Measure without the current lean so the element does not chase itself.
        const tx = Number(el.dataset.tx ?? 0);
        const ty = Number(el.dataset.ty ?? 0);
        const r = el.getBoundingClientRect();
        const dx = x - (r.left - tx + r.width / 2);
        const dy = y - (r.top - ty + r.height / 2);
        const near = Math.hypot(dx, dy) < MAGNET_RADIUS + Math.max(r.width, r.height) / 2;
        const clamp = (v: number) => Math.max(-MAGNET_MAX, Math.min(MAGNET_MAX, v * MAGNET_PULL));
        const nx = near ? clamp(dx) : 0;
        const ny = near ? clamp(dy) : 0;
        el.dataset.tx = String(nx);
        el.dataset.ty = String(ny);
        el.style.translate = nx || ny ? `${nx.toFixed(1)}px ${ny.toFixed(1)}px` : "";
      }
      if (glow) {
        if (gx < -9e3) [gx, gy] = [x, y];
        gx += (x - gx) * GLOW_EASE;
        gy += (y - gy) * GLOW_EASE;
        glow.style.translate = `${gx.toFixed(1)}px ${gy.toFixed(1)}px`;
        glow.style.opacity = x < -9e3 ? "0" : "";
        if (Math.abs(x - gx) + Math.abs(y - gy) > 0.5) schedule();
      }
    };
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(update);
    };
    const onMove = (e: PointerEvent) => {
      if (e.pointerType !== "mouse") return;
      x = e.clientX;
      y = e.clientY;
      schedule();
    };
    const onLeave = () => {
      x = y = gx = gy = -1e4;
      schedule();
    };

    window.addEventListener("pointermove", onMove, { passive: true });
    window.addEventListener("scroll", schedule, { passive: true });
    document.addEventListener("pointerleave", onLeave);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("scroll", schedule);
      document.removeEventListener("pointerleave", onLeave);
      root.classList.remove("pointer-fx");
    };
  }, []);
}

/** Fades [data-reveal] elements in the first time they scroll into view. */
export function useReveal() {
  useEffect(() => {
    if (!("IntersectionObserver" in window) || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const root = document.documentElement;
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries)
          if (e.isIntersecting) {
            e.target.setAttribute("data-shown", "");
            io.unobserve(e.target);
          }
      },
      { rootMargin: "0px 0px -8% 0px" },
    );
    const observe = () => document.querySelectorAll("[data-reveal]:not([data-shown])").forEach((el) => io.observe(el));
    observe();
    root.classList.add("reveal-ready");
    // Sections render their content once /api/info arrives; pick up late elements too.
    const mo = new MutationObserver(observe);
    mo.observe(document.body, { childList: true, subtree: true });
    return () => {
      io.disconnect();
      mo.disconnect();
      root.classList.remove("reveal-ready");
    };
  }, []);
}
