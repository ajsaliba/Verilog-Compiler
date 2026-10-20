import { useEffect, useState } from "react";
import { DOCS, REPO_URL } from "../lib/links.ts";
import { load, save } from "../lib/storage.ts";
import { IconClose, IconGithub, IconMenu, IconMoon, IconSun, cx } from "./ui.tsx";

export const NAV = [
  { href: "#playground", label: "Playground" },
  { href: "#quickstart", label: "Install" },
  { href: "#features", label: "Features" },
  { href: "#pipeline", label: "Pipeline" },
  { href: "#language", label: "Language" },
  { href: DOCS.language, label: "Docs", external: true },
];

export function Logo({ className }: { className?: string }) {
  return (
    <a href="#top" className={cx("flex items-center gap-2.5 font-semibold tracking-tight", className)}>
      <img src="/favicon.svg" alt="" className="size-7 drop-shadow-[0_0_12px_var(--accent-soft)]" />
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

export function Topbar() {
  const [theme, toggleTheme] = useTheme();
  const [open, setOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header
      className={cx(
        "sticky top-0 z-40 border-b backdrop-blur-md transition-colors",
        scrolled || open ? "border-line bg-page/85" : "border-transparent bg-page/40",
      )}
    >
      <nav className="mx-auto flex h-16 max-w-[75rem] items-center gap-6 px-4 sm:px-6" aria-label="Main">
        <Logo />
        <ul className="hidden flex-1 items-center gap-1 md:flex">
          {NAV.map((item) => (
            <li key={item.label}>
              <a
                href={item.href}
                {...(item.external ? { target: "_blank", rel: "noreferrer" } : {})}
                className="rounded-md px-3 py-2 text-sm text-muted transition-colors hover:bg-surface hover:text-fg"
              >
                {item.label}
              </a>
            </li>
          ))}
        </ul>
        <div className="ml-auto flex items-center gap-1 md:ml-0">
          <a href={REPO_URL} target="_blank" rel="noreferrer" aria-label="GitHub repository" className="rounded-md p-2.5 text-muted transition-colors hover:bg-surface hover:text-fg">
            <IconGithub />
          </a>
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
            className="cursor-pointer rounded-md p-2.5 text-muted transition-colors hover:bg-surface hover:text-fg"
          >
            {theme === "dark" ? <IconSun /> : <IconMoon />}
          </button>
          <button
            type="button"
            onClick={() => setOpen((o) => !o)}
            aria-label="Menu"
            aria-expanded={open}
            className="cursor-pointer rounded-md p-2.5 text-muted hover:bg-surface hover:text-fg md:hidden"
          >
            {open ? <IconClose /> : <IconMenu />}
          </button>
        </div>
      </nav>
      {open && (
        <ul className="border-t border-line px-4 py-3 md:hidden">
          {NAV.map((item) => (
            <li key={item.label}>
              <a
                href={item.href}
                onClick={() => setOpen(false)}
                {...(item.external ? { target: "_blank", rel: "noreferrer" } : {})}
                className="block rounded-md px-3 py-2.5 text-sm text-fg-2 hover:bg-surface hover:text-fg"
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
