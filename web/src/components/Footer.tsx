import { DOCS, REPO_URL } from "../lib/links.ts";
import { Logo } from "./Topbar.tsx";
import { CONTAINER, IconArrow, IconGithub, cx } from "./ui.tsx";

const COLUMNS = [
  {
    title: "Product",
    links: [
      { label: "Install", href: "#quickstart" },
      { label: "Playground", href: "#playground" },
      { label: "Examples", href: "#examples" },
      { label: "Docs", href: DOCS.readme },
    ],
  },
  {
    title: "Resources",
    links: [
      { label: "Support", href: DOCS.issues },
      { label: "FPGA guide", href: DOCS.fpga },
      { label: "Changelog", href: DOCS.changelog },
      { label: "Releases", href: DOCS.releases },
    ],
  },
  {
    title: "Project",
    links: [
      { label: "About", href: "#about" },
      { label: "Contributing", href: DOCS.contributing },
      { label: "License", href: DOCS.license },
      { label: "GitHub", href: REPO_URL },
    ],
  },
];

export function Footer({ version }: { version?: string }) {
  return (
    <footer className="border-t border-line bg-surface">
      <div className={cx(CONTAINER, "grid gap-10 py-14 sm:grid-cols-3 md:grid-cols-[1.4fr_repeat(3,1fr)]")}>
        <div className="sm:col-span-3 md:col-span-1">
          <Logo />
          <p className="mt-4 text-sm text-muted">An independent open-source project.</p>
          <a href={REPO_URL} target="_blank" rel="noreferrer" aria-label="GitHub" className="mt-4 inline-flex rounded-md p-2 -ml-2 text-muted transition-colors hover:bg-hover hover:text-fg">
            <IconGithub className="size-5" />
          </a>
        </div>
        {COLUMNS.map((col) => (
          <div key={col.title}>
            <h2 className="eyebrow">{col.title}</h2>
            <ul className="mt-4 space-y-2.5">
              {col.links.map((l) => (
                <li key={l.label}>
                  <a
                    href={l.href}
                    {...(l.href.startsWith("http") ? { target: "_blank", rel: "noreferrer" } : {})}
                    className="text-sm text-fg-2 transition-colors duration-100 hover:text-fg"
                  >
                    {l.label}
                  </a>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <div className="border-t border-line">
        <div className={cx(CONTAINER, "flex flex-wrap items-center justify-between gap-2 py-5 font-mono text-xs text-muted")}>
          <span>
            © {new Date().getFullYear()} py2verilog · Built by{" "}
            <a href="#about" className="text-fg-2 transition-colors hover:text-fg">
              Antonios Saliba
            </a>{" "}
            ·{" "}
            <a href={REPO_URL} target="_blank" rel="noreferrer" className="text-fg-2 transition-colors hover:text-fg">
              github.com/ajsaliba/Verilog-Compiler
            </a>
          </span>
          <span className="flex items-center gap-4">
            {version && <span>v{version}</span>}
            <a href="#top" className="inline-flex items-center gap-1 hover:text-fg">
              Back to top <IconArrow className="size-3 -rotate-90" />
            </a>
          </span>
        </div>
      </div>
    </footer>
  );
}
