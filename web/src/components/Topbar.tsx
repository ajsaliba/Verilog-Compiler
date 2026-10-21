import { type MouseEvent, useEffect, useState } from "react";
import { DOCS, REPO_URL } from "../lib/links.ts";
import { load, save } from "../lib/storage.ts";
import { CONTAINER, IconArrow, IconClose, IconExternal, IconGithub, IconMenu, IconMoon, IconSun, LinkButton, cx } from "./ui.tsx";

export const NAV = [
  { href: "#features", label: "Product" },
  { href: "#quickstart", label: "Install" },
  { href: "#playground", label: "Playground" },
  { href: "#works-with", label: "Boards" },
  { href: "#examples", label: "Examples" },
  { href: DOCS.readme, label: "Docs", external: true },
];

export function Logo({ className }: { className?: string }) {
  return (
    <a href="#top" className={cx("flex items-center gap-2.5 font-semibold tracking-tight", className)}>
      <img src="/favicon.svg" alt="" className="size-7 drop-shadow-[0_0_12px_var(--accent-glow)]" />
      <span>
        py2<span className="text-accent">verilog</span>
      </span>
    </a>
  );
}

type Theme = "light" | "dark";

function useTheme(): [Theme, () => void] {
  const system = () => (window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
  const [theme, setTheme] = useState<Theme>(() => (load("py2v-theme") as Theme | null) ?? system());
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  return [
    theme,
    () =>
      setTheme((t) => {
        const next = t === "dark" ? "light" : "dark";
        save("py2v-theme", next);
        return next;
      }),
  ];
}

/** The in-page section currently under the top bar, for highlighting its link. */
function useActiveSection() {
  const [active, setActive] = useState<string>();
  useEffect(() => {
    const ids = NAV.filter((n) => !n.external).map((n) => n.href.slice(1));
    const onScroll = () => {
      const line = 120;
      // The nav is not in page order, so take the passed section nearest the line.
      let current: string | undefined;
      let best = -Infinity;
      for (const id of ids) {
        const top = document.getElementById(id)?.getBoundingClientRect().top;
        if (top !== undefined && top <= line && top > best) [current, best] = [id, top];
      }
      setActive(current);
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  return active;
}

/** A pill that slides under whichever link the pointer is over. */
function useHoverPill() {
  const [pill, setPill] = useState<{ left: number; width: number; on: boolean }>({ left: 0, width: 0, on: false });
  return {
    pill,
    enter: (e: MouseEvent<HTMLElement>) => {
      const el = e.currentTarget;
      setPill({ left: el.offsetLeft, width: el.offsetWidth, on: true });
    },
    leave: () => setPill((p) => ({ ...p, on: false })),
  };
}

export function Topbar({ version }: { version?: string }) {
  const [theme, toggleTheme] = useTheme();
  const [open, setOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const active = useActiveSection();
  const { pill, enter, leave } = useHoverPill();
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header
      className={cx(
        "glass-chrome sticky top-0 z-40 border-b transition-colors duration-200",
        scrolled || open ? "border-line" : "border-transparent",
      )}
    >
      <nav className={cx(CONTAINER, "flex h-16 items-center gap-6")} aria-label="Main">
        <div className="flex items-center gap-3">
          <Logo />
          {version && (
            <a
              href={DOCS.changelog}
              target="_blank"
              rel="noreferrer"
              title="Changelog"
              className="hidden rounded-full border border-line bg-surface px-2 py-0.5 font-mono text-[0.68rem] text-muted transition-colors hover:border-line-strong hover:text-fg xl:inline-block"
            >
              v{version}
            </a>
          )}
        </div>
        <ul className="relative hidden flex-1 items-center gap-1 lg:flex" onMouseLeave={leave}>
          <span
            aria-hidden
            className={cx(
              "absolute inset-y-0 my-auto h-8 rounded-md bg-hover transition-[left,width,opacity] duration-200 ease-out-soft",
              pill.on ? "opacity-100" : "opacity-0",
            )}
            style={{ left: pill.left, width: pill.width }}
          />
          {NAV.map((item) => {
            const current = !item.external && active === item.href.slice(1);
            return (
              <li key={item.label} className="relative" onMouseEnter={enter}>
                <a
                  href={item.href}
                  aria-current={current ? "true" : undefined}
                  {...(item.external ? { target: "_blank", rel: "noreferrer" } : {})}
                  className={cx("relative block rounded-md px-3 py-2 text-[13.5px] font-medium whitespace-nowrap transition-colors duration-100 hover:text-fg", current ? "text-fg" : "text-muted")}
                >
                  {item.label}
                  {item.external && <IconExternal className="ml-1 inline size-3 -translate-y-px opacity-60" />}
                  <span
                    aria-hidden
                    className={cx(
                      "absolute inset-x-3 -bottom-[13px] h-px bg-accent transition-[opacity,scale] duration-300 ease-out-soft",
                      current ? "opacity-100" : "scale-x-50 opacity-0",
                    )}
                  />
                </a>
              </li>
            );
          })}
        </ul>
        <div className="ml-auto flex items-center gap-1 lg:ml-0">
          <a href={REPO_URL} target="_blank" rel="noreferrer" aria-label="GitHub repository" className="rounded-md p-2.5 text-muted transition-colors hover:bg-hover hover:text-fg">
            <IconGithub />
          </a>
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
            className="cursor-pointer rounded-md p-2.5 text-muted transition-colors hover:bg-hover hover:text-fg"
          >
            {theme === "dark" ? <IconSun /> : <IconMoon />}
          </button>
          <LinkButton variant="primary" size="sm" href="#quickstart" className="ml-2 max-sm:hidden">
            Get started <IconArrow className="size-3.5" />
          </LinkButton>
          <button
            type="button"
            onClick={() => setOpen((o) => !o)}
            aria-label="Menu"
            aria-expanded={open}
            className="cursor-pointer rounded-md p-2.5 text-muted hover:bg-hover hover:text-fg lg:hidden"
          >
            {open ? <IconClose /> : <IconMenu />}
          </button>
        </div>
      </nav>
      {open && (
        <ul className={cx(CONTAINER, "border-t border-line py-3 lg:hidden")}>
          {NAV.map((item) => (
            <li key={item.label}>
              <a
                href={item.href}
                onClick={() => setOpen(false)}
                {...(item.external ? { target: "_blank", rel: "noreferrer" } : {})}
                className="block rounded-md px-3 py-2.5 text-sm font-medium text-fg-2 hover:bg-hover hover:text-fg"
              >
                {item.label}
              </a>
            </li>
          ))}
        </ul>
      )}
    </header>
  );
}
