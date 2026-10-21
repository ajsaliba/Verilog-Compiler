/// <reference lib="webworker" />
// The compiler for the static site: Pyodide (CPython on WebAssembly) in a Web Worker,
// running the same server/bridge.py the Node.js server spawns. Pyodide is self-hosted
// under /pyodide/<version>/ and the Python sources come from /compiler.json (vite.config.ts).

import type { PyodideAPI } from "pyodide";
import type { CompilerBundle } from "../../shared/api.ts";
import { type BridgeCall, installCompiler } from "../../shared/pyodide.ts";

export interface WorkerRequest {
  id: number;
  request: { action: string } & Record<string, unknown>;
}

/** `status` is the bridge's exit status: 0 for an answer, 2 for a malformed request. */
export type WorkerResponse = { id: number; status: number; body: unknown } | { id: number; crash: string };

const BASE = import.meta.env.BASE_URL;
const PYODIDE = `${BASE}pyodide/${__PYODIDE_VERSION__}/`;

async function boot(): Promise<{ call: BridgeCall; examples: CompilerBundle["examples"] }> {
  const { loadPyodide } = (await import(/* @vite-ignore */ `${PYODIDE}pyodide.mjs`)) as {
    loadPyodide: (options: { indexURL: string }) => Promise<PyodideAPI>;
  };
  const [pyodide, bundle] = await Promise.all([
    loadPyodide({ indexURL: PYODIDE }),
    fetch(`${BASE}compiler.json`).then((r) => {
      if (!r.ok) throw new Error(`compiler.json: HTTP ${r.status}`);
      return r.json() as Promise<CompilerBundle>;
    }),
  ]);
  return { call: installCompiler(pyodide, bundle.files), examples: bundle.examples };
}

let compiler: ReturnType<typeof boot> | undefined;

self.onmessage = async ({ data: { id, request } }: MessageEvent<WorkerRequest>) => {
  let reply: WorkerResponse;
  try {
    compiler ??= boot();
    const { call, examples } = await compiler;
    const [status, body] = JSON.parse(call(JSON.stringify(request))) as [number, Record<string, unknown>];
    reply = { id, status, body: request.action === "info" && status === 0 ? { ...body, examples } : body };
  } catch (e) {
    // A failed boot (e.g. the download broke off) is retried on the next request.
    if (!(e instanceof Error && e.name === "PythonError")) compiler = undefined;
    reply = { id, crash: e instanceof Error ? e.message : String(e) };
  }
  self.postMessage(reply);
};
