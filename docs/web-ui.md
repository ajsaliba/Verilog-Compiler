# The web UI

`web/` is the project's website and a browser playground for the compiler: edit Python
on the left, see the Verilog, the schematic, a summary of every module and the IR on the
right, and run the Icarus differential check with one click. It runs two ways:

- **Locally** (`npm start`): a Node.js/Express server runs the compiler in Python, and
  Verify uses your Icarus Verilog.
- **As a static site on Cloudflare** (`npm run build:static`): the compiler runs in the
  visitor's browser on [Pyodide](https://pyodide.org/) (CPython compiled to WebAssembly),
  so there is no server at all and scripts never leave the browser. Everything but
  Verify works; Icarus is a native program, so the Verify tab explains how to run it
  locally. See [Deploy to Cloudflare](#deploy-to-cloudflare).

The visual design is [openclaw](https://github.com/openclaw/openclaw)'s design system
(`ui/docs/design-system` and `ui/src/styles/base.css` in that repository, MIT): a
dark-first charcoal base (`#0e1015`) with a signature red accent (`#ff5c5c`; filled
buttons `#d13c3c`) used only for primary actions, teal (`#14b8a6`) for status, a
warm-paper light mode with a terracotta accent (`#bd4531`), Instrument Sans and
JetBrains Mono, 10 px controls and 14 px cards, glass surfaces (the top bar and the
popovers blur what is behind them), its faint line grid, its syntax colours, and its
100/180/300 ms motion with the `cubic-bezier(0.16, 1, 0.3, 1)` ease. Sections are
separated by whitespace and a plain uppercase heading, not rules. The fonts are
self-hosted: they come from `@fontsource` packages and Vite bundles them, so the page
never loads anything from a CDN.

The landing page is a short, non-technical home page that leaves the technical side to
the GitHub repository. It has a hero (a status chip, headline, three lines of copy, an
ownership line, *Get started*, *Try it in your browser*, *Read the docs*), then one
centred column, aligned with the header and footer, holding Quick Start (a tabbed
install block), the playground, What It Does (six cards), Works With Everything (boards,
FPGA families and tools), Examples (four cards that open in the playground), a five-cell
link row (support, documentation, GitHub, contributing, changelog), Who is behind
py2verilog (the author's portrait, name, repository button and social links, in the
same layout as the SILIQON site), and a closing *Pull up a bench* invitation. Every technical detail (the
language mapping, the compiler pipeline, the full list of peripherals) links to the
repository rather than being repeated on the page. `index.html` carries
Open Graph and Twitter tags, so a shared link previews with `public/og.png`.

With a mouse, the page reacts to the pointer as it moves: card borders and fills light
up near it, the hero's line grid glows under it, the traces of the
ASCII chip carry pulses wherever it passes, the main buttons lean towards it, and a
soft glow trails it across the page. Touch devices and `prefers-reduced-motion` get
the static page. Sections fade in as they scroll into view, and the top bar marks the
section you are reading.

![The playground](images/web-ui.png)

## Running it

You need Node.js 22.18 or newer (the server is TypeScript, run directly by Node with
type stripping) and the compiler installed in a Python environment:

```sh
pip install -e .                 # from the repository root
cd web
npm ci
npm run build                    # React + Tailwind -> web/dist/
npm start                        # http://localhost:8765
```

For development, `npm run dev` serves the same API with Vite mounted as middleware,
so the UI hot-reloads and the server restarts when `server/` or `shared/` change.

| Setting | Default | Meaning |
| --- | --- | --- |
| `--port` / `PORT` | `8765` | port to listen on |
| `--host` / `HOST` | `127.0.0.1` | address to bind; keep it local (see *Security*) |
| `PY2VERILOG_PYTHON` | `.venv` of the repo, then `python3` / `python` | the interpreter that runs the compiler |
| `PY2VERILOG_TOOLS` | — | directory holding `iverilog` and `vvp`, as for the CLI |

The repository's `src/` is put on `PYTHONPATH`, so an uninstalled checkout works as long
as the interpreter is Python 3.10+.

## Using the playground

The playground is one workbench: a toolbar (example, share, download, options, full
screen, **Compile**), the editor and the output side by side, and a status bar
(compile time, modules, top module, Verilog lines, warnings, whether Icarus is
available, or *in your browser* on the static site). Drag the line between the panes to resize them; arrow keys move it when it
has focus, a double-click resets it, and the browser remembers the split. Full screen
pins the workbench to the window; <kbd>Esc</kbd> leaves it.

Below 1024 px the panes take turns: a **Python | Output** switch picks one, and it
fills the screen's height. **Compile** switches to the output, the Output switch shows
a green or red dot for the last compile, and a compile error also appears as a banner
at the bottom of the editor that jumps to the line. On a phone, Compile shrinks to a
play button and the Verilog's copy and download buttons float over the code.

- **Examples**: the scripts in `examples/`, grouped as *Basics*, *Displays*,
  *Communication* and *Input & output*. The file button in the toolbar opens a
  searchable list with each example's description (arrow keys and <kbd>Enter</kbd>
  work in it). `#example=<name>` in the URL
  (the landing page's Examples cards use it) opens an example directly. Anything
  else you type is kept as a draft in the browser (local storage).
- **Live compilation**: the script is compiled 350 ms after you stop typing; turn off
  *Compile as you type* in the options menu to compile only with **Compile** or
  <kbd>Ctrl</kbd>+<kbd>Enter</kbd> (<kbd>⌘</kbd>+<kbd>Enter</kbd> on a Mac).
- **Errors** appear as a card over the output with the compiler's message, hint and
  caret; the line is marked in the editor and **line N** jumps to it. The last good
  output stays visible, dimmed, until the script compiles again.
- **Options** (the sliders button): **Top module** limits compilation to one module and
  what it instantiates (the CLI's `--top`); **Source line comments** annotates the
  Verilog with Python line numbers; **Extern modules** (shown when the design declares
  `Extern` modules) emits them as nothing, black-box stubs or their simulation models.
- **Tabs**: *Verilog* (copy or download the `.v`), *Schematic* (the interactive
  `py2verilog viz` viewer, drawn on demand), *Modules* (ports with types, registers,
  memories, instances, inout pads, extern parameters, and a link to each definition),
  *Pins* (the board constraints from the script's `PINS` table as `.xdc`, `.pcf`, `.lpf`,
  `.cst`, `.qsf` or `.sdc`, like `py2verilog pins`), *IR* (`py2verilog ir`), and
  *Verify* (random vectors through the Python reference model and Icarus Verilog; choose
  the cycle count and seed; modules using externs without a model are shown as skipped).
- **Share** puts the script, compressed, in the URL fragment (`#code=…`) and copies the
  link. The fragment never reaches a server.
- Editor keys: <kbd>Tab</kbd>/<kbd>Shift</kbd>+<kbd>Tab</kbd> indent and dedent the
  selected lines, <kbd>Enter</kbd> keeps the indentation (one more level after `:`),
  <kbd>Ctrl</kbd>+<kbd>/</kbd> toggles `#` comments.

## How it is built

```
web/
├── server/            Node.js + Express, TypeScript
│   ├── index.ts       entry point: production (dist/) or dev (Vite middleware)
│   ├── app.ts         routes, request validation, concurrency limit, static files
│   ├── examples.ts    the example scripts and their picker groups
│   ├── bundle.ts      compiler.json for the static site (package + bridge + examples)
│   ├── python.ts      runs bridge.py: interpreter discovery, timeouts, errors
│   └── bridge.py      handle(request) → py2verilog → response; stdin/stdout for Node
├── shared/
│   ├── api.ts         request/response types used by the server, the UI and the worker
│   └── pyodide.ts     loads compiler.json into Pyodide (worker and tests)
├── src/               React + Tailwind CSS v4 (Vite)
│   ├── components/    Topbar, Hero, Sections (Rail, QuickStart, Features, WorksWith, Builds, Links, About, Invite), Footer, playground/
│   │                  (Playground workbench, Editor, ExamplePicker, Panes)
│   └── lib/           api.ts (HTTP or in-browser), browser.ts + compiler.worker.ts
│                      (Pyodide in a Web Worker), syntax highlighting, share links,
│                      ASCII art, pointer effects and scroll reveal, links.ts
├── public/            favicon, apple-touch-icon, og.png (link preview)
├── wrangler.jsonc     Cloudflare Workers (static assets) configuration
└── test/              node:test suites: the server, and the compiler in Pyodide
```

The compiler stays pure Python with no runtime dependencies: the Node server starts one
short-lived Python process per request (at most four at a time) and talks to it through
`bridge.py`. Compile errors are part of a normal response (`{"ok": false, "error":
{message, line, col, hint, formatted}}`); only malformed requests get HTTP 400.

| Endpoint | Body | Response |
| --- | --- | --- |
| `GET /api/info` | — | `version`, `iverilog` (available?), `examples[]` (with `category`), `runtime` (`server`) |
| `POST /api/compile` | `source`, `top?`, `lineComments?`, `externs?` (`omit`/`stub`/`model`) | `verilog`, `ir`, `top`, `modules[]`, `warnings[]`, `elapsedMs` |
| `POST /api/schematic` | `source`, `top?`, `module?` | `html` (the `py2verilog viz` page) |
| `POST /api/verify` | `source`, `top?`, `cycles?` (1–5000), `seed?` | `available`, `ok`, `results[]` per module (`skipped` when it cannot be simulated) |
| `POST /api/pins` | `source`, `top?`, `format` (`xdc`/`pcf`/`lpf`/`cst`/`qsf`/`sdc`) | `text`, `pins`, `unassigned[]` (a compile error if there is no `PINS` table) |

The types are in `web/shared/api.ts`. A new field is added in `bridge.py`, then in
`shared/api.ts`, then used in the UI; `npm run typecheck` checks both sides.

## The compiler in the browser

`npm run build:static` (`vite build --mode static`) writes `web/dist-static/`: the same
UI, plus Pyodide's runtime under `pyodide/<version>/` (copied from the `pyodide` npm
package, about 13 MB) and `compiler.json` (every module of `src/py2verilog/`,
`bridge.py` and the examples). In this mode `src/lib/api.ts` sends each request to a Web
Worker (`compiler.worker.ts`) instead of `/api/...`. The worker loads Pyodide on the
first request, writes the Python files into its file system and calls `bridge.handle`
with the same JSON the server would send, so both modes share one code path and one
response format. Requests run one at a time; the first takes a few seconds while Pyodide
starts, the rest take milliseconds. `info.runtime` is `browser`, and `verify` answers
`available: false`.

`npm run dev` serves the server version. To try the static one locally:

```sh
npm run build:static
npm run preview:static           # http://localhost:8812
```

`test/static.test.ts` runs the bundle in Pyodide under Node and checks that every
example compiles to exactly the same Verilog and IR as the CPython bridge.

## Deploy to Cloudflare

The static site is deployed as a [Cloudflare Worker with static
assets](https://developers.cloudflare.com/workers/static-assets/): no Worker code, only
files, so it fits the free plan. `web/wrangler.jsonc` names the Worker `py2verilog` and
serves `dist-static/`; the build also writes Cloudflare's `_headers` file (long-lived
caching for hashed assets and Pyodide, `nosniff`, a referrer and a permissions policy).

**From your machine** (Wrangler is fetched by `npx`; it opens a browser to log in once):

```sh
cd web
npm run deploy                   # build:static, then wrangler deploy
```

The site is then at `https://py2verilog.<your-subdomain>.workers.dev`. For your own
domain, add it to Cloudflare and put a route in `wrangler.jsonc`
(`"routes": [{ "pattern": "py2verilog.example.com", "custom_domain": true }]`).

**From GitHub** (`.github/workflows/deploy-web.yml`): every push to `main` that touches
`web/`, `src/py2verilog/` or `examples/` deploys to production, and a pull request from
this repository uploads a preview version at `pr-<number>-py2verilog.<subdomain>.workers.dev`
(the link is in the job summary). Add two repository secrets once
(*Settings → Secrets and variables → Actions*):

| Secret | Where to get it |
| --- | --- |
| `CLOUDFLARE_API_TOKEN` | Cloudflare dashboard → *My Profile → API Tokens → Create Token*, template **Edit Cloudflare Workers** |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare dashboard → *Workers & Pages*, right-hand column |

Without them the workflow still builds the site and skips the deploy with a notice.

## Security

On the static site the compiler runs inside the visitor's browser tab, so there is no
server to protect and no script is uploaded anywhere. For the Node.js server: scripts
are parsed with `ast` and never executed, but `/api/verify` runs Icarus Verilog
on generated code and every request starts a process. The server binds to `127.0.0.1`
by default; do not expose it on an untrusted network without a reverse proxy that adds
authentication and rate limits. The schematic is shown in a sandboxed `iframe` without
same-origin access.

## Checks

```sh
cd web
npm run typecheck     # tsc for the server and the UI
npm test              # node:test; runs the real compiler, through Python and in Pyodide
npm run build
npm run build:static
```

CI runs the same steps (job *Web UI* in `ci.yml`) with Icarus installed, so the
verify endpoint is exercised end to end.
