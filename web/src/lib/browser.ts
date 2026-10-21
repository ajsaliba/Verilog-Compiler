// The in-browser transport (static site): requests go to the compiler worker instead of
// the Node.js server. Requests run one at a time, in order, like a single bridge process.

import type { WorkerRequest, WorkerResponse } from "./compiler.worker.ts";

type Pending = { resolve: (r: { status: number; body: unknown }) => void; reject: (e: Error) => void };

let worker: Worker | undefined;
let nextId = 0;
const pending = new Map<number, Pending>();

function start(): Worker {
  const w = new Worker(new URL("./compiler.worker.ts", import.meta.url), { type: "module" });
  w.onmessage = ({ data }: MessageEvent<WorkerResponse>) => {
    const p = pending.get(data.id);
    if (!p) return; // aborted
    pending.delete(data.id);
    if ("crash" in data) p.reject(new Error(`the compiler crashed: ${data.crash}`));
    else p.resolve(data);
  };
  w.onerror = (e) => {
    for (const p of pending.values()) p.reject(new Error(`the compiler could not start: ${e.message}`));
    pending.clear();
    worker = undefined;
  };
  return w;
}

/** One bridge request; resolves with the bridge's status (0 or 2) and response body. */
export function callInBrowser(request: WorkerRequest["request"], signal?: AbortSignal) {
  worker ??= start();
  const id = nextId++;
  return new Promise<{ status: number; body: unknown }>((resolve, reject) => {
    // Python cannot be interrupted mid-run; an aborted request just drops its answer.
    signal?.addEventListener("abort", () => {
      pending.delete(id);
      reject(new DOMException("aborted", "AbortError"));
    });
    pending.set(id, { resolve, reject });
    worker!.postMessage({ id, request } satisfies WorkerRequest);
  });
}
