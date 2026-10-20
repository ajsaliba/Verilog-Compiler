import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { after, before, describe, test } from "node:test";
import type { CompileResponse, InfoResponse, PinsResponse, SchematicResponse, VerifyResponse } from "../shared/api.ts";
import { createApp, limiter, loadExamples } from "../server/app.ts";
import { type Bridge, BridgeError, REPO_ROOT, callBridge, findPython } from "../server/python.ts";

async function serve(app: ReturnType<typeof createApp>) {
  const server = app.listen(0, "127.0.0.1");
  await new Promise((resolve) => server.once("listening", resolve));
  const base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  return { base, close: () => new Promise((resolve) => server.close(resolve)) };
}

const post = (base: string, route: string, body: unknown) =>
  fetch(base + route, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

describe("API with a fake bridge", () => {
  const calls: Parameters<Bridge>[0][] = [];
  const bridge: Bridge = async (request) => {
    calls.push(request);
    if (request.action === "info") return { version: "9.9.9", iverilog: false };
    if (request.source === "crash") throw new BridgeError("boom");
    if (request.source === "bad") throw new BridgeError("'top' must be a string", 400);
    return { ok: true, echo: request };
  };
  let base: string;
  let close: () => Promise<unknown>;
  const staticDir = mkdtempSync(path.join(tmpdir(), "py2v-ui-"));
  mkdirSync(path.join(staticDir, "assets"));
  writeFileSync(path.join(staticDir, "index.html"), "<!doctype html><title>ui</title>");
  writeFileSync(path.join(staticDir, "assets", "app.js"), "console.log(1)");

  before(async () => ({ base, close } = await serve(createApp({ bridge, staticDir }))));
  after(() => close());

  test("info merges tool versions with the examples", async () => {
    const res = await fetch(`${base}/api/info`);
    assert.equal(res.status, 200);
    const info = (await res.json()) as InfoResponse;
    assert.equal(info.version, "9.9.9");
    assert.ok(info.examples.some((e) => e.name === "counter" && e.category === "Basics"));
    assert.ok(info.examples.some((e) => e.name === "hdmi" && e.category === "Displays"));
    assert.ok(info.examples.some((e) => e.name === "uart" && e.category === "Communication"));
  });

  test("actions forward the body with the action name", async () => {
    const res = await post(base, "/api/compile", { source: "x = 1", top: "f" });
    assert.equal(res.status, 200);
    assert.deepEqual(calls.at(-1), { source: "x = 1", top: "f", action: "compile" });
    await post(base, "/api/verify", { source: "x", action: "info" });
    assert.equal(calls.at(-1)?.action, "verify", "the client cannot choose the action");
    await post(base, "/api/pins", { source: "x", format: "xdc" });
    assert.deepEqual(calls.at(-1), { source: "x", format: "xdc", action: "pins" });
  });

  test("rejects a missing or oversized source", async () => {
    assert.equal((await post(base, "/api/compile", { src: "x" })).status, 400);
    assert.equal((await post(base, "/api/compile", { source: "x".repeat(600 * 1024) })).status, 413);
    const bad = await fetch(`${base}/api/compile`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{" });
    assert.equal(bad.status, 400);
  });

  test("maps bridge errors to HTTP statuses", async () => {
    const crash = await post(base, "/api/compile", { source: "crash" });
    assert.equal(crash.status, 500);
    assert.deepEqual(await crash.json(), { error: "boom" });
    assert.equal((await post(base, "/api/compile", { source: "bad" })).status, 400);
    assert.equal((await fetch(`${base}/api/nope`)).status, 404);
  });

  test("serves the built UI with an SPA fallback", async () => {
    const page = await fetch(`${base}/some/route`);
    assert.equal(page.status, 200);
    assert.match(await page.text(), /<title>ui<\/title>/);
    assert.equal(page.headers.get("cache-control"), "no-store");
    const asset = await fetch(`${base}/assets/app.js`);
    assert.match(asset.headers.get("cache-control") ?? "", /immutable/);
    assert.equal((await fetch(`${base}/../package.json`)).status, 200); // normalised to the SPA, not the file
    assert.doesNotMatch(await (await fetch(`${base}/%2e%2e/package.json`)).text(), /py2verilog-web/);
  });
});

test("limiter runs at most N tasks at once", async () => {
  const run = limiter(2);
  let active = 0;
  let peak = 0;
  const task = () =>
    run(async () => {
      peak = Math.max(peak, ++active);
      await new Promise((r) => setTimeout(r, 10));
      active--;
    });
  await Promise.all(Array.from({ length: 7 }, task));
  assert.equal(peak, 2);
});

test("loadExamples reads the docstring summary", async () => {
  const dir = mkdtempSync(path.join(tmpdir(), "py2v-ex-"));
  writeFileSync(path.join(dir, "b.py"), '"""Second.\n\nMore text."""\nx = 1\n');
  writeFileSync(path.join(dir, "a.py"), "﻿x = 1\n");
  writeFileSync(path.join(dir, "notes.txt"), "ignored");
  writeFileSync(path.join(dir, "vga.py"), '"""Two\n    lines."""\n');
  assert.deepEqual(await loadExamples(dir), [
    { name: "a", description: "", source: "x = 1\n", category: "Basics" },
    { name: "b", description: "Second.", source: '"""Second.\n\nMore text."""\nx = 1\n', category: "Basics" },
    { name: "vga", description: "Two lines.", source: '"""Two\n    lines."""\n', category: "Displays" },
  ]);
  assert.deepEqual(await loadExamples(path.join(dir, "missing")), []);
});

// --- Integration: the real compiler through server/bridge.py ---------------------

const python = findPython();
const hasCompiler =
  spawnSync(python, ["-c", "import py2verilog"], {
    env: { ...process.env, PYTHONPATH: path.join(REPO_ROOT, "src") },
  }).status === 0;

describe("API with the real compiler", { skip: !hasCompiler && `py2verilog is not importable with ${python}` }, () => {
  let base: string;
  let close: () => Promise<unknown>;
  before(async () => ({ base, close } = await serve(createApp())));
  after(() => close());

  const ADDER = 'from py2verilog import UInt, module\n\n\n@module\ndef inc(a: UInt[4]) -> UInt[4]:\n    """Add one."""\n    return a + 1\n';

  test("compiles to Verilog with a module summary", async () => {
    const r = (await (await post(base, "/api/compile", { source: ADDER })).json()) as CompileResponse;
    assert.ok(r.ok);
    assert.match(r.verilog, /module inc \(/);
    assert.match(r.ir, /module inc/);
    assert.equal(r.top, "inc");
    assert.deepEqual(
      r.modules.map((m) => [m.name, m.top, m.inputs.map((p) => p.type), m.outputs.length, m.doc, m.line]),
      [["inc", true, ["UInt[4]"], 1, "Add one.", 5]],
    );
  });

  test("reports compile errors with a location", async () => {
    const source = ADDER.replace("a + 1", "a + missing");
    const r = (await (await post(base, "/api/compile", { source })).json()) as CompileResponse;
    assert.ok(!r.ok);
    assert.equal(r.error.line, 7);
    assert.match(r.error.message, /missing/);
    assert.match(r.error.formatted, /playground\.py:7:/);
    const syntax = (await (await post(base, "/api/compile", { source: "def f(:\n" })).json()) as CompileResponse;
    assert.ok(!syntax.ok && syntax.error.line === 1);
  });

  test("an unknown top module is a compile error, a wrongly typed one a 400", async () => {
    const r = (await (await post(base, "/api/compile", { source: ADDER, top: "nope" })).json()) as CompileResponse;
    assert.ok(!r.ok && /top module 'nope' not found/.test(r.error.message));
    assert.equal((await post(base, "/api/compile", { source: ADDER, top: 3 })).status, 400);
  });

  test("draws the schematic page", async () => {
    const r = (await (await post(base, "/api/schematic", { source: ADDER })).json()) as SchematicResponse;
    assert.ok(r.ok && /^<!doctype html>/i.test(r.html) && r.html.includes("inc"));
  });

  test("verify validates cycles and reports per module", async () => {
    assert.equal((await post(base, "/api/verify", { source: ADDER, cycles: 0 })).status, 400);
    const r = (await (await post(base, "/api/verify", { source: ADDER, cycles: 20 })).json()) as VerifyResponse;
    if (!r.available) return; // no Icarus Verilog on this machine
    assert.ok(r.ok);
    assert.deepEqual(r.results.map((x) => [x.module, x.ok, x.cycles]), [["inc", true, 20]]);
  });

  const PADS = [
    "from py2verilog import *",
    "",
    "class Obuf(Extern):",
    '    IOSTANDARD: Param = "DEFAULT"',
    "    I: Input[Bool]",
    "    O: Output[Bool]",
    "",
    "class Top(Module):",
    "    a: Input[Bool]",
    "    sda: InOut[Bool]",
    "    o: Output[Bool]",
    "",
    "    @comb",
    "    def go(self):",
    "        self.sda = tristate(0, self.a)",
    '        self.o = Obuf(I=self.sda, IOSTANDARD="LVDS")',
    "",
    'PINS = {"a": pin("A1", io="LVCMOS33"), "sda": pin("B2", pull="up")}',
    "",
  ].join("\n");

  test("summarises inout pads and extern modules", async () => {
    const r = (await (await post(base, "/api/compile", { source: PADS })).json()) as CompileResponse;
    assert.ok(r.ok);
    const [top, obuf] = r.modules;
    assert.deepEqual([top.name, top.inouts.map((p) => p.name), top.extern], ["Top", ["sda"], false]);
    assert.deepEqual([obuf.name, obuf.extern, obuf.model, obuf.params], ["Obuf", true, false, { IOSTANDARD: "DEFAULT" }]);
    assert.doesNotMatch(r.verilog, /module Obuf/);
    const stub = (await (await post(base, "/api/compile", { source: PADS, externs: "stub" })).json()) as CompileResponse;
    assert.ok(stub.ok && stub.verilog.includes("(* blackbox *)"));
    assert.equal((await post(base, "/api/compile", { source: PADS, externs: "all" })).status, 400);
  });

  test("writes board constraints and explains a missing PINS table", async () => {
    const r = (await (await post(base, "/api/pins", { source: PADS, format: "pcf" })).json()) as PinsResponse;
    assert.ok(r.ok);
    assert.equal(r.pins, 2);
    assert.deepEqual(r.unassigned, ["o"]);
    assert.match(r.text, /set_io -pullup yes sda B2/);
    const none = (await (await post(base, "/api/pins", { source: ADDER, format: "xdc" })).json()) as PinsResponse;
    assert.ok(!none.ok && /no PINS table/.test(none.error.message));
    assert.equal((await post(base, "/api/pins", { source: PADS, format: "ucf" })).status, 400);
  });

  test("verify skips extern modules without a simulation model", async () => {
    const r = (await (await post(base, "/api/verify", { source: PADS, cycles: 10 })).json()) as VerifyResponse;
    if (!r.available) return;
    assert.deepEqual(r.results.map((x) => [x.module, x.ok, Boolean(x.skipped)]), [["Top", true, true]]);
  });

  test("callBridge rejects unknown actions with status 400", async () => {
    await assert.rejects(callBridge({ action: "rm -rf" }), (e: BridgeError) => e.status === 400);
  });
});
