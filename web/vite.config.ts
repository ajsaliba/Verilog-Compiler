import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { type Plugin, defineConfig } from "vite";

const require = createRequire(import.meta.url);
const PYODIDE_DIR = path.dirname(require.resolve("pyodide/package.json"));
const PYODIDE_VERSION: string = JSON.parse(readFileSync(path.join(PYODIDE_DIR, "package.json"), "utf8")).version;
/** What the worker loads from Pyodide's distribution; the rest of the package is for Node. */
const PYODIDE_FILES = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"];

/** Cloudflare's static-asset headers (https://developers.cloudflare.com/workers/static-assets/headers/). */
const HEADERS = `/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=()

/assets/*
  Cache-Control: public, max-age=31536000, immutable

/pyodide/*
  Cache-Control: public, max-age=31536000, immutable
`;

/**
 * `--mode static`: the site for Cloudflare, with no server behind it. The compiler runs
 * in the browser (src/lib/compiler.worker.ts), so Pyodide and the Python sources are
 * served from the site itself, never from a CDN.
 */
function staticSite(): Plugin {
  const bundle = async () => {
    const { buildBundle } = await import("./server/bundle.ts");
    return JSON.stringify(await buildBundle());
  };
  const pyodidePrefix = `/pyodide/${PYODIDE_VERSION}/`;
  return {
    name: "py2verilog-static-site",
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const url = req.url?.split("?")[0] ?? "";
        if (url === "/compiler.json") {
          res.setHeader("Content-Type", "application/json");
          res.end(await bundle());
        } else if (url.startsWith(pyodidePrefix) && PYODIDE_FILES.includes(url.slice(pyodidePrefix.length))) {
          const file = url.slice(pyodidePrefix.length);
          const type = file.endsWith(".wasm") ? "application/wasm" : file.endsWith(".mjs") ? "text/javascript" : "application/octet-stream";
          res.setHeader("Content-Type", type);
          res.end(readFileSync(path.join(PYODIDE_DIR, file)));
        } else next();
      });
    },
    async generateBundle() {
      for (const file of PYODIDE_FILES) {
        this.emitFile({ type: "asset", fileName: `pyodide/${PYODIDE_VERSION}/${file}`, source: readFileSync(path.join(PYODIDE_DIR, file)) });
      }
      this.emitFile({ type: "asset", fileName: "compiler.json", source: await bundle() });
      this.emitFile({ type: "asset", fileName: "_headers", source: HEADERS });
    },
  };
}

export default defineConfig(({ mode }) => ({
  plugins: [react(), tailwindcss(), mode === "static" && staticSite()],
  define: { __PYODIDE_VERSION__: JSON.stringify(PYODIDE_VERSION) },
  worker: { format: "es" },
  build: { outDir: mode === "static" ? "dist-static" : "dist", emptyOutDir: true, chunkSizeWarningLimit: 600 },
}));
