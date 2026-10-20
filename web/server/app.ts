// The Express application: a JSON API over the compiler bridge, plus the built UI.

import { existsSync } from "node:fs";
import { readdir, readFile } from "node:fs/promises";
import path from "node:path";
import express, { type ErrorRequestHandler, type RequestHandler } from "express";
import type { Example, InfoResponse } from "../shared/api.ts";
import { type Bridge, BridgeError, REPO_ROOT, callBridge } from "./python.ts";

const MAX_SOURCE = 512 * 1024;
const MAX_PARALLEL = 4;

/** Picker groups; examples not listed here are "Basics". */
export const CATEGORIES: Record<string, string> = {
  vga: "Displays",
  vga_text: "Displays",
  hdmi: "Displays",
  lcd_hd44780: "Displays",
  tft_st7789: "Displays",
  seven_segment: "Displays",
  uart: "Communication",
  i2c_temperature: "Communication",
  ir_nec: "Communication",
  ps2_keyboard: "Communication",
  debounce: "Input & output",
  rotary_encoder: "Input & output",
  keypad: "Input & output",
  pwm: "Input & output",
  ws2812: "Input & output",
  buzzer: "Input & output",
};

/** Every script in examples/ with the first paragraph of its docstring. */
export async function loadExamples(dir = path.join(REPO_ROOT, "examples")): Promise<Example[]> {
  if (!existsSync(dir)) return [];
  const files = (await readdir(dir)).filter((n) => n.endsWith(".py")).sort();
  return Promise.all(
    files.map(async (file) => {
      const source = (await readFile(path.join(dir, file), "utf8")).replace(/^﻿/, "");
      const doc = /^\s*(?:"""|''')([\s\S]*?)(?:"""|''')/.exec(source)?.[1] ?? "";
      const name = file.slice(0, -3);
      const description = doc.split(/\n\s*\n/)[0].trim().replace(/\s*\n\s*/g, " ");
      return { name, description, source, category: CATEGORIES[name] ?? "Basics" };
    }),
  );
}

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
      res.json({ ...(tools as Omit<InfoResponse, "examples">), examples } satisfies InfoResponse);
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
