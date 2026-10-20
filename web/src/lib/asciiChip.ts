// Draws the hero's ASCII art: a shaded chip package with pins and PCB traces.
// Deterministic (seeded hash, no Math.random) so the picture never changes between loads.

export const W = 120;
export const H = 24;

type Point = [x: number, y: number];

const SHADE = " .:-=+*#%@";

function hash(x: number, y: number): number {
  let h = (x * 374761393 + y * 668265263) ^ 0x5bd1e995;
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

export interface ChipArt {
  /** The static drawing, one string per row. */
  rows: string[];
  /** Trace paths from each pin outwards, for the animated pulses. */
  traces: Point[][];
}

export function drawChip(): ChipArt {
  const grid: string[][] = Array.from({ length: H }, () => Array<string>(W).fill(" "));
  const set = (x: number, y: number, c: string) => {
    if (x >= 0 && x < W && y >= 0 && y < H) grid[y][x] = c;
  };

  // Faint board texture, denser towards the centre.
  for (let y = 0; y < H; y++)
    for (let x = 0; x < W; x++) {
      const d = Math.hypot((x - W / 2) / (W / 2), (y - H / 2) / (H / 2));
      const r = hash(x, y);
      if (r < 0.1 * (1.2 - d)) set(x, y, r < 0.035 ? ":" : ".");
    }

  const x0 = 42, x1 = 78, y0 = 7, y1 = 16; // chip body (exclusive right/bottom)
  const traces: Point[][] = [];
  const route = (points: Point[]) => {
    // Expand corner points into a cell-by-cell path and draw it.
    const path: Point[] = [];
    for (let i = 1; i < points.length; i++) {
      const [ax, ay] = points[i - 1];
      const [bx, by] = points[i];
      const n = Math.max(Math.abs(bx - ax), Math.abs(by - ay));
      for (let k = i === 1 ? 0 : 1; k <= n; k++) {
        const x = ax + Math.sign(bx - ax) * k;
        const y = ay + Math.sign(by - ay) * k;
        path.push([x, y]);
        set(x, y, ay === by ? "-" : "|");
      }
      if (i < points.length - 1) set(bx, by, "+");
    }
    const [ex, ey] = path[path.length - 1];
    set(ex, ey, "o");
    traces.push(path);
  };

  // Top and bottom pins with traces fanning out.
  for (let x = x0 + 3, i = 0; x < x1 - 2; x += 4, i++) {
    const spread = (x - (x0 + x1) / 2) * 1.6;
    const bend = 1 + (i % 3);
    for (const [py, dir, edge] of [[y0 - 1, -1, 0], [y1, 1, H - 1]] as const) {
      set(x, py, "#");
      set(x, py + dir, "#");
      const sy = py + dir * 2;
      const by = sy + dir * bend;
      const tx = Math.round(x + spread);
      route([[x, sy], [x, by], [tx, by], [tx, edge === 0 ? Math.max(0, by - 3) : Math.min(H - 1, by + 3)]]);
    }
  }
  // Left and right pins.
  for (let y = y0 + 1, i = 0; y < y1 - 1; y += 2, i++) {
    for (const [px, dir] of [[x0 - 1, -1], [x1, 1]] as const) {
      set(px, y, "=");
      set(px + dir, y, "=");
      const sx = px + dir * 2;
      const bx = sx + dir * (4 + ((i * 5) % 7));
      const ty = y + (y < (y0 + y1) / 2 ? -1 : 1) * (1 + (i % 2));
      route([[sx, y], [bx, y], [bx, ty], [bx + dir * (8 + (i % 4) * 3), ty]]);
    }
  }

  // The package: lit from the top-left, with a bevelled border.
  for (let y = y0; y < y1; y++)
    for (let x = x0; x < x1; x++) {
      const border = y === y0 || y === y1 - 1 || x === x0 || x === x1 - 1;
      const light = 0.85 - 0.45 * ((x - x0) / (x1 - x0)) - 0.25 * ((y - y0) / (y1 - y0));
      const v = border ? 0.98 : light + (hash(x, y) - 0.5) * 0.12;
      set(x, y, SHADE[Math.max(1, Math.min(SHADE.length - 1, Math.round(v * (SHADE.length - 1))))]);
    }
  const label = (text: string, y: number) => {
    const start = Math.round((x0 + x1 - text.length) / 2);
    for (let i = 0; i < text.length; i++) set(start + i, y, text[i]);
  };
  label("              ", y0 + 2);
  label("  PY2VERILOG  ", y0 + 3);
  label("  V2005 * U1  ", y0 + 5);
  label("              ", y0 + 6);
  set(x0 + 2, y0 + 1, "o"); // pin-1 marker

  return { rows: grid.map((r) => r.join("")), traces };
}

/** How close (in cells, rows weighted as two columns) a trace must pass to the pointer to light up. */
const FOCUS_RADIUS = 9;

const near = (path: Point[], [fx, fy]: Point) => path.some(([x, y]) => Math.hypot(x - fx, (y - fy) * 2) < FOCUS_RADIUS);

/**
 * One frame of the pulse overlay: a short bright segment travelling along some traces.
 * With a `focus` cell (the pointer), every trace passing near it carries a longer pulse.
 */
export function pulseFrame(art: ChipArt, t: number, focus?: Point): string[] {
  const grid: string[][] = Array.from({ length: H }, () => Array<string>(W).fill(" "));
  art.traces.forEach((path, i) => {
    const hot = !!focus && near(path, focus);
    if (!hot && i % 3 !== t % 3 && i % 5 !== 0) return; // only some traces are active at once
    const trail = hot ? 6 : 3;
    const period = path.length + (hot ? 4 : 18);
    const head = (t + i * 7) % period;
    for (let k = 0; k < trail; k++) {
      const p = path[head - k];
      if (p && p[1] >= 0 && p[1] < H && p[0] >= 0 && p[0] < W) grid[p[1]][p[0]] = k === 0 ? "@" : k === 1 ? "*" : "+";
    }
  });
  return grid.map((r) => r.join(""));
}
