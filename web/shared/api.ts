// Request and response shapes of the API, shared by the server, the UI and the in-browser
// runtime (src/lib/browser.ts).
// The compiler-side fields are produced by server/bridge.py.

export interface Example {
  name: string;
  description: string;
  source: string;
  /** Group in the example picker: "Basics", "Displays", "Communication" or "Input & output". */
  category: string;
}

/** Where the compiler runs: a Python process behind the Node.js server, or Pyodide in the tab (static site). */
export type Runtime = "server" | "browser";

/** compiler.json on the static site: the Python sources and the examples (server/bundle.ts). */
export interface CompilerBundle {
  /** Python sources by path relative to the import root, e.g. `py2verilog/ir.py` and `bridge.py`. */
  files: Record<string, string>;
  examples: Example[];
}

export interface InfoResponse {
  version: string;
  iverilog: boolean;
  examples: Example[];
  runtime: Runtime;
}

/** What Extern modules (vendor primitives) become in the Verilog. */
export type ExternMode = "omit" | "stub" | "model";

export interface CompileRequest {
  source: string;
  top?: string;
  lineComments?: boolean;
  externs?: ExternMode;
}

export const PIN_FORMATS = ["xdc", "pcf", "lpf", "cst", "qsf", "sdc"] as const;
export type PinFormat = (typeof PIN_FORMATS)[number];

export interface PinsRequest extends CompileRequest {
  format: PinFormat;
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
  /** Defined outside the design (a vendor primitive or IP); `model`: it has a simulation model. */
  extern: boolean;
  model: boolean;
  /** Parameters of an extern module (their defaults). */
  params: Record<string, string | number>;
  inputs: Port[];
  outputs: Port[];
  inouts: Port[];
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
  /** Why the module could not be simulated (an extern without a model), or null. */
  skipped: string | null;
}

export type VerifyResponse =
  | { ok: boolean; available: boolean; results: VerifyResult[] }
  | (Failure & { available: true; results: [] });

export interface PinsSuccess {
  ok: true;
  format: PinFormat;
  text: string;
  /** Package pins assigned, and the top-level ports without one. */
  pins: number;
  unassigned: string[];
}

export type PinsResponse = PinsSuccess | Failure;

/** Body of every non-2xx response. */
export interface ErrorResponse {
  error: string;
}
