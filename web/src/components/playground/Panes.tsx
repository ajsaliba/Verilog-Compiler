import { type ReactNode, useState } from "react";
import type { CompileSuccess, ModuleSummary, Port, VerifyResponse } from "../../../shared/api.ts";
import { highlightVerilog } from "../../lib/highlight.ts";
import { Badge, Button, CodeView, IconPlay, IconShield, Spinner, cx } from "../ui.tsx";

const plain = (text: string) => [{ kind: "plain" as const, text }];

export function VerilogPane({ result }: { result: CompileSuccess }) {
  return <CodeView code={result.verilog} highlight={highlightVerilog} className="h-full py-4" />;
}

export function IrPane({ result }: { result: CompileSuccess }) {
  return <CodeView code={result.ir} highlight={plain} className="h-full py-4 text-fg-2" />;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="grid h-full place-items-center p-8 text-center text-sm text-muted">{children}</div>;
}

/* --- Schematic ------------------------------------------------------------------ */

export function SchematicPane({ html, loading, error }: { html?: string; loading: boolean; error?: string }) {
  if (error) return <Empty>{error}</Empty>;
  if (!html)
    return (
      <Empty>
        <span className="inline-flex items-center gap-2">
          <Spinner /> Drawing the circuit…
        </span>
      </Empty>
    );
  return (
    <div className="relative h-full">
      {/* The viewer is `py2verilog viz` output: self-contained, sandboxed without same-origin access. */}
      <iframe title="Schematic" srcDoc={html} sandbox="allow-scripts allow-downloads" className="size-full border-0 bg-white" />
      {loading && (
        <span className="absolute top-3 right-3 inline-flex items-center gap-1.5 rounded-full border border-line bg-page/90 px-2.5 py-1 font-mono text-[11px] text-muted">
          <Spinner /> updating
        </span>
      )}
    </div>
  );
}

/* --- Modules -------------------------------------------------------------------- */

function PortRow({ port, dir }: { port: Port; dir: "in" | "out" }) {
  return (
    <li className="flex items-center justify-between gap-3 py-1.5 font-mono text-[12.5px]">
      <span className="flex items-center gap-2">
        <span className={cx("w-7 text-[10px] font-semibold uppercase", dir === "in" ? "text-sea" : "text-accent")}>{dir}</span>
        <span>{port.name}</span>
        {port.role !== "data" && <Badge>{port.role}</Badge>}
      </span>
      <span className="tok-type">{port.type}</span>
    </li>
  );
}

function ModuleCard({ m, onGoto }: { m: ModuleSummary; onGoto: (line: number) => void }) {
  const bits = (ports: Port[]) => ports.reduce((n, p) => n + (p.width ?? 0), 0);
  return (
    <article className="rounded-xl border border-line bg-page p-5 transition-colors hover:border-line-strong">
      <header className="flex flex-wrap items-center gap-2">
        <h3 className="font-mono text-[15px] font-semibold">{m.name}</h3>
        {m.top && <Badge tone="accent">top</Badge>}
        {m.registers.length > 0 ? <Badge tone="sea">sequential</Badge> : <Badge>combinational</Badge>}
        {m.line && (
          <button type="button" onClick={() => onGoto(m.line!)} className="ml-auto cursor-pointer font-mono text-[11px] text-muted hover:text-accent">
            line {m.line} →
          </button>
        )}
      </header>
      {m.doc && <p className="mt-2 text-sm leading-6 text-muted">{m.doc.split("\n")[0]}</p>}
      <dl className="mt-4 grid grid-cols-4 gap-2 text-center">
        {[
          ["in", `${bits(m.inputs)}b`],
          ["out", `${bits(m.outputs)}b`],
          ["regs", m.registers.length],
          ["inst", m.instances.length],
        ].map(([k, v]) => (
          <div key={k} className="rounded-lg border border-line bg-surface/60 py-2">
            <dd className="font-mono text-sm font-semibold">{v}</dd>
            <dt className="font-mono text-[10px] tracking-wider text-muted uppercase">{k}</dt>
          </div>
        ))}
      </dl>
      <ul className="mt-4 divide-y divide-line">
        {m.inputs.map((p) => <PortRow key={p.name} port={p} dir="in" />)}
        {m.outputs.map((p) => <PortRow key={p.name} port={p} dir="out" />)}
      </ul>
      {(m.registers.length > 0 || m.memories.length > 0 || m.instances.length > 0) && (
        <div className="mt-4 flex flex-wrap gap-1.5">
          {m.registers.map((r) => <Badge key={`r-${r}`} tone="sea">reg {r}</Badge>)}
          {m.memories.map((r) => <Badge key={`m-${r}`} tone="sea">mem {r}</Badge>)}
          {m.instances.map((r, i) => <Badge key={`i-${i}`}>inst {r}</Badge>)}
        </div>
      )}
    </article>
  );
}

export function ModulesPane({ result, onGoto }: { result: CompileSuccess; onGoto: (line: number) => void }) {
  return (
    <div className="grid h-full content-start gap-3 overflow-auto p-4 scrollbar-thin xl:grid-cols-2">
      {result.modules.map((m) => <ModuleCard key={m.name} m={m} onGoto={onGoto} />)}
    </div>
  );
}

/* --- Verify --------------------------------------------------------------------- */

export function VerifyPane({
  available,
  running,
  result,
  error,
  onRun,
}: {
  available: boolean | undefined;
  running: boolean;
  result: VerifyResponse | null;
  error?: string;
  onRun: (cycles: number, seed: number) => void;
}) {
  const [cycles, setCycles] = useState(200);
  const [seed, setSeed] = useState(0);
  const field = "w-24 rounded-md border border-line bg-page px-2.5 py-1.5 font-mono text-sm text-fg outline-none focus:border-line-strong";
  return (
    <div className="h-full overflow-auto p-5 scrollbar-thin">
      <div className="flex items-start gap-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-lg border border-sea/40 bg-sea-soft text-sea">
          <IconShield />
        </span>
        <div>
          <h3 className="font-semibold">Differential simulation</h3>
          <p className="mt-1 text-sm leading-6 text-muted">
            Random input vectors are run through py2verilog's Python reference model and through the generated
            Verilog in Icarus Verilog; every output is compared on every cycle.
          </p>
        </div>
      </div>
      {available === false ? (
        <div className="mt-5 rounded-lg border border-line bg-surface p-4 text-sm leading-6 text-muted">
          Icarus Verilog was not found on the server. Install it (<code className="font-mono text-fg-2">apt install iverilog</code>,{" "}
          <code className="font-mono text-fg-2">brew install icarus-verilog</code> or MSYS2) or set{" "}
          <code className="font-mono text-fg-2">PY2VERILOG_TOOLS</code> to the directory holding <code className="font-mono">iverilog</code>, then restart the server.
        </div>
      ) : (
        <form
          className="mt-5 flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            onRun(cycles, seed);
          }}
        >
          <label className="grid gap-1 font-mono text-[11px] tracking-wider text-muted uppercase">
            Cycles
            <input type="number" min={1} max={5000} value={cycles} onChange={(e) => setCycles(Number(e.target.value) || 1)} className={field} />
          </label>
          <label className="grid gap-1 font-mono text-[11px] tracking-wider text-muted uppercase">
            Seed
            <input type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value) || 0)} className={field} />
          </label>
          <Button type="submit" variant="primary" size="sm" disabled={running} className="min-h-[34px]">
            {running ? <Spinner /> : <IconPlay className="size-3.5" />} {running ? "Simulating…" : "Run verification"}
          </Button>
        </form>
      )}
      {error && <p className="mt-5 text-sm text-danger">{error}</p>}
      {result && "error" in result && !result.ok && result.error && (
        <p className="mt-5 text-sm text-danger">Fix the compile error first: {result.error.message}</p>
      )}
      {result?.results && result.results.length > 0 && (
        <ul className="mt-6 space-y-2">
          {result.results.map((r) => (
            <li key={r.module} className={cx("rounded-lg border p-3.5", r.ok ? "border-sea/40 bg-sea-soft" : "border-danger/40 bg-danger-soft")}>
              <div className="flex items-center justify-between gap-3 font-mono text-sm">
                <span className="font-semibold">{r.module}</span>
                <span className={r.ok ? "text-sea" : "text-danger"}>
                  {r.ok ? "✓ pass" : "✗ mismatch"} · {r.cycles} cycles
                </span>
              </div>
              {!r.ok && (
                <pre className="mt-3 max-h-56 overflow-auto rounded-md bg-page/70 p-3 font-mono text-[11.5px] leading-5 text-fg-2 scrollbar-thin">
                  {(r.mismatches.length ? r.mismatches : [r.log]).join("\n")}
                </pre>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
