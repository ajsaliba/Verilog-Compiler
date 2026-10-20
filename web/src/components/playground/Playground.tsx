import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type {
  CompileResponse,
  CompileSuccess,
  Example,
  ExternMode,
  InfoResponse,
  PinFormat,
  PinsResponse,
  VerifyResponse,
} from "../../../shared/api.ts";
import { ApiError, api } from "../../lib/api.ts";
import { encodeSource, decodeSource, readHashCode } from "../../lib/share.ts";
import { load, save } from "../../lib/storage.ts";
import {
  Badge,
  Button,
  CopyButton,
  Em,
  IconAlert,
  IconDownload,
  IconPlay,
  IconShare,
  SectionHeader,
  Spinner,
  Tabs,
  cx,
} from "../ui.tsx";
import { Editor, type EditorHandle } from "./Editor.tsx";
import { Empty, IrPane, ModulesPane, PinsPane, SchematicPane, VerifyPane, VerilogPane } from "./Panes.tsx";

type Tab = "verilog" | "schematic" | "modules" | "pins" | "ir" | "verify";
const CATEGORY_ORDER = ["Basics", "Displays", "Communication", "Input & output"];
/** `#example=vga` opens an example (links from the landing page). */
const hashExample = () => /^#example=([\w-]+)$/.exec(window.location.hash)?.[1] ?? null;
const DRAFT_KEY = "py2v-draft";
const DEFAULT_EXAMPLE = "counter";

const FALLBACK = `from py2verilog import UInt, module


@module
def add_sub(a: UInt[8], b: UInt[8], sub: bool) -> {"result": UInt[8], "carry": bool}:
    full = a - b if sub else a + b
    return full[0:8], full[8]
`;

function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const exampleTitle = (name: string) => name.replace(/_/g, " ");

export function Playground({ info, infoError }: { info?: InfoResponse; infoError?: string }) {
  const examples = info?.examples ?? [];
  const [source, setSource] = useState<string | null>(null);
  const [example, setExample] = useState<string | null>(null);
  const [top, setTop] = useState("");
  const [lineComments, setLineComments] = useState(false);
  const [externs, setExterns] = useState<ExternMode>("omit");
  const [category, setCategory] = useState("Basics");
  const [live, setLive] = useState(true);
  const [tab, setTab] = useState<Tab>("verilog");
  const editor = useRef<EditorHandle>(null);

  // Initial script: a share link, then the saved draft, then the default example.
  useEffect(() => {
    if (source !== null || (!info && !infoError)) return;
    (async () => {
      const code = readHashCode();
      const shared = code ? await decodeSource(code) : null;
      if (shared !== null) return setSource(shared);
      const linked = examples.find((e) => e.name === hashExample());
      if (linked) return setSource(linked.source);
      const draft = load(DRAFT_KEY);
      if (draft) return setSource(draft);
      const first = examples.find((e) => e.name === DEFAULT_EXAMPLE) ?? examples[0];
      setExample(first?.name ?? null);
      setSource(first?.source ?? FALLBACK);
    })();
  }, [info, infoError, examples, source]);

  useEffect(() => {
    if (source === null) return;
    const match = examples.find((e) => e.source === source);
    setExample(match?.name ?? null);
    if (match) setCategory(match.category);
    save(DRAFT_KEY, match ? null : source);
  }, [source, examples]);

  /* --- compile ---------------------------------------------------------------- */

  const [result, setResult] = useState<CompileResponse | null>(null);
  const [compiling, setCompiling] = useState(false);
  const [serverError, setServerError] = useState<string>();
  const [modules, setModules] = useState<string[]>([]);
  const inflight = useRef<AbortController | null>(null);

  const compile = useCallback(async () => {
    if (source === null) return;
    inflight.current?.abort();
    const ctrl = new AbortController();
    inflight.current = ctrl;
    setCompiling(true);
    try {
      const r = await api.compile({ source, top: top || undefined, lineComments, externs }, ctrl.signal);
      setResult(r);
      setServerError(undefined);
      if (r.ok) setModules((prev) => (top ? [...new Set([...prev, ...r.modules.map((m) => m.name)])] : r.modules.map((m) => m.name)));
    } catch (e) {
      if ((e as Error).name !== "AbortError") setServerError((e as Error).message);
    } finally {
      if (inflight.current === ctrl) setCompiling(false);
    }
  }, [source, top, lineComments, externs]);

  useEffect(() => {
    if (!live || source === null) return;
    const t = setTimeout(compile, 350);
    return () => clearTimeout(t);
  }, [compile, live, source]);

  // While the script has an error, keep showing the last good output (dimmed).
  const [lastOk, setLastOk] = useState<CompileSuccess | null>(null);
  useEffect(() => {
    if (result?.ok) setLastOk(result);
  }, [result]);
  const ok = result?.ok ? result : lastOk;
  const stale = !!ok && !result?.ok;
  const error = result && !result.ok ? result.error : null;

  /* --- schematic (lazy: only while its tab is open) -------------------------------- */

  const [schematic, setSchematic] = useState<{ key: string; html?: string; error?: string }>({ key: "" });
  const [drawing, setDrawing] = useState(false);
  const schematicKey = ok && !stale ? `${top}\u0000${ok.verilog}` : "";
  useEffect(() => {
    if (tab !== "schematic" || !schematicKey || source === null || schematic.key === schematicKey) return;
    const ctrl = new AbortController();
    setDrawing(true);
    api
      .schematic({ source, top: top || undefined }, ctrl.signal)
      .then((r) => setSchematic({ key: schematicKey, ...(r.ok ? { html: r.html } : { html: schematic.html, error: r.error.message }) }))
      .catch((e: Error) => e.name !== "AbortError" && setSchematic({ key: schematicKey, error: e.message }))
      .finally(() => !ctrl.signal.aborted && setDrawing(false));
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, schematicKey]);

  /* --- pins (lazy, like the schematic) ---------------------------------------------- */

  const [pinFormat, setPinFormat] = useState<PinFormat>("xdc");
  const [pins, setPins] = useState<{ key: string; result?: PinsResponse; error?: string }>({ key: "" });
  const [pinning, setPinning] = useState(false);
  const pinsKey = schematicKey && `${schematicKey}\u0000${pinFormat}`;
  useEffect(() => {
    if (tab !== "pins" || !pinsKey || source === null || pins.key === pinsKey) return;
    const ctrl = new AbortController();
    setPinning(true);
    api
      .pins({ source, top: top || undefined, format: pinFormat }, ctrl.signal)
      .then((result) => setPins({ key: pinsKey, result }))
      .catch((e: Error) => e.name !== "AbortError" && setPins({ key: pinsKey, error: e.message }))
      .finally(() => !ctrl.signal.aborted && setPinning(false));
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, pinsKey]);

  /* --- verify ---------------------------------------------------------------------- */

  const [verifyResult, setVerifyResult] = useState<VerifyResponse | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [verifyError, setVerifyError] = useState<string>();
  const runVerify = async (cycles: number, seed: number) => {
    if (source === null) return;
    setVerifying(true);
    setVerifyError(undefined);
    try {
      setVerifyResult(await api.verify({ source, top: top || undefined, cycles, seed }));
    } catch (e) {
      setVerifyError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setVerifying(false);
    }
  };
  useEffect(() => setVerifyResult(null), [source, top]);
  useEffect(() => setLastOk(null), [top]);

  /* --- actions --------------------------------------------------------------------- */

  const [shared, setShared] = useState(false);
  const share = async () => {
    if (source === null) return;
    const url = new URL(window.location.href);
    url.hash = `code=${await encodeSource(source)}`;
    history.replaceState(null, "", url);
    await navigator.clipboard?.writeText(url.toString());
    setShared(true);
    setTimeout(() => setShared(false), 1600);
  };

  const pick = (e: Example) => {
    setSource(e.source);
    setTop("");
    setModules([]);
    if (readHashCode() || hashExample()) history.replaceState(null, "", window.location.pathname);
  };

  // Landing-page links (`#example=hdmi`) switch the playground to that example.
  useEffect(() => {
    const onHash = () => {
      const e = examples.find((x) => x.name === hashExample());
      if (!e) return;
      pick(e);
      document.getElementById("playground")?.scrollIntoView({ behavior: "smooth" });
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [examples]);

  const categories = CATEGORY_ORDER.filter((c) => examples.some((e) => e.category === c));
  const shown = examples.filter((e) => e.category === category);
  const hasExterns = !!ok?.modules.some((m) => m.extern);

  const selected = examples.find((e) => e.name === example);
  const verilogLines = useMemo(() => (ok ? ok.verilog.split("\n").length - 1 : 0), [ok]);
  const tabs = [
    { id: "verilog" as const, label: "Verilog" },
    { id: "schematic" as const, label: "Schematic" },
    { id: "modules" as const, label: "Modules", badge: ok ? <span className="text-muted">{ok.modules.length}</span> : undefined },
    { id: "pins" as const, label: "Pins" },
    { id: "ir" as const, label: "IR" },
    { id: "verify" as const, label: "Verify" },
  ];

  return (
    <section id="playground" className="border-b border-line px-4 py-20 sm:px-6 sm:py-24">
      <div className="mx-auto max-w-[90rem]">
        <SectionHeader eyebrow="Playground" title={<>Write Python. Get <Em>gates</Em>.</>}>
          Edit on the left; the Verilog, schematic and module summary update as you type. Press{" "}
          <kbd className="rounded border border-line bg-surface px-1.5 py-0.5 font-mono text-xs">Ctrl</kbd>+
          <kbd className="rounded border border-line bg-surface px-1.5 py-0.5 font-mono text-xs">Enter</kbd> to compile
          by hand.
        </SectionHeader>

        {/* Examples, by category */}
        {categories.length > 1 && (
          <Tabs
            label="Example categories"
            value={category}
            onChange={setCategory}
            items={categories.map((c) => ({
              id: c,
              label: c,
              badge: <span className="text-muted">{examples.filter((e) => e.category === c).length}</span>,
            }))}
            className="mb-2"
          />
        )}
        <div className="mb-4 flex flex-col gap-2 lg:flex-row lg:items-center lg:justify-between">
          <div role="group" aria-label="Examples" className="flex gap-1.5 overflow-x-auto pb-1 scrollbar-thin">
            {shown.map((e) => (
              <button
                key={e.name}
                type="button"
                onClick={() => pick(e)}
                aria-pressed={e.name === example}
                className={cx(
                  "shrink-0 cursor-pointer rounded-full border px-3.5 py-1.5 font-mono text-xs transition-colors",
                  e.name === example ? "border-accent-line bg-accent-soft text-accent" : "border-line text-muted hover:border-line-strong hover:text-fg",
                )}
              >
                {exampleTitle(e.name)}
              </button>
            ))}
          </div>
          <p className="truncate text-sm text-muted lg:max-w-[45%]" title={selected?.description}>
            {selected ? selected.description : examples.length ? "Your own script — pick an example to start over." : ""}
          </p>
        </div>

        <div className="grid gap-4 lg:grid-cols-2">
          {/* Editor panel */}
          <div data-spotlight className="spot-border flex h-[620px] flex-col overflow-hidden rounded-xl border border-line bg-surface shadow-panel">
            <div className="flex items-center gap-2 border-b border-line px-3 py-2">
              <span className="flex items-center gap-1.5 pr-2" aria-hidden>
                <span className="size-2.5 rounded-full bg-accent/70" />
                <span className="size-2.5 rounded-full bg-line-strong" />
                <span className="size-2.5 rounded-full bg-line-strong" />
              </span>
              <span className="font-mono text-xs text-fg-2">{example ? `${example}.py` : "playground.py"}</span>
              <div className="ml-auto flex items-center gap-0.5">
                <Button size="sm" variant="quiet" onClick={share} aria-label="Copy share link">
                  <IconShare /> <span className="hidden sm:inline">{shared ? "Link copied" : "Share"}</span>
                </Button>
                <Button size="sm" variant="quiet" onClick={() => source !== null && download(`${example ?? "playground"}.py`, source)} aria-label="Download Python">
                  <IconDownload /> <span className="hidden sm:inline">.py</span>
                </Button>
              </div>
            </div>
            <div className="min-h-0 flex-1">
              {source === null ? (
                <Empty>
                  {infoError ?? (
                    <span className="inline-flex items-center gap-2">
                      <Spinner /> Loading…
                    </span>
                  )}
                </Empty>
              ) : (
                <Editor ref={editor} value={source} onChange={setSource} onRun={compile} errorLine={error?.line} label="Python source" />
              )}
            </div>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line px-3 py-2.5">
              <label className="flex items-center gap-2 font-mono text-xs text-muted">
                top
                <select
                  value={top}
                  onChange={(e) => setTop(e.target.value)}
                  className="max-w-40 cursor-pointer rounded-md border border-line bg-page px-2 py-1 text-fg outline-none focus:border-line-strong"
                >
                  <option value="">all modules</option>
                  {modules.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex cursor-pointer items-center gap-2 font-mono text-xs text-muted">
                <input type="checkbox" checked={lineComments} onChange={(e) => setLineComments(e.target.checked)} className="accent-[var(--accent)]" />
                line comments
              </label>
              {hasExterns && (
                <label className="flex items-center gap-2 font-mono text-xs text-muted" title="What Extern modules (vendor primitives) become in the Verilog">
                  externs
                  <select
                    value={externs}
                    onChange={(e) => setExterns(e.target.value as ExternMode)}
                    className="cursor-pointer rounded-md border border-line bg-page px-2 py-1 text-fg outline-none focus:border-line-strong"
                  >
                    <option value="omit">omit</option>
                    <option value="stub">black-box stubs</option>
                    <option value="model">sim models</option>
                  </select>
                </label>
              )}
              <label className="flex cursor-pointer items-center gap-2 font-mono text-xs text-muted">
                <input type="checkbox" checked={live} onChange={(e) => setLive(e.target.checked)} className="accent-[var(--accent)]" />
                live
              </label>
              <Button variant="primary" size="sm" onClick={compile} disabled={source === null} className="ml-auto">
                {compiling ? <Spinner /> : <IconPlay className="size-3.5" />} Compile
              </Button>
            </div>
          </div>

          {/* Output panel */}
          <div data-spotlight className="spot-border flex h-[620px] flex-col overflow-hidden rounded-xl border border-line bg-surface shadow-panel">
            <div className="flex items-center gap-2 border-b border-line px-2 py-1.5">
              <Tabs label="Output" items={tabs} value={tab} onChange={setTab} className="min-w-0 flex-1" />
              {ok && !stale && tab === "verilog" && (
                <div className="flex shrink-0 items-center">
                  <CopyButton text={ok.verilog} />
                  <Button size="sm" variant="quiet" onClick={() => download(`${top || ok.top}.v`, ok.verilog)} aria-label="Download Verilog">
                    <IconDownload /> <span className="hidden sm:inline">.v</span>
                  </Button>
                </div>
              )}
            </div>
            <div className="relative min-h-0 flex-1 bg-page/50">
              {serverError && !ok ? (
                <Empty>{serverError}</Empty>
              ) : !ok && tab !== "verify" ? (
                <Empty>
                  {error ? (
                    "Fix the error below to see the output."
                  ) : (
                    <span className="inline-flex items-center gap-2">
                      <Spinner /> Compiling…
                    </span>
                  )}
                </Empty>
              ) : tab === "verify" ? (
                <VerifyPane available={info?.iverilog} running={verifying} result={verifyResult} error={verifyError} onRun={runVerify} />
              ) : (
                <div className={cx("h-full transition-opacity", stale && "opacity-40")} aria-hidden={stale}>
                  {tab === "verilog" ? (
                    <VerilogPane result={ok!} />
                  ) : tab === "schematic" ? (
                    <SchematicPane html={schematic.html} loading={drawing} error={schematic.html ? undefined : schematic.error} />
                  ) : tab === "modules" ? (
                    <ModulesPane result={ok!} onGoto={(line) => editor.current?.goto(line)} />
                  ) : tab === "pins" ? (
                    <PinsPane
                      format={pinFormat}
                      onFormat={setPinFormat}
                      result={pins.result}
                      loading={pinning}
                      error={pins.error}
                      top={top || ok!.top}
                    />
                  ) : (
                    <IrPane result={ok!} />
                  )}
                </div>
              )}

              {error && (
                <div role="alert" className="absolute inset-x-3 bottom-3 rounded-lg border border-danger/40 bg-elevated/95 p-4 shadow-panel backdrop-blur">
                  <div className="flex items-start gap-3">
                    <IconAlert className="mt-0.5 text-danger" />
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-semibold">{error.message}</p>
                      {error.hint && <p className="mt-1 text-sm text-muted">hint: {error.hint}</p>}
                      <pre className="mt-3 overflow-x-auto font-mono text-[11.5px] leading-5 text-fg-2 scrollbar-thin">{error.formatted}</pre>
                    </div>
                    {error.line && (
                      <Button size="sm" variant="ghost" onClick={() => editor.current?.goto(error.line!, error.col ?? 1)}>
                        line {error.line}
                      </Button>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Status bar */}
        <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 px-1 font-mono text-[11.5px] text-muted" aria-live="polite">
          <span className="flex items-center gap-2">
            <span className={cx("size-2 rounded-full", serverError ? "bg-danger" : error ? "bg-danger" : ok ? "bg-sea" : "bg-line-strong", compiling && "animate-pulse")} />
            {serverError ? "server unreachable" : error ? `error${error.line ? ` at line ${error.line}:${error.col}` : ""}` : ok ? `compiled in ${ok.elapsedMs.toFixed(1)} ms` : "waiting"}
          </span>
          {ok && (
            <>
              <span>
                {ok.modules.length} module{ok.modules.length === 1 ? "" : "s"} · top <span className="text-fg-2">{ok.top}</span>
              </span>
              <span>{verilogLines} lines of Verilog</span>
            </>
          )}
          {ok && ok.warnings.length > 0 && (
            <span className="text-accent" title={ok.warnings.map((w) => w.text).join("\n")}>
              {ok.warnings.length} warning{ok.warnings.length === 1 ? "" : "s"}
            </span>
          )}
          <span className="ml-auto flex items-center gap-2">
            {info && <Badge tone={info.iverilog ? "sea" : "muted"}>iverilog {info.iverilog ? "ready" : "missing"}</Badge>}
            {info && <span>py2verilog v{info.version}</span>}
          </span>
        </div>
      </div>
    </section>
  );
}
