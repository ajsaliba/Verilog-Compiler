import { type ComponentProps, type KeyboardEvent, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { type Token, tokenLines } from "../lib/highlight.ts";

export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

/** openclaw's `.btn`: a quiet elevated button; `primary` (a filled red) at most once per view. */
const BUTTON = {
  primary:
    "border-transparent bg-primary text-on-primary shadow-[0_1px_3px_var(--accent-soft)] hover:bg-primary-hover hover:shadow-[0_2px_12px_var(--accent-glow)] disabled:opacity-60",
  ghost: "border-line bg-elevated text-fg hover:bg-hover hover:border-line-strong disabled:opacity-50",
  quiet: "border-transparent bg-transparent text-muted hover:text-fg hover:bg-hover disabled:opacity-50",
};
const SIZE = { lg: "min-h-11 px-5 text-sm", md: "min-h-10 px-4 text-[13px]", sm: "min-h-8 px-2.5 text-xs" };

type Variant = keyof typeof BUTTON;
interface Styling {
  variant?: Variant;
  size?: keyof typeof SIZE;
}

const buttonClass = (variant: Variant, size: keyof typeof SIZE, className?: string) =>
  cx(
    "inline-flex items-center justify-center gap-1.5 rounded-md border font-medium tracking-[-0.01em] whitespace-nowrap",
    "transition-[background-color,border-color,box-shadow,color] duration-100 ease-out-soft cursor-pointer disabled:cursor-not-allowed",
    BUTTON[variant],
    SIZE[size],
    className,
  );

export function Button({ variant = "ghost", size = "md", className, ...rest }: ComponentProps<"button"> & Styling) {
  return <button type="button" className={buttonClass(variant, size, className)} {...rest} />;
}

export function LinkButton({ variant = "ghost", size = "md", className, ...rest }: ComponentProps<"a"> & Styling) {
  return <a className={buttonClass(variant, size, className)} {...rest} />;
}

/** Leans its child towards a nearby mouse pointer (lib/pointer.ts). */
export function Magnetic({ children }: { children: ReactNode }) {
  return <span data-magnetic>{children}</span>;
}

/** The one column every part of the page lines up to: header, hero, sections, footer. */
export const CONTAINER = "mx-auto w-full max-w-[1120px] px-4 sm:px-6 md:px-10";

/** openclaw's section heading: plain uppercase text on the left, a quiet link on the right. */
export function SectionHeader({ title, link, href }: { title: ReactNode; link?: string; href?: string }) {
  const external = href?.startsWith("http");
  return (
    <header className="mb-4 flex items-center justify-between gap-4">
      <h2 className="eyebrow">{title}</h2>
      {link && href && (
        <a
          href={href}
          {...(external ? { target: "_blank", rel: "noreferrer" } : {})}
          className="group inline-flex shrink-0 items-center gap-1.5 text-[13px] font-medium text-muted transition-colors hover:text-accent"
        >
          {link}
          <IconArrow className="size-3.5 transition-transform duration-300 group-hover:translate-x-0.5" />
        </a>
      )}
    </header>
  );
}

/** The accented word of a heading (openclaw's page titles are set in the accent). */
export function Em({ children }: { children: ReactNode }) {
  return <em className="text-accent italic">{children}</em>;
}

/** openclaw's `.card`: the one surface, a 14px-radius card that firms its border on hover. */
export const CARD =
  "rounded-lg border border-line bg-card transition-[border-color,box-shadow,background-color] duration-200 ease-out-soft";
export const CARD_HOVER = "hover:border-line-strong hover:shadow-sm";

export interface TabItem<T extends string> {
  id: T;
  label: ReactNode;
  badge?: ReactNode;
}

export function Tabs<T extends string>({
  items,
  value,
  onChange,
  label,
  className,
}: {
  items: TabItem<T>[];
  value: T;
  onChange: (id: T) => void;
  label: string;
  className?: string;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const onKey = (e: KeyboardEvent, i: number) => {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const next = (i + step + items.length) % items.length;
    onChange(items[next].id);
    refs.current[next]?.focus();
  };
  return (
    <div role="tablist" aria-label={label} className={cx("flex gap-0.5 overflow-x-auto rounded-md border border-line bg-surface p-0.5 scrollbar-thin", className)}>
      {items.map((item, i) => {
        const active = item.id === value;
        return (
          <button
            key={item.id}
            ref={(el) => {
              refs.current[i] = el;
            }}
            role="tab"
            type="button"
            aria-selected={active}
            tabIndex={active ? 0 : -1}
            onClick={() => onChange(item.id)}
            onKeyDown={(e) => onKey(e, i)}
            className={cx(
              "inline-flex shrink-0 items-center gap-1.5 rounded-[7px] px-3 py-1 text-[13px] font-medium transition-colors duration-100 cursor-pointer",
              active ? "bg-elevated text-fg shadow-sm" : "text-muted hover:text-fg",
            )}
          >
            {item.label}
            {item.badge}
          </button>
        );
      })}
    </div>
  );
}

/** Open state for a popover in `ref`; a click outside or Escape closes it (Escape doesn't reach other handlers). */
export function usePopover<T extends HTMLElement = HTMLDivElement>() {
  const [open, setOpen] = useState(false);
  const ref = useRef<T>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      setOpen(false);
    };
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey, true);
    };
  }, [open]);
  return { open, setOpen, ref };
}

export function Switch({ checked, onChange, label }: { checked: boolean; onChange: (on: boolean) => void; label: ReactNode }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className="flex w-full cursor-pointer items-center justify-between gap-3 rounded-sm px-2 py-2 text-left text-[13px] text-fg-2 transition-colors hover:bg-hover"
    >
      {label}
      <span className={cx("relative h-5 w-9 shrink-0 rounded-full border transition-colors", checked ? "border-primary bg-primary" : "border-line-strong bg-surface")}>
        <span className={cx("absolute top-0.5 size-3.5 rounded-full shadow transition-[left]", checked ? "left-[18px] bg-on-primary" : "left-0.5 bg-muted")} />
      </span>
    </button>
  );
}

/** `compact` drops the visible label (it stays the accessible name and tooltip). */
export function CopyButton({ text, label = "Copy", className, compact }: { text: string; label?: string; className?: string; compact?: boolean }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const t = setTimeout(() => setCopied(false), 1400);
    return () => clearTimeout(t);
  }, [copied]);
  return (
    <Button
      size="sm"
      variant="quiet"
      className={className}
      aria-label={label}
      title={compact ? label : undefined}
      onClick={() => navigator.clipboard?.writeText(text).then(() => setCopied(true))}
    >
      {copied ? <IconCheck /> : <IconCopy />}
      {!compact && <span className="hidden sm:inline">{copied ? "Copied" : label}</span>}
    </Button>
  );
}

/** Read-only highlighted code with a line-number gutter. */
export function CodeView({
  code,
  highlight,
  className,
}: {
  code: string;
  highlight: (text: string) => Token[];
  className?: string;
}) {
  const lines = useMemo(() => tokenLines(highlight(code.replace(/\n$/, ""))), [code, highlight]);
  return (
    <div className={cx("overflow-auto scrollbar-thin font-mono text-[12.5px] leading-[1.6]", className)}>
      <table className="w-full border-collapse">
        <tbody>
          {lines.map((line, i) => (
            <tr key={i}>
              <td className="w-px select-none pr-4 pl-4 text-right align-top text-muted/60 tabular-nums">{i + 1}</td>
              <td className="pr-4 whitespace-pre">
                {line.map((t, k) => (
                  <span key={k} className={t.kind === "plain" ? undefined : `tok-${t.kind}`}>
                    {t.text}
                  </span>
                ))}
                {line.length === 0 && " "}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Badge({ tone = "muted", children }: { tone?: "muted" | "accent" | "sea" | "danger"; children: ReactNode }) {
  const tones = {
    muted: "border-line text-muted",
    accent: "border-accent-line bg-accent-soft text-accent",
    sea: "border-sea/40 bg-sea-soft text-sea",
    danger: "border-danger/40 bg-danger-soft text-danger",
  };
  return (
    <span className={cx("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium", tones[tone])}>
      {children}
    </span>
  );
}

export function Spinner({ className }: { className?: string }) {
  return (
    <svg className={cx("size-3.5 animate-spin", className)} viewBox="0 0 24 24" fill="none" aria-hidden>
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeOpacity=".25" strokeWidth="3" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

/* --- Icons (inline, stroke-based, 16px) --- */

const icon = (path: ReactNode, viewBox = "0 0 24 24") =>
  function Icon({ className }: { className?: string }) {
    return (
      <svg className={cx("size-4 shrink-0", className)} viewBox={viewBox} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        {path}
      </svg>
    );
  };

export const IconCopy = icon(<><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V6a2 2 0 0 1 2-2h8" /></>);
export const IconCheck = icon(<path d="m5 12 5 5 9-10" />);
export const IconPlay = icon(<path d="M7 5v14l11-7z" fill="currentColor" />);
export const IconDownload = icon(<><path d="M12 4v11m-5-5 5 5 5-5" /><path d="M5 20h14" /></>);
export const IconShare = icon(<><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1" /><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1" /></>);
export const IconSun = icon(<><circle cx="12" cy="12" r="4" /><path d="M12 2v2m0 16v2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4M2 12h2m16 0h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></>);
export const IconMoon = icon(<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z" />);
export const IconGithub = icon(<path d="M9 19c-4.3 1.4-4.3-2.5-6-3m12 5v-3.5c0-1 .1-1.4-.5-2 2.8-.3 5.5-1.4 5.5-6a4.6 4.6 0 0 0-1.3-3.2 4.2 4.2 0 0 0-.1-3.2s-1.1-.3-3.5 1.3a12.3 12.3 0 0 0-6.2 0C6.5 2.8 5.4 3.1 5.4 3.1a4.2 4.2 0 0 0-.1 3.2A4.6 4.6 0 0 0 4 9.5c0 4.6 2.7 5.7 5.5 6-.6.6-.6 1.2-.5 2V21" />);
export const IconGlobe = icon(<><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z" /></>);

/** Filled brand marks (same paths as the SILIQON site), for the author's social links. */
const brand = (d: string) =>
  function BrandIcon({ className }: { className?: string }) {
    return (
      <svg className={cx("size-4 shrink-0", className)} viewBox="0 0 24 24" fill="currentColor" aria-hidden>
        <path d={d} />
      </svg>
    );
  };
export const BrandGithub = brand(
  "M12 .5a11.5 11.5 0 00-3.64 22.41c.58.1.79-.25.79-.56v-2c-3.2.7-3.88-1.54-3.88-1.54-.52-1.33-1.28-1.68-1.28-1.68-1.05-.72.08-.7.08-.7 1.16.08 1.77 1.19 1.77 1.19 1.03 1.77 2.7 1.26 3.36.96.1-.75.4-1.26.73-1.55-2.55-.29-5.24-1.28-5.24-5.68 0-1.25.45-2.28 1.19-3.08-.12-.29-.52-1.46.11-3.05 0 0 .97-.31 3.17 1.18a11 11 0 015.77 0c2.2-1.49 3.17-1.18 3.17-1.18.63 1.59.23 2.76.11 3.05.74.8 1.19 1.83 1.19 3.08 0 4.41-2.69 5.39-5.25 5.67.41.36.78 1.06.78 2.14v3.17c0 .31.21.67.8.56A11.5 11.5 0 0012 .5z",
);
export const BrandLinkedin = brand(
  "M20.45 20.45h-3.56v-5.57c0-1.33-.02-3.04-1.85-3.04-1.85 0-2.14 1.45-2.14 2.94v5.67H9.35V9h3.41v1.56h.05c.48-.9 1.64-1.85 3.37-1.85 3.6 0 4.27 2.37 4.27 5.46v6.28zM5.34 7.43a2.06 2.06 0 110-4.13 2.06 2.06 0 010 4.13zM7.12 20.45H3.56V9h3.56v11.45zM22.22 0H1.77C.79 0 0 .77 0 1.73v20.54C0 23.23.79 24 1.77 24h20.45c.98 0 1.78-.77 1.78-1.73V1.73C24 .77 23.2 0 22.22 0z",
);
export const BrandYoutube = brand(
  "M23.5 6.19a3.02 3.02 0 00-2.12-2.14C19.5 3.55 12 3.55 12 3.55s-7.5 0-9.38.5A3.02 3.02 0 00.5 6.19C0 8.07 0 12 0 12s0 3.93.5 5.81a3.02 3.02 0 002.12 2.14c1.88.5 9.38.5 9.38.5s7.5 0 9.38-.5a3.02 3.02 0 002.12-2.14C24 15.93 24 12 24 12s0-3.93-.5-5.81zM9.55 15.57V8.43L15.82 12l-6.27 3.57z",
);
export const BrandLeetcode = brand(
  "M13.483 0a1.374 1.374 0 0 0-.961.438L7.116 6.226l-3.854 4.126a5.266 5.266 0 0 0-1.209 2.104 5.35 5.35 0 0 0-.125.513 5.527 5.527 0 0 0 .062 2.362 5.83 5.83 0 0 0 .349 1.017 5.938 5.938 0 0 0 1.271 1.818l4.277 4.193.039.038c2.248 2.165 5.852 2.133 8.063-.074l2.396-2.392c.54-.54.54-1.414.003-1.955a1.378 1.378 0 0 0-1.951-.003l-2.396 2.392a3.021 3.021 0 0 1-4.205.038l-.02-.019-4.276-4.193c-.652-.64-.972-1.469-.948-2.263a2.68 2.68 0 0 1 .066-.523 2.545 2.545 0 0 1 .619-1.164L9.13 8.114c1.058-1.134 3.204-1.27 4.43-.278l3.501 2.831c.593.48 1.461.387 1.94-.207a1.384 1.384 0 0 0-.207-1.943l-3.5-2.831c-.8-.647-1.766-1.045-2.774-1.202l2.015-2.158A1.384 1.384 0 0 0 13.483 0zm-2.866 12.815a1.38 1.38 0 0 0-1.38 1.382 1.38 1.38 0 0 0 1.38 1.382H20.79a1.38 1.38 0 0 0 1.38-1.382 1.38 1.38 0 0 0-1.38-1.382z",
);
export const BrandLinktree = brand(
  "m13.73635 5.85251 4.00467-4.11665 2.3248 2.3808-4.20064 4.00466h5.9085v3.30473h-5.9365l4.22865 4.10766-2.3248 2.3338L12.0005 12.099l-5.74052 5.76852-2.3248-2.3248 4.22864-4.10766h-5.9375V8.12132h5.9085L3.93417 4.11666l2.3248-2.3808 4.00468 4.11665V0h3.4727zm-3.4727 10.30614h3.4727V24h-3.4727z",
);
export const IconArrow = icon(<path d="M5 12h14m-6-6 6 6-6 6" />);
export const IconChip = icon(<><rect x="6" y="6" width="12" height="12" rx="1.5" /><path d="M9 2v4m6-4v4M9 18v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4" /></>);
export const IconShield = icon(<><path d="M12 3 4.5 6v6c0 4.5 3.2 7.8 7.5 9 4.3-1.2 7.5-4.5 7.5-9V6z" /><path d="m8.5 12 2.5 2.5 4.5-5" /></>);
export const IconClock = icon(<><path d="M3 17h3V7h4v10h4V7h4v10h3" /></>);
export const IconTree = icon(<><rect x="9" y="3" width="6" height="5" rx="1" /><rect x="3" y="16" width="6" height="5" rx="1" /><rect x="15" y="16" width="6" height="5" rx="1" /><path d="M12 8v4M6 16v-4h12v4" /></>);
export const IconEye = icon(<><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" /><circle cx="12" cy="12" r="3" /></>);
export const IconFeather = icon(<><path d="M20 4c-8 0-13 5-14 14" /><path d="M4 20l2-2m2-6h6m-4-4h7" /></>);
export const IconMenu = icon(<path d="M4 7h16M4 12h16M4 17h16" />);
export const IconClose = icon(<path d="M6 6l12 12M18 6 6 18" />);
export const IconAlert = icon(<><path d="M12 3 2 20h20z" /><path d="M12 10v4m0 3h.01" /></>);
export const IconPin = icon(<><path d="M9 3h6v5l2 3H7l2-3z" /><path d="M12 11v10" /></>);
export const IconMonitor = icon(<><rect x="3" y="4" width="18" height="12" rx="1.5" /><path d="M8 20h8m-4-4v4" /></>);
export const IconSignal = icon(<><path d="M5 12a7 7 0 0 1 7-7m-4 7a4 4 0 0 1 4-4" /><circle cx="12" cy="12" r="1.2" fill="currentColor" /><path d="M19 12a7 7 0 0 1-7 7m4-7a4 4 0 0 1-4 4" /></>);
export const IconBus = icon(<><path d="M3 8h18M3 16h18" /><path d="M7 8v8m5-8v8m5-8v8" /></>);
export const IconBook = icon(<><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z" /><path d="M4 20.5A2.5 2.5 0 0 0 6.5 23H20v-5" /></>);
export const IconBug = icon(<><rect x="7" y="7" width="10" height="13" rx="5" /><path d="M12 11v9M9 4l1.5 2.5M15 4l-1.5 2.5M3 13h4m10 0h4M4 8l3 2m13-2-3 2M4 19l3-2m13 2-3-2" /></>);
export const IconBranch = icon(<><circle cx="6" cy="5" r="2" /><circle cx="6" cy="19" r="2" /><circle cx="18" cy="8" r="2" /><path d="M6 7v10m12-7c0 4-6 3-11 7" /></>);
export const IconExternal = icon(<path d="M14 4h6v6m0-6-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" />);
export const IconChevron = icon(<path d="m7 10 5 5 5-5" />);
export const IconSearch = icon(<><circle cx="11" cy="11" r="6.5" /><path d="m20 20-4.2-4.2" /></>);
export const IconSliders = icon(<><path d="M4 7h10m4 0h2M4 17h4m4 0h8" /><circle cx="16" cy="7" r="2" /><circle cx="10" cy="17" r="2" /></>);
export const IconExpand = icon(<path d="M4 9V4h5M20 9V4h-5M4 15v5h5m11-5v5h-5" />);
export const IconShrink = icon(<path d="M9 4v5H4m11-5v5h5M9 20v-5H4m11 5v-5h5" />);
export const IconFile = icon(<><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" /><path d="M14 3v5h5" /></>);
export const IconCode = icon(<path d="m8 8-4 4 4 4m8-8 4 4-4 4m-6 3 4-14" />);
export const IconBulb = icon(<><path d="M9 18h6m-5 3h4" /><path d="M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z" /></>);
