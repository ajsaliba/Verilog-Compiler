// Request and response shapes of the HTTP API, shared by the server and the UI.
// The compiler-side fields are produced by server/bridge.py.

export interface Example {
  name: string;
  description: string;
  source: string;
}

export interface InfoResponse {
  version: string;
  iverilog: boolean;
  examples: Example[];
}

export interface CompileRequest {
  source: string;
  top?: string;
  lineComments?: boolean;
}

export interface SchematicRequest extends CompileRequest {
  module?: string;
}

export interface VerifyRequest extends CompileRequest {
  cycles?: number;
  seed?: number;
}

export interface CompileErrorInfo {
  message: string;
  line: number | null;
  col: number | null;
  hint: string | null;
  formatted: string;
}

export interface Failure {
  ok: false;
  error: CompileErrorInfo;
}

export interface Port {
  name: string;
  type: string;
  width: number | null;
  role: "data" | "clock" | "reset";
}

export interface ModuleSummary {
  name: string;
  top: boolean;
  inputs: Port[];
  outputs: Port[];
  registers: string[];
  memories: string[];
  instances: string[];
  doc: string | null;
  line: number | null;
}

export interface Warning {
  message: string;
  line: number | null;
  text: string;
}

export interface CompileSuccess {
  ok: true;
  verilog: string;
  ir: string;
  top: string;
  modules: ModuleSummary[];
  warnings: Warning[];
  elapsedMs: number;
}

export type CompileResponse = CompileSuccess | Failure;

export type SchematicResponse = { ok: true; html: string } | Failure;

export interface VerifyResult {
  module: string;
  ok: boolean;
  cycles: number;
  mismatches: string[];
  log: string;
}

export type VerifyResponse =
  | { ok: boolean; available: boolean; results: VerifyResult[] }
  | (Failure & { available: true; results: [] });

/** Body of every non-2xx response. */
export interface ErrorResponse {
  error: string;
}
