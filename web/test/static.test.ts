// The static site's compiler: the same bundle the browser loads (server/bundle.ts),
// installed into Pyodide exactly as src/lib/compiler.worker.ts does, but run in Node.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import path from "node:path";
import { before, describe, test } from "node:test";
import { loadPyodide } from "pyodide";
import type { CompileResponse, CompilerBundle, PinsResponse, SchematicResponse, VerifyResponse } from "../shared/api.ts";
import { type BridgeCall, installCompiler } from "../shared/pyodide.ts";
import { buildBundle } from "../server/bundle.ts";
import { REPO_ROOT, callBridge, findPython } from "../server/python.ts";

describe("compiler in Pyodide (static site)", () => {
  let bundle: CompilerBundle;
  let call: BridgeCall;
  const ask = <T>(request: object) => JSON.parse(call(JSON.stringify(request))) as [number, T];

  before(async () => {
    bundle = await buildBundle();
    call = installCompiler(await loadPyodide(), bundle.files);
  });

  test("the bundle holds the package, the bridge and the examples", () => {
    assert.ok(bundle.files["py2verilog/__init__.py"]);
    assert.ok(bundle.files["py2verilog/backend/verilog.py"]);
    assert.ok(bundle.files["bridge.py"]);
    assert.ok(bundle.examples.some((e) => e.name === "vga" && e.category === "Displays"));
  });

  test("info reports the version and no Icarus", () => {
    const [status, info] = ask<{ version: string; iverilog: boolean }>({ action: "info" });
    assert.equal(status, 0);
    assert.match(info.version, /^\d+\.\d+\.\d+/);
    assert.equal(info.iverilog, false);
  });

  test("compile errors are data, malformed requests status 2", () => {
    const [status, r] = ask<CompileResponse>({ action: "compile", source: "def f(:\n" });
    assert.equal(status, 0);
    assert.equal(r.ok, false);
    assert.deepEqual(ask({ action: "nope" }), [2, { error: "unknown action 'nope'" }]);
  });

  test("schematic, pins and verify work without a native toolchain", () => {
    const source = bundle.examples.find((e) => e.name === "vga")!.source;
    const [, schematic] = ask<SchematicResponse>({ action: "schematic", source });
    assert.ok(schematic.ok && schematic.html.includes("<svg"));
    const [, pins] = ask<PinsResponse>({ action: "pins", source, format: "xdc" });
    assert.ok(pins.ok && pins.pins > 0);
    const [, verify] = ask<VerifyResponse>({ action: "verify", source });
    assert.equal(verify.available, false);
  });

  const python = findPython();
  const hasCompiler =
    spawnSync(python, ["-c", "import py2verilog"], { env: { ...process.env, PYTHONPATH: path.join(REPO_ROOT, "src") } }).status === 0;

  test("every example compiles to the same Verilog as CPython", { skip: !hasCompiler && "py2verilog is not importable" }, async () => {
    for (const { name, source } of bundle.examples) {
      const [, inBrowser] = ask<CompileResponse>({ action: "compile", source });
      const native = (await callBridge({ action: "compile", source })) as CompileResponse;
      assert.ok(inBrowser.ok && native.ok, name);
      assert.equal(inBrowser.verilog, native.verilog, name);
      assert.equal(inBrowser.ir, native.ir, name);
    }
  });
});
