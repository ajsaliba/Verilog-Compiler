// Every link the site makes into the repository must point at something that exists on main,
// so "Explore the FPGA guide" and friends never land on a GitHub 404 after a file is moved.
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { DOCS, REPO_URL } from "../src/lib/links.ts";

const ROOT = path.resolve(import.meta.dirname, "..", "..");

/** GitHub's heading anchor: lower case, punctuation dropped, spaces to hyphens. */
const slug = (heading: string) =>
  heading
    .trim()
    .toLowerCase()
    .replace(/[^\w\- ]/g, "")
    .replace(/ /g, "-");

const headings = (file: string) =>
  new Set([...readFileSync(path.join(ROOT, file), "utf8").matchAll(/^#+\s+(.*)$/gm)].map((m) => slug(m[1])));

test("every DOCS link points into this repository", () => {
  for (const [name, url] of Object.entries(DOCS)) {
    assert.ok(url.startsWith(REPO_URL), `${name}: ${url}`);
  }
});

test("every file or folder the site links to exists on main", () => {
  for (const [name, url] of Object.entries(DOCS)) {
    const m = url.match(/\/(?:blob|tree)\/main\/([^#?]+)/);
    if (!m) continue;
    assert.ok(existsSync(path.join(ROOT, m[1])), `DOCS.${name} links to missing ${m[1]}`);
  }
});

test("README anchors the site links to exist", () => {
  const readme = headings("README.md");
  for (const [name, url] of Object.entries(DOCS)) {
    const m = url.match(/^[^#]+#(.+)$/);
    if (!m || url.includes("/blob/")) continue;
    if (m[1] === "readme") continue; // GitHub's own anchor for the rendered README
    assert.ok(readme.has(m[1]), `DOCS.${name}: README has no "#${m[1]}" heading`);
  }
});

test("issue templates the site links to exist", () => {
  for (const [name, url] of Object.entries(DOCS)) {
    const m = url.match(/template=([^&]+)/);
    if (!m) continue;
    assert.ok(existsSync(path.join(ROOT, ".github", "ISSUE_TEMPLATE", m[1])), `DOCS.${name}: missing template ${m[1]}`);
  }
});

test("landing example cards open examples that exist", () => {
  const sections = readFileSync(path.join(ROOT, "web", "src", "components", "Sections.tsx"), "utf8");
  const names = [...sections.matchAll(/\{ name: "(\w+)", title:/g)].map((m) => m[1]);
  assert.ok(names.length > 0);
  for (const n of names) assert.ok(existsSync(path.join(ROOT, "examples", `${n}.py`)), `examples/${n}.py`);
});
