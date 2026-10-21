// The compiler bundle for the static site: every module of the py2verilog package, the
// JSON bridge and the examples, in one JSON file that src/lib/browser.ts unpacks into
// Pyodide's file system. Built by vite.config.ts in `static` mode.

import { readdir, readFile } from "node:fs/promises";
import path from "node:path";
import type { CompilerBundle } from "../shared/api.ts";
import { loadExamples } from "./examples.ts";
import { REPO_ROOT } from "./python.ts";

export const PACKAGE_DIR = path.join(REPO_ROOT, "src", "py2verilog");
export const BRIDGE = path.join(REPO_ROOT, "web", "server", "bridge.py");

async function pythonFiles(dir: string): Promise<string[]> {
  const entries = await readdir(dir, { withFileTypes: true, recursive: true });
  return entries
    .filter((e) => e.isFile() && e.name.endsWith(".py"))
    .map((e) => path.join(e.parentPath, e.name))
    .sort();
}

export async function buildBundle(): Promise<CompilerBundle> {
  const files: Record<string, string> = {};
  for (const file of await pythonFiles(PACKAGE_DIR)) {
    const rel = path.relative(path.dirname(PACKAGE_DIR), file).split(path.sep).join("/");
    files[rel] = await readFile(file, "utf8");
  }
  files["bridge.py"] = await readFile(BRIDGE, "utf8");
  return { files, examples: await loadExamples() };
}
