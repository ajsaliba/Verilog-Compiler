---
name: web-ui
description: Run, change or debug the py2verilog browser playground in web/ — the TypeScript Node.js/Express server, the Python JSON bridge (server/bridge.py) and the React + Tailwind CSS UI styled after openclaw.ai. Use when asked to start the UI/playground/web app, add a field or endpoint to its API, change its look, or when a web CI job fails.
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

## Where things are

| Change | Files |
| --- | --- |
| What the compiler returns | `server/bridge.py` (actions `info compile schematic verify pins`) → `shared/api.ts` |
| Example categories | `CATEGORIES` in `server/app.ts`; landing cards in `BUILDS` (`Sections.tsx`) |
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
- Content stays brief and non-technical, laid out like openclaw.ai (eyebrow `SectionHeader`
  with a right-hand link, 1px grids, a `Rail` column with hairline sides). Header, hero,
  every section (the playground included) and footer use `CONTAINER` from `ui.tsx`, so their
  edges line up at every width; do not give a section its own max width. Technical detail
  belongs in the repository; link to it from `DOCS` in `lib/links.ts` instead of adding
  tables or pipelines to the page.
- Design language (keep it consistent): tokens from openclaw.ai — ink `#101012`/paper
  `#f6f5f3`, coral accent `#f5654a`/`#d84a31`, sea `#4fc8ae`/`#14806e`; mono uppercase
  `.eyebrow`, headings with a serif-italic `<Em>` word, `dot-grid` backgrounds, 1px
  `border-line` cards, mono buttons (`Button`/`LinkButton` in `components/ui.tsx`).
  No CDN fonts or scripts: fonts are `@fontsource` packages (Inter, JetBrains Mono,
  Instrument Serif for `<Em>`) that Vite bundles. Ligatures stay off for code.
- Pointer effects all run from one listener in `src/lib/pointer.ts`: mark an element
  `data-spotlight` and give it `.spot-border` (edge ring), `.spot-fill` (wash) or
  `.spot-grid` (for `gap-px` grids); wrap a button in `<Magnetic>`; add `data-reveal`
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
npm run typecheck && npm test && npm run build
```

`npm test` includes an integration suite that runs the real compiler (skipped only if
`py2verilog` is not importable). For visual changes, start the server and screenshot it
with headless Chrome, at desktop width and with mobile emulation (CDP
`Emulation.setDeviceMetricsOverride` at 390 px; `--window-size` alone cannot go below
~500 px), in both themes, and confirm `document.documentElement.scrollWidth` equals the
viewport width. Regenerate `docs/images/web-ui.png` when the playground's look changes.
