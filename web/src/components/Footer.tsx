import { DOCS, REPO_URL } from "../lib/links.ts";
import { Logo } from "./Topbar.tsx";
import { IconArrow, IconGithub } from "./ui.tsx";

const COLUMNS = [
  {
    title: "Product",
    links: [
      { label: "Playground", href: "#playground" },
      { label: "Install", href: "#quickstart" },
      { label: "Peripherals", href: "#peripherals" },
      { label: "Features", href: "#features" },
      { label: "Pipeline", href: "#pipeline" },
    ],
  },
  {
    title: "Documentation",
    links: [
      { label: "Language reference", href: DOCS.language },
      { label: "FPGA guide", href: DOCS.fpga },
      { label: "Architecture", href: DOCS.architecture },
      { label: "Schematic viewer", href: DOCS.visualization },
      { label: "Web UI guide", href: DOCS.webUi },
    ],
  },
  {
    title: "Community",
    links: [
      { label: "GitHub", href: REPO_URL },
      { label: "Issues", href: DOCS.issues },
      { label: "Pull requests", href: DOCS.pulls },
      { label: "Contributing", href: DOCS.contributing },
      { label: "Changelog", href: DOCS.changelog },
    ],
  },
];

export function Footer({ version }: { version?: string }) {
  return (
    <footer className="border-t border-line">
      <div className="mx-auto grid max-w-[75rem] gap-10 px-4 py-14 sm:px-6 sm:grid-cols-3 md:grid-cols-[1.4fr_repeat(3,1fr)]">
        <div className="sm:col-span-3 md:col-span-1">
          <Logo />
          <p className="mt-4 max-w-xs text-sm leading-6 text-muted">
            An open-source compiler from Python to synthesizable Verilog. Written from scratch, verified in
            Icarus, linted by Verilator, synthesised by Yosys.
          </p>
          <a
            href={REPO_URL}
            target="_blank"
            rel="noreferrer"
            className="mt-5 inline-flex items-center gap-2 rounded-md border border-line px-3 py-1.5 font-mono text-xs text-fg-2 transition-colors hover:border-line-strong hover:text-fg"
          >
            <IconGithub /> ajsaliba/Verilog-Compiler
          </a>
        </div>
        {COLUMNS.map((col) => (
          <div key={col.title}>
            <h3 className="font-mono text-[0.72rem] font-semibold tracking-[0.1em] text-muted uppercase">{col.title}</h3>
            <ul className="mt-4 space-y-2.5">
              {col.links.map((l) => (
                <li key={l.label}>
                  <a
                    href={l.href}
                    {...(l.href.startsWith("http") ? { target: "_blank", rel: "noreferrer" } : {})}
                    className="text-sm text-fg-2 transition-colors hover:text-accent"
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
        <div className="mx-auto flex max-w-[75rem] flex-wrap items-center justify-between gap-2 px-4 py-5 font-mono text-xs text-muted sm:px-6">
          <span>
            © 2026 Antonios Saliba · Released under the{" "}
            <a href={DOCS.license} target="_blank" rel="noreferrer" className="underline-offset-4 hover:text-fg hover:underline">
              MIT License
            </a>
          </span>
          <span className="flex items-center gap-4">
            {version && <span>py2verilog v{version}</span>}
            <a href="#top" className="inline-flex items-center gap-1 hover:text-fg">
              Back to top <IconArrow className="size-3 -rotate-90" />
            </a>
          </span>
        </div>
      </div>
    </footer>
  );
}
