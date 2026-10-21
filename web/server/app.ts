// The Express application: a JSON API over the compiler bridge, plus the built UI.

import path from "node:path";
import express, { type ErrorRequestHandler, type RequestHandler } from "express";
import type { InfoResponse } from "../shared/api.ts";
import { loadExamples } from "./examples.ts";
import { type Bridge, BridgeError, callBridge } from "./python.ts";

export { CATEGORIES, loadExamples } from "./examples.ts";

const MAX_SOURCE = 512 * 1024;
const MAX_PARALLEL = 4;

/** Limits how many compiler processes run at once; the rest wait their turn. */
export function limiter(max: number) {
  let active = 0;
  const queue: (() => void)[] = [];
  return async <T>(task: () => Promise<T>): Promise<T> => {
    if (active >= max) await new Promise<void>((resolve) => queue.push(resolve));
    active++;
    try {
      return await task();
    } finally {
      active--;
      queue.shift()?.();
    }
  };
}

export interface AppOptions {
  /** Serve the built UI from this directory (production). */
  staticDir?: string;
  /** Replaces the Python bridge (tests). */
  bridge?: Bridge;
}

export function createApp({ staticDir, bridge = callBridge }: AppOptions = {}) {
  const app = express();
  const run = limiter(MAX_PARALLEL);
  app.disable("x-powered-by");
  app.use(express.json({ limit: "1mb" }));

  let toolInfo: Promise<unknown> | undefined;
  app.get("/api/info", async (_req, res) => {
    toolInfo ??= run(() => bridge({ action: "info" }));
    try {
      const [tools, examples] = await Promise.all([toolInfo, loadExamples()]);
      res.json({ ...(tools as Pick<InfoResponse, "version" | "iverilog">), examples, runtime: "server" } satisfies InfoResponse);
    } catch (e) {
      toolInfo = undefined; // retry on the next request, e.g. once Python is installed
      throw e;
    }
  });

  const action =
    (name: string, timeoutMs: number): RequestHandler =>
    async (req, res) => {
      const body: Record<string, unknown> = req.body ?? {};
      if (typeof body.source !== "string") {
        res.status(400).json({ error: "'source' must be a string" });
      } else if (body.source.length > MAX_SOURCE) {
        res.status(413).json({ error: "the script is too large" });
      } else {
        res.json(await run(() => bridge({ ...body, action: name }, { timeoutMs })));
      }
    };
  app.post("/api/compile", action("compile", 30_000));
  app.post("/api/schematic", action("schematic", 30_000));
  app.post("/api/verify", action("verify", 180_000));
  app.post("/api/pins", action("pins", 30_000));
  app.use("/api", (_req, res) => {
    res.status(404).json({ error: "no such endpoint" });
  });

  if (staticDir) {
    app.use(
      express.static(staticDir, {
        maxAge: "1y",
        immutable: true,
        setHeaders: (res, file) => {
          if (file.endsWith(".html")) res.setHeader("Cache-Control", "no-store");
        },
      }),
    );
    app.get(/^\/(?!api\/).*/, (_req, res) =>
      res.sendFile(path.join(staticDir, "index.html"), { cacheControl: false, headers: { "Cache-Control": "no-store" } }),
    );
  }

  const onError: ErrorRequestHandler = (err, _req, res, _next) => {
    const status = err instanceof BridgeError ? err.status : (err.status ?? err.statusCode ?? 500);
    res.status(status).json({ error: err.message ?? String(err) });
  };
  app.use(onError);
  return app;
}
