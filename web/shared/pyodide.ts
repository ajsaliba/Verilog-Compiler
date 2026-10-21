// Loads the compiler bundle into a Pyodide interpreter and returns server/bridge.py's
// `handle` as a JSON-text function. Used by the static site's worker
// (src/lib/compiler.worker.ts) and by test/static.test.ts, which runs it in Node.

import type { PyodideAPI } from "pyodide";
import type { CompilerBundle } from "./api.ts";

const ROOT = "/home/pyodide/py2verilog-web";

// JSON text in both directions, so no Python objects leak into JavaScript.
const GLUE = `
import json, sys
sys.path.insert(0, ${JSON.stringify(ROOT)})
import bridge

def call(text):
    status, body = bridge.handle(json.loads(text))
    return json.dumps([status, body])
`;

/** `call(JSON request)` returns `JSON [status, response]`, status 0 (answer) or 2 (malformed). */
export type BridgeCall = (request: string) => string;

export function installCompiler(pyodide: PyodideAPI, files: CompilerBundle["files"]): BridgeCall {
  for (const [rel, text] of Object.entries(files)) {
    const file = `${ROOT}/${rel}`;
    pyodide.FS.mkdirTree(file.slice(0, file.lastIndexOf("/")));
    pyodide.FS.writeFile(file, text);
  }
  pyodide.runPython(GLUE);
  return pyodide.globals.get("call") as BridgeCall;
}
