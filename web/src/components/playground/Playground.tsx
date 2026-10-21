import { type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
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
import { ApiError, IN_BROWSER, api } from "../../lib/api.ts";
import { DOCS } from "../../lib/links.ts";
import { encodeSource, decodeSource, readHashCode } from "../../lib/share.ts";
import { load, save } from "../../lib/storage.ts";
import {
  Badge,
  Button,
  CopyButton,
  IconAlert,
  IconCode,
  IconDownload,
  IconExpand,
  IconPlay,
  IconShare,
  IconShrink,
  IconSliders,
  SectionHeader,
  Spinner,
  Switch,
  Tabs,
  cx,
  usePopover,
} from "../ui.tsx";
import { Editor, type EditorHandle } from "./Editor.tsx";
import { ExamplePicker } from "./ExamplePicker.tsx";
import { Empty, IrPane, ModulesPane, PinsPane, SchematicPane, VerifyPane, VerilogPane } from "./Panes.tsx";

type Tab = "verilog" | "schematic" | "modules" | "pins" | "ir" | "verify";
/** Below `lg` the editor and the output share one pane; this picks which one shows. */
type View = "code" | "output";
/** `#example=vga` opens an example (links from the landing page). */
const hashExample = () => /^#example=([\w-]+)$/.exec(window.location.hash)?.[1] ?? null;
const DRAFT_KEY = "py2v-draft";
const SPLIT_KEY = "py2v-split";
const DEFAULT_EXAMPLE = "counter";
const narrow = () => window.matchMedia("(max-width: 1023.98px)").matches;
const MOD_KEY = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl";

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

/** The editor/output split on wide screens: drag, arrow keys, or double-click to reset. */
function useSplit() {
  const [split, setSplit] = useState(() => {
    const v = Number(load(SPLIT_KEY));
    return v >= 0.25 && v <= 0.75 ? v : 0.5;
  });
  const [dragging, setDragging] = useState(false);
  const body = useRef<HTMLDivElement>(null);
  const clamp = (v: number) => Math.min(0.75, Math.max(0.25, v));
  const commit = (v: number) => {
    setSplit(clamp(v));
    save(SPLIT_KEY, clamp(v).toFixed(3));
  };
  const handle = {
    role: "separator",
    tabIndex: 0,
    "aria-orientation": "vertical" as const,
    "aria-label": "Resize the editor and output panes",
    "aria-valuemin": 25,
    "aria-valuemax": 75,
    "aria-valuenow": Math.round(split * 100),
    onPointerDown: (e: PointerEvent<HTMLDivElement>) => {
      e.currentTarget.setPointerCapture(e.pointerId);
      setDragging(true);
    },
    onPointerMove: (e: PointerEvent<HTMLDivElement>) => {
      const r = body.current?.getBoundingClientRect();
      if (dragging && r) setSplit(clamp((e.clientX - r.left) / r.width));
    },
    onPointerUp: () => {
      setDragging(false);
      save(SPLIT_KEY, split.toFixed(3));
    },
    onDoubleClick: () => commit(0.5),
    onKeyDown: (e: KeyboardEvent) => {
      const step = e.key === "ArrowLeft" ? -0.05 : e.key === "ArrowRight" ? 0.05 : 0;
      if (!step) return;
      e.preventDefault();
      commit(split + step);
    },
  };
  return { split, dragging, body, handle };
}

/** Full-screen workbench: Escape leaves it, and the page underneath stops scrolling. */
function useFullscreen() {
  const [full, setFull] = useState(false);
  useEffect(() => {
    if (!full) return;
    const root = document.documentElement;
    const before = root.style.overflow;
    root.style.overflow = "hidden";
    const onKey = (e: globalThis.KeyboardEvent) => e.key === "Escape" && setFull(false);
    document.addEventListener("keydown", onKey);
    return () => {
      root.style.overflow = before;
      document.removeEventListener("keydown", onKey);
    };
  }, [full]);
  return [full, setFull] as const;
}

function ToolButton({ label, onClick, children, className, ...rest }: { label: string; onClick?: () => void; children: ReactNode; className?: string; "aria-expanded"?: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      className={cx("grid size-9 shrink-0 cursor-pointer place-items-center rounded-md text-muted transition-colors hover:bg-hover hover:text-fg", className)}
      {...rest}
    >
      {children}
    </button>
  );
}

function OptionsMenu({ children }: { children: ReactNode }) {
  const { open, setOpen, ref } = usePopover();
  return (
    <div ref={ref} className="sm:relative">
      <ToolButton label="Compiler options" onClick={() => setOpen((o) => !o)} aria-expanded={open} className={cx(open && "bg-hover text-fg")}>
        <IconSliders />
      </ToolButton>
      {open && (
        <div
          role="dialog"
          aria-label="Compiler options"
          className="absolute top-full z-40 mt-2 origin-top-right max-sm:inset-x-2 sm:right-0 sm:w-72 animate-[pop_0.16s_var(--ease-out-soft)] rounded-lg border border-line glass-float p-2 shadow-panel"
        >
          {children}
        </div>
      )}
    </div>
  );
}

const optionLabel = "px-2 pt-1 pb-1.5 font-mono text-[10.5px] font-semibold tracking-[0.1em] text-muted uppercase";
const optionSelect = "mx-2 mb-2 w-[calc(100%-1rem)] cursor-pointer rounded-md border border-line bg-page px-2.5 py-2 font-mono text-xs text-fg outline-none focus:border-line-strong";

export function Playground({ info, infoError }: { info?: InfoResponse; infoError?: string }) {
  const examples = info?.examples ?? [];
  const [source, setSource] = useState<string | null>(null);
  const [example, setExample] = useState<string | null>(null);
  const [top, setTop] = useState("");
  const [lineComments, setLineComments] = useState(false);
  const [externs, setExterns] = useState<ExternMode>("omit");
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

  const [view, setView] = useState<View>("code");
  const [full, setFull] = useFullscreen();
  const { split, dragging, body, handle } = useSplit();
  // On a narrow screen, compiling by hand shows what it produced.
  const run = () => {
    compile();
    if (narrow()) setView("output");
  };

  const hasExterns = !!ok?.modules.some((m) => m.extern);
  const selected = examples.find((e) => e.name === example);
  const fileName = `${example ?? "playground"}.py`;
  const verilogLines = useMemo(() => (ok ? ok.verilog.split("\n").length - 1 : 0), [ok]);
  const tabs = [
    { id: "verilog" as const, label: "Verilog" },
    { id: "schematic" as const, label: "Schematic" },
    { id: "modules" as const, label: "Modules", badge: ok ? <span className="text-muted">{ok.modules.length}</span> : undefined },
    { id: "pins" as const, label: "Pins" },
    { id: "ir" as const, label: "IR" },
    { id: "verify" as const, label: "Verify" },
  ];
  const failed = !!serverError || !!error;
  const statusDot = cx("size-2 shrink-0 rounded-full", failed ? "bg-danger" : ok ? "bg-sea" : "bg-line-strong", compiling && "animate-pulse");
  const statusText = serverError
    ? IN_BROWSER
      ? "compiler failed to load"
      : "server unreachable"
    : error
      ? `error${error.line ? ` at line ${error.line}:${error.col}` : ""}`
      : compiling && !ok
        ? "compiling…"
        : ok
          ? `compiled in ${ok.elapsedMs.toFixed(1)} ms`
          : "waiting";

  const errorCard = error && (
    <div role="alert" className="absolute inset-x-3 bottom-3 z-10 max-h-[70%] overflow-auto rounded-lg border border-danger/40 bg-elevated/95 p-4 shadow-panel backdrop-blur scrollbar-thin">
      <div className="flex items-start gap-3">
        <IconAlert className="mt-0.5 text-danger" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold">{error.message}</p>
          {error.hint && <p className="mt-1 text-sm text-muted">hint: {error.hint}</p>}
          <pre className="mt-3 overflow-x-auto font-mono text-[11.5px] leading-5 text-fg-2 scrollbar-thin">{error.formatted}</pre>
        </div>
        {error.line && (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setView("code");
              editor.current?.goto(error.line!, error.col ?? 1);
            }}
          >
            line {error.line}
          </Button>
        )}
      </div>
    </div>
  );

  return (
    <section id="playground" className="scroll-mt-16 py-12 sm:py-16">
      <div>
        <SectionHeader title="Playground" link="How it works" href={DOCS.readme} />
        <p className="mb-6 max-w-2xl text-[0.95rem] leading-7 text-muted">
          <span className="max-lg:hidden">Edit the Python on the left; the hardware on the right updates as you type.</span>
          <span className="lg:hidden">Edit the Python, then switch to Output to see the hardware it becomes.</span>
          <span className="pointer-coarse:hidden">
            {" "}Press <kbd className="rounded border border-line bg-surface px-1.5 py-0.5 font-mono text-xs">{MOD_KEY}</kbd>+
            <kbd className="rounded border border-line bg-surface px-1.5 py-0.5 font-mono text-xs">Enter</kbd> to compile by hand.
          </span>
        </p>

        {/* The workbench: toolbar, editor | output, status bar. Full screen pins it to the viewport. */}
        <div
          data-spotlight
          className={cx(
            "flex flex-col border-line bg-surface",
            full ? "fixed inset-0 z-[60] h-dvh" : "spot-border rounded-lg border shadow-panel",
          )}
        >
          {/* Toolbar */}
          <div className={cx("relative z-30 flex items-center gap-1.5 border-b border-line bg-surface px-2 py-2 sm:gap-2 sm:px-3", !full && "rounded-t-lg")}>
            <ExamplePicker examples={examples} current={example} fileName={fileName} onPick={pick} />
            {!example && source !== null && <Badge>edited</Badge>}
            <p className="hidden min-w-0 flex-1 truncate pl-1 text-sm text-muted md:block" title={selected?.description}>
              {selected ? selected.description : "Your own script. Pick an example to start over."}
            </p>
            <div className="ml-auto flex items-center gap-0.5 md:ml-0">
              <ToolButton label={shared ? "Link copied" : "Copy share link"} onClick={share} className={cx(shared && "text-sea")}>
                <IconShare />
              </ToolButton>
              <ToolButton label={`Download ${fileName}`} onClick={() => source !== null && download(fileName, source)} className="max-sm:hidden">
                <IconDownload />
              </ToolButton>
              <OptionsMenu>
                <p className={optionLabel}>Top module</p>
                <select value={top} onChange={(e) => setTop(e.target.value)} className={optionSelect}>
                  <option value="">All modules</option>
                  {modules.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </select>
                {hasExterns && (
                  <>
                    <p className={optionLabel}>Extern modules</p>
                    <select value={externs} onChange={(e) => setExterns(e.target.value as ExternMode)} className={optionSelect}>
                      <option value="omit">Omit (vendor primitives)</option>
                      <option value="stub">Black-box stubs</option>
                      <option value="model">Simulation models</option>
                    </select>
                  </>
                )}
                <div className="mt-1 border-t border-line pt-1">
                  <Switch checked={live} onChange={setLive} label="Compile as you type" />
                  <Switch checked={lineComments} onChange={setLineComments} label="Source line comments" />
                </div>
                <button
                  type="button"
                  onClick={() => source !== null && download(fileName, source)}
                  className="mt-1 flex w-full cursor-pointer items-center gap-2 rounded-sm border-t border-line px-2 py-2.5 text-sm text-fg-2 hover:bg-hover sm:hidden"
                >
                  <IconDownload /> Download {fileName}
                </button>
              </OptionsMenu>
              <ToolButton label={full ? "Exit full screen" : "Full screen"} onClick={() => setFull((f) => !f)}>
                {full ? <IconShrink /> : <IconExpand />}
              </ToolButton>
            </div>
            <Button variant="primary" size="sm" onClick={run} disabled={source === null} className="ml-1 min-h-9 max-[479px]:w-9 max-[479px]:px-0" title={`Compile (${MOD_KEY}+Enter)`} aria-label="Compile">
              {compiling ? <Spinner /> : <IconPlay className="size-3.5" />}
              <span className="max-[479px]:hidden">Compile</span>
              <kbd className="hidden rounded border border-on-primary/30 px-1 font-mono text-[10px] opacity-80 xl:inline pointer-coarse:hidden">{MOD_KEY} ↵</kbd>
            </Button>
          </div>

          {/* Narrow screens: one pane at a time */}
          <div role="tablist" aria-label="Pane" className="grid grid-cols-2 gap-1 border-b border-line bg-surface p-1.5 lg:hidden">
            {(["code", "output"] as const).map((v) => (
              <button
                key={v}
                type="button"
                role="tab"
                aria-selected={view === v}
                onClick={() => setView(v)}
                className={cx(
                  "flex h-9 cursor-pointer items-center justify-center gap-2 rounded-md font-mono text-xs font-medium transition-colors",
                  view === v ? "bg-page text-fg shadow-sm ring-1 ring-line" : "text-muted hover:text-fg",
                )}
              >
                {v === "code" ? (
                  <>
                    <IconCode className="size-3.5" /> Python
                  </>
                ) : (
                  <>
                    <span className={statusDot} /> Output
                  </>
                )}
              </button>
            ))}
          </div>

          {/* Panes */}
          <div
            ref={body}
            style={{ "--split": `${split * 100}%` } as CSSProperties}
            className={cx(
              "grid min-h-0 grid-rows-[minmax(0,1fr)] lg:grid-cols-[minmax(0,var(--split))_1px_minmax(0,1fr)]",
              full ? "flex-1" : "h-[clamp(20rem,calc(100dvh-14rem),46rem)]",
              dragging && "cursor-col-resize select-none [&_iframe]:pointer-events-none",
            )}
          >
            {/* Editor */}
            <div className={cx("relative min-h-0 bg-page/40", view !== "code" && "max-lg:hidden")}>
              {source === null ? (
                <Empty>
                  {infoError ?? (
                    <span className="inline-flex items-center gap-2">
                      <Spinner /> {IN_BROWSER ? "Loading the compiler into your browser…" : "Loading…"}
                    </span>
                  )}
                </Empty>
              ) : (
                <Editor ref={editor} value={source} onChange={setSource} onRun={run} errorLine={error?.line} label="Python source" />
              )}
              {/* On a narrow screen the output (and its error card) is hidden: point at the error here. */}
              {error && (
                <button
                  type="button"
                  onClick={() => (error.line ? editor.current?.goto(error.line, error.col ?? 1) : setView("output"))}
                  className="absolute inset-x-2 bottom-2 z-20 flex cursor-pointer items-center gap-2 rounded-lg border border-danger/40 bg-elevated/95 px-3 py-2.5 text-left shadow-panel backdrop-blur lg:hidden"
                >
                  <IconAlert className="text-danger" />
                  <span className="min-w-0 flex-1 truncate text-sm">{error.message}</span>
                  {error.line && <span className="font-mono text-[11px] text-muted">line {error.line}</span>}
                </button>
              )}
            </div>

            {/* Resize handle */}
            <div
              {...handle}
              className="group relative z-20 hidden cursor-col-resize bg-line outline-none lg:block"
            >
              <span className="absolute inset-y-0 -left-1.5 w-3.5" />
              <span
                className={cx(
                  "absolute top-1/2 left-1/2 h-10 w-1 -translate-x-1/2 -translate-y-1/2 rounded-full transition-colors",
                  dragging ? "bg-accent" : "bg-line-strong group-hover:bg-accent group-focus-visible:bg-accent",
                )}
              />
            </div>

            {/* Output */}
            <div className={cx("flex min-h-0 min-w-0 flex-col", view !== "output" && "max-lg:hidden")}>
              <div className="flex items-center gap-1 border-b border-line px-1.5 py-1.5">
                <Tabs label="Output" items={tabs} value={tab} onChange={setTab} className="mask-x min-w-0 flex-1 max-sm:gap-0.5 max-sm:[&>button]:px-2.5" />
                {ok && !stale && tab === "verilog" && (
                  <div className="flex shrink-0 items-center max-sm:hidden">
                    <CopyButton text={ok.verilog} label="Copy Verilog" compact />
                    <ToolButton label="Download Verilog" onClick={() => download(`${top || ok.top}.v`, ok.verilog)}>
                      <IconDownload />
                    </ToolButton>
                  </div>
                )}
              </div>
              <div className="relative min-h-0 flex-1 bg-page/50">
                {serverError && !ok ? (
                  <Empty>{serverError}</Empty>
                ) : !ok && tab !== "verify" ? (
                  <Empty>
                    {error ? (
                      "Fix the error to see the output."
                    ) : (
                      <span className="inline-flex items-center gap-2">
                        <Spinner /> Compiling…
                      </span>
                    )}
                  </Empty>
                ) : tab === "verify" ? (
                  <VerifyPane available={info?.iverilog} runtime={info?.runtime} running={verifying} result={verifyResult} error={verifyError} onRun={runVerify} />
                ) : (
                  <div className={cx("h-full transition-opacity", stale && "opacity-40")} aria-hidden={stale}>
                    {tab === "verilog" ? (
                      <>
                        <VerilogPane result={ok!} />
                        {!stale && (
                          <div className="absolute top-2 right-2 flex items-center rounded-lg border border-line bg-elevated/90 shadow-panel backdrop-blur sm:hidden">
                            <CopyButton text={ok!.verilog} label="Copy Verilog" compact />
                            <ToolButton label="Download Verilog" onClick={() => download(`${top || ok!.top}.v`, ok!.verilog)}>
                              <IconDownload />
                            </ToolButton>
                          </div>
                        )}
                      </>
                    ) : tab === "schematic" ? (
                      <SchematicPane html={schematic.html} loading={drawing} error={schematic.html ? undefined : schematic.error} />
                    ) : tab === "modules" ? (
                      <ModulesPane
                        result={ok!}
                        onGoto={(line) => {
                          setView("code");
                          editor.current?.goto(line);
                        }}
                      />
                    ) : tab === "pins" ? (
                      <PinsPane format={pinFormat} onFormat={setPinFormat} result={pins.result} loading={pinning} error={pins.error} top={top || ok!.top} />
                    ) : (
                      <IrPane result={ok!} />
                    )}
                  </div>
                )}
                {errorCard}
              </div>
            </div>
          </div>

          {/* Status bar */}
          <div
            className={cx("flex h-8 items-center gap-4 overflow-hidden border-t border-line bg-surface px-3 font-mono text-[11px] whitespace-nowrap text-muted", !full && "rounded-b-lg")}
            aria-live="polite"
          >
            <span className="flex min-w-0 items-center gap-2">
              <span className={statusDot} />
              <span className="truncate">{statusText}</span>
            </span>
            {ok && (
              <span className="hidden sm:inline">
                {ok.modules.length} module{ok.modules.length === 1 ? "" : "s"} · top <span className="text-fg-2">{ok.top}</span>
              </span>
            )}
            {ok && <span className="hidden md:inline">{verilogLines} lines of Verilog</span>}
            {ok && ok.warnings.length > 0 && (
              <span className="text-accent" title={ok.warnings.map((w) => w.text).join("\n")}>
                {ok.warnings.length} warning{ok.warnings.length === 1 ? "" : "s"}
              </span>
            )}
            <span className="ml-auto flex items-center gap-3">
              {!live && <span className="hidden sm:inline">live off</span>}
              {info?.runtime === "browser" ? (
                <span className="flex items-center gap-1.5 text-sea" title="The compiler runs in this tab (Python on WebAssembly); your code never leaves your browser">
                  <span className="size-1.5 rounded-full bg-sea" />
                  in your browser
                </span>
              ) : (
                info && (
                  <span className={cx("flex items-center gap-1.5", info.iverilog ? "text-sea" : "text-muted")} title={info.iverilog ? "Icarus Verilog is available for Verify" : "Icarus Verilog is not installed on the server"}>
                    <span className={cx("size-1.5 rounded-full", info.iverilog ? "bg-sea" : "bg-line-strong")} />
                    iverilog
                  </span>
                )
              )}
              {info && <span className="hidden md:inline">v{info.version}</span>}
            </span>
          </div>
        </div>
      </div>
    </section>
  );
}
