---
name: web-ui
description: Run, change, debug or deploy the py2verilog website and playground in web/ — the TypeScript Node.js/Express server, the Python JSON bridge (server/bridge.py), the React + Tailwind CSS UI in openclaw's design system, and the static Cloudflare build where the compiler runs in the browser on Pyodide. Use when asked to start the UI/playground/web app, add a field or endpoint to its API, change its look, deploy the site to Cloudflare, or when a web CI or deploy job fails.
---

# The web UI (`web/`)

Guide for users: `docs/web-ui.md`. This skill is the maintainer's loop.

## Run it

```sh
pip install -e .                       # repo root; or rely on .venv + src/ on PYTHONPATH
cd web && npm ci
npm run dev                            # Vite middleware + API, http://localhost:8765, hot reload
npm run build && npm start             # production: serves web/dist/
```

Windows: set `PY2VERILOG_TOOLS=C:\msys64\ucrt64\bin` before starting so `/api/verify`
finds Icarus. `PY2VERILOG_PYTHON` overrides the interpreter (default: repo `.venv`).

Static site (what Cloudflare serves; no server, compiler in Pyodide):

```sh
npm run build:static                   # vite build --mode static -> dist-static/
npm run preview:static                 # http://localhost:8812
npm run deploy                         # build:static + wrangler deploy (pinned in "wrangler")
```

`.github/workflows/deploy-web.yml` deploys `main` and uploads `pr-<n>` previews when the
`CLOUDFLARE_API_TOKEN` / `CLOUDFLARE_ACCOUNT_ID` secrets exist. On Windows, Wrangler waits
on a telemetry prompt unless run with `CI=1 WRANGLER_SEND_METRICS=false`; `wrangler dev
--port N` serves dist-static on Cloudflare's own runtime (workerd) for a final check.

## Where things are

| Change | Files |
| --- | --- |
| What the compiler returns | `server/bridge.py` (actions `info compile schematic verify pins`, `handle()`) → `shared/api.ts` |
| In-browser compiler (static site) | `src/lib/api.ts` (`IN_BROWSER` = mode `static`), `src/lib/browser.ts`, `src/lib/compiler.worker.ts`, `shared/pyodide.ts`, `server/bundle.ts` |
| Static build, Pyodide files, `_headers` | `staticSite()` in `vite.config.ts`; Cloudflare config `wrangler.jsonc` |
| Example categories | `CATEGORIES` in `server/examples.ts`; landing cards in `BUILDS` (`Sections.tsx`) |
| Routes, validation, limits | `server/app.ts` (`MAX_SOURCE`, `MAX_PARALLEL`, per-action timeouts) |
| Spawning Python | `server/python.ts` (`findPython`, `callBridge`, `BridgeError` status) |
| Playground behaviour | `src/components/playground/Playground.tsx` (workbench: toolbar, split, full screen, narrow-screen pane switch), `ExamplePicker.tsx`, `Editor.tsx`, `Panes.tsx` |
| Marketing sections | `src/components/Hero.tsx`, `Sections.tsx` (`Rail` column; Quick Start, What It Does, Works With, Examples, links, About, Invite), `Topbar.tsx`, `Footer.tsx` |
| Repository and docs URLs, install command | `src/lib/links.ts` (`DOCS`, `INSTALL`) |
| Fonts, link previews | `src/main.tsx` (`@fontsource` imports), `index.html` (OG tags), `public/og.png` |
| Colours, fonts, themes | `src/index.css` (`:root` tokens, light overrides twice, `@theme inline`) |
| Syntax colours | `src/lib/highlight.ts` + `.tok-*` classes in `index.css` |

Rules:
- The Python package must not import or depend on `web/`. New compiler data goes through
  `bridge.py`; keep its fields and `shared/api.ts` in sync (`npm run typecheck` checks the
  TypeScript side, `ruff`/`mypy` the bridge).
- Compile errors are data (`{ok: false, error}`), not HTTP errors. HTTP 400 is only for a
  malformed request (bridge exits 2).
- Both runtimes share one code path: anything new goes into `bridge.handle`, never into
  the Express routes or the worker alone. Verify needs native Icarus, so the static site
  answers `available: false` (`info.runtime === "browser"` changes the message).
  `npm test` runs `test/static.test.ts` (Pyodide in Node, same Verilog as CPython).
- Content stays brief and non-technical (plain uppercase `SectionHeader` with a
  right-hand link, cards, one `Rail` column). Header, hero,
  every section (the playground included) and footer use `CONTAINER` from `ui.tsx`, so their
  edges line up at every width; do not give a section its own max width. Technical detail
  belongs in the repository; link to it from `DOCS` in `lib/links.ts` instead of adding
  tables or pipelines to the page.
- Design language: openclaw's design system (github.com/openclaw/openclaw,
  `ui/docs/design-system`, `ui/src/styles/base.css`; MIT). Dark `#0e1015` / light warm
  paper `#faf9f7`; accent `#ff5c5c` / terracotta `#bd4531`, filled `primary` `#d13c3c`
  (white text) at most once per view; teal `#14b8a6` / `#0f766e` (`sea`) for status;
  Instrument Sans + JetBrains Mono; radii 6/10/14/20 (`rounded-sm/md/lg/xl`): controls
  `rounded-md`, cards `CARD` (`rounded-lg`, `bg-card`, hover `CARD_HOVER`); glass
  `.glass-chrome` (top bar) and `.glass-float` (popovers); `.line-grid` + `.hero-glow`
  backgrounds; plain uppercase `.eyebrow` headings; segmented `Tabs`; `<Em>` is an
  accent italic word. Sections are separated by whitespace, not borders. Write only the
  standard `backdrop-filter` (Lightning CSS adds `-webkit-`; writing both drops the
  standard one). No CDN fonts or scripts: `@fontsource` packages, and Pyodide is
  self-hosted from the `pyodide` npm package. Ligatures stay off for code.
- Pointer effects all run from one listener in `src/lib/pointer.ts`: mark an element
  `data-spotlight` and give it `.spot-border` (edge ring) or `.spot-fill` (wash); wrap a button in `<Magnetic>`; add `data-reveal`
  to fade it in on scroll. They only switch on (`html.pointer-fx`) for a fine pointer
  without reduced motion, so the page must look complete without them. `data-reveal`
  and hover `translate` utilities clash on one element; put them on different ones.
- The playground has two layouts in one tree: from `lg` the panes sit side by side
  (`--split`, `role=separator`); below it a Python/Output switch hides one with
  `max-lg:hidden`. Popovers (`usePopover` in `ui.tsx`) anchor to the toolbar on phones
  so they never leave the screen. Check 360, 390 and 430 px as well as desktop.
- The editor is a transparent `<textarea>` over a highlighted `<pre>` in one scroll
  container; both must use the same `METRICS` classes or the caret drifts.

## Check

```sh
cd web
npm run typecheck && npm test && npm run build && npm run build:static
```

`npm test` includes an integration suite that runs the real compiler (skipped only if
`py2verilog` is not importable). For visual changes, start the server and screenshot it
with headless Chrome, at desktop width and with mobile emulation (CDP
`Emulation.setDeviceMetricsOverride` at 390 px; `--window-size` alone cannot go below
~500 px), in both themes, and confirm `document.documentElement.scrollWidth` equals the
viewport width. Regenerate `docs/images/web-ui.png` when the playground's look changes.
