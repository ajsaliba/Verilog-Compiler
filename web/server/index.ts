// Entry point: `npm start` serves the built UI (dist/); `npm run dev` mounts Vite in
// middleware mode for hot reload. Both serve the API from the same origin.

import { existsSync } from "node:fs";
import type { AddressInfo } from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { createApp } from "./app.ts";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const { values } = parseArgs({
  options: {
    dev: { type: "boolean", default: false },
    host: { type: "string", default: process.env.HOST ?? "127.0.0.1" },
    port: { type: "string", default: process.env.PORT ?? "8765" },
  },
});

const dist = path.join(root, "dist");
let app;
if (values.dev) {
  const { createServer } = await import("vite");
  const vite = await createServer({ root, server: { middlewareMode: true }, appType: "spa" });
  app = createApp();
  app.use(vite.middlewares);
} else {
  if (!existsSync(path.join(dist, "index.html"))) {
    console.error("error: the UI has not been built; run `npm run build` (or `npm run dev`).");
    process.exit(2);
  }
  app = createApp({ staticDir: dist });
}

const server = app.listen(Number(values.port), values.host, () => {
  const { port } = server.address() as AddressInfo;
  const host = ["127.0.0.1", "0.0.0.0", "::"].includes(values.host) ? "localhost" : values.host;
  console.log(`py2verilog UI${values.dev ? " (dev)" : ""} at http://${host}:${port}/`);
});
