import type {
  CompileRequest,
  CompileResponse,
  InfoResponse,
  PinsRequest,
  PinsResponse,
  SchematicRequest,
  SchematicResponse,
  VerifyRequest,
  VerifyResponse,
} from "../../shared/api.ts";
import { callInBrowser } from "./browser.ts";

/** A transport or server failure (not a compile error, which is part of a 200 response). */
export class ApiError extends Error {}

/** `vite build --mode static` (the Cloudflare site) runs the compiler in the tab instead of on a server. */
export const IN_BROWSER = import.meta.env.MODE === "static";

async function overHttp<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      method: body === undefined ? "GET" : "POST",
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError("cannot reach the py2verilog server — is `npm start` running?");
  }
  const data = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
  if (!res.ok) throw new ApiError(data.error ?? `HTTP ${res.status}`);
  return data as T;
}

async function inBrowser<T>(path: string, body?: object, signal?: AbortSignal): Promise<T> {
  const action = path.slice("/api/".length);
  let reply: { status: number; body: unknown };
  try {
    reply = await callInBrowser({ ...body, action }, signal);
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError((e as Error).message);
  }
  if (reply.status !== 0) throw new ApiError((reply.body as { error?: string }).error ?? "bad request");
  return (action === "info" ? { ...(reply.body as object), runtime: "browser" } : reply.body) as T;
}

const request = IN_BROWSER ? inBrowser : overHttp;

export const api = {
  info: () => request<InfoResponse>("/api/info"),
  compile: (body: CompileRequest, signal?: AbortSignal) =>
    request<CompileResponse>("/api/compile", body, signal),
  schematic: (body: SchematicRequest, signal?: AbortSignal) =>
    request<SchematicResponse>("/api/schematic", body, signal),
  verify: (body: VerifyRequest, signal?: AbortSignal) =>
    request<VerifyResponse>("/api/verify", body, signal),
  pins: (body: PinsRequest, signal?: AbortSignal) => request<PinsResponse>("/api/pins", body, signal),
};
