// Runs the py2verilog compiler through server/bridge.py: one short-lived Python
// process per request, JSON in on stdin, JSON out on stdout.

import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
export const REPO_ROOT = path.resolve(here, "..", "..");
const BRIDGE = path.join(here, "bridge.py");

export class BridgeError extends Error {
  status: number;

  constructor(message: string, status = 500) {
    super(message);
    this.status = status;
  }
}

export type BridgeRequest = { action: string } & Record<string, unknown>;
export type Bridge = (request: BridgeRequest, options?: { timeoutMs?: number }) => Promise<unknown>;

/** The interpreter: $PY2VERILOG_PYTHON, then the repo's .venv, then python3/python on PATH. */
export function findPython(env: NodeJS.ProcessEnv = process.env): string {
  if (env.PY2VERILOG_PYTHON) return env.PY2VERILOG_PYTHON;
  const venv = [
    path.join(REPO_ROOT, ".venv", "Scripts", "python.exe"),
    path.join(REPO_ROOT, ".venv", "bin", "python"),
  ].find((p) => existsSync(p));
  return venv ?? (process.platform === "win32" ? "python" : "python3");
}

/**
 * Send one request to the bridge. Resolves with the parsed response; rejects with a
 * BridgeError (400 for a malformed request, 500 for a crash, 504 for a timeout).
 */
export const callBridge: Bridge = (request, { timeoutMs = 60_000 } = {}) => {
  const python = findPython();
  return new Promise((resolve, reject) => {
    // `src/` on PYTHONPATH lets an uninstalled checkout work too.
    const pythonPath = [path.join(REPO_ROOT, "src"), process.env.PYTHONPATH].filter(Boolean);
    const child = spawn(python, ["-X", "utf8", BRIDGE], {
      env: { ...process.env, PYTHONPATH: pythonPath.join(path.delimiter), PYTHONIOENCODING: "utf-8" },
      windowsHide: true,
    });
    const out: Buffer[] = [];
    const err: Buffer[] = [];
    const timer = setTimeout(() => {
      child.kill();
      reject(new BridgeError(`the compiler did not answer within ${timeoutMs / 1000} s`, 504));
    }, timeoutMs);
    child.stdout.on("data", (chunk: Buffer) => out.push(chunk));
    child.stderr.on("data", (chunk: Buffer) => err.push(chunk));
    child.on("error", (e) => {
      clearTimeout(timer);
      reject(new BridgeError(`cannot run Python (${python}): ${e.message}; set PY2VERILOG_PYTHON`));
    });
    child.on("close", (code) => {
      clearTimeout(timer);
      const text = Buffer.concat(out).toString("utf8");
      let body: { error?: string };
      try {
        body = JSON.parse(text);
      } catch {
        const stderr = Buffer.concat(err).toString("utf8").trim();
        const tail = stderr.split("\n").slice(-12).join("\n");
        reject(new BridgeError(`the compiler crashed (exit ${code}):\n${tail || text}`));
        return;
      }
      if (code === 0) resolve(body);
      else reject(new BridgeError(body.error ?? `bridge exited with ${code}`, code === 2 ? 400 : 500));
    });
    child.stdin.end(JSON.stringify(request));
  });
};
