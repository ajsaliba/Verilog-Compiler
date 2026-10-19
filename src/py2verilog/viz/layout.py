"""Left-to-right layered layout of a schematic (pure Python, deterministic).

A small Sugiyama-style pipeline:

1. **Cycle breaking** - a depth-first search from the data inputs marks back
   edges (register feedback, mostly); they are laid out reversed and drawn as
   orthogonal loops underneath the cells they span.
2. **Layering** - longest path from the inputs; outputs share the last layer.
3. **Dummy nodes** split forward edges that span several layers, so long nets
   get their own vertical slot instead of crossing cells.
4. **Ordering** - barycentre sweeps reduce crossings (the best order is kept).
5. **Coordinates** - each layer is placed by isotonic regression: cells move as
   close as possible to the pins that feed them while keeping their order and
   spacing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import pairwise

from .netlist import Cell, Schematic

CHAR_W = 7.2  # width of one character of the 12px monospace font used by the renderer
PIN_SP = 18  # vertical distance between pins
HEADER = 22  # title band of block cells
MARGIN = 24
SMALL_KINDS = {"op", "concat", "repeat", "index"}
PORT_KINDS = {"input", "output"}


@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float
    in_y: list[float] = field(default_factory=list)  # pin offsets from the top
    out_y: list[float] = field(default_factory=list)
    layer: int = 0

    def in_pin(self, i: int) -> tuple[float, float]:
        return self.x, self.y + self.in_y[i]

    def out_pin(self, i: int) -> tuple[float, float]:
        return self.x + self.w, self.y + self.out_y[i]


@dataclass
class Route:
    points: list[tuple[float, float]]
    back: bool = False  # a feedback edge drawn as an orthogonal loop


@dataclass
class Layout:
    boxes: dict[str, Box]
    routes: list[Route]  # parallel to Schematic.edges
    width: float
    height: float


def text_w(text: str) -> float:
    return len(text) * CHAR_W


def header_text(c: Cell) -> str:
    """The title printed in a block cell's header band."""
    return f"{c.label} : {c.target}" if c.target else c.label


def _size(c: Cell) -> Box:
    n_in, n_out = len(c.inputs), len(c.outputs)
    if c.kind in PORT_KINDS:
        w = max(48.0, text_w(c.label) + 26)
        return Box(0, 0, w, 24, [12.0] * n_in, [12.0] * n_out)
    if c.kind in SMALL_KINDS:
        n = max(n_in, 1)
        h = max(30.0, n * PIN_SP + 8)
        w = max(34.0, text_w(c.label) + 18)
        ins = [h * (i + 1) / (n_in + 1) for i in range(n_in)]
        return Box(0, 0, w, h, ins, [h / 2] * n_out)
    if c.kind == "mux":
        h = 3 * PIN_SP + 14
        return Box(0, 0, 40, h, [10 + PIN_SP * (i + 0.5) for i in range(n_in)], [h / 2])
    rows = max(n_in, n_out, 1)
    h = HEADER + rows * PIN_SP + 6
    in_w = max((text_w(p.name) for p in c.inputs), default=0)
    out_w = max((text_w(p.name) for p in c.outputs), default=0)
    w = max(text_w(header_text(c)) + 24, in_w + out_w + 36, 64.0)

    def pins(n: int) -> list[float]:
        # Centre a short pin column in the body.
        top = HEADER + (rows - n) * PIN_SP / 2
        return [top + PIN_SP * (i + 0.5) for i in range(n)]

    return Box(0, 0, w, h, pins(n_in), pins(n_out))


def _pav(targets: list[float], weights: list[float]) -> list[float]:
    """Weighted isotonic (non-decreasing) regression by pool-adjacent-violators."""
    blocks: list[list[float]] = []  # [value, weight, count]
    for t, w in zip(targets, weights, strict=True):
        blocks.append([t, w, 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            v2, w2, n2 = blocks.pop()
            v1, w1, n1 = blocks.pop()
            blocks.append([(v1 * w1 + v2 * w2) / (w1 + w2), w1 + w2, n1 + n2])
    out: list[float] = []
    for v, _, n in blocks:
        out += [v] * int(n)
    return out


def _is_dummy(u: str) -> bool:
    return u.startswith("_d")


class _Layouter:
    def __init__(self, s: Schematic) -> None:
        self.s = s
        self.ids = [c.id for c in s.cells]
        self.kind = {c.id: c.kind for c in s.cells}
        self.boxes = {c.id: _size(c) for c in s.cells}
        self.succ: dict[str, list[str]] = {i: [] for i in self.ids}
        for e in s.edges:
            if e.dst not in self.succ[e.src]:
                self.succ[e.src].append(e.dst)
        self.fwd: dict[str, list[str]] = {i: [] for i in self.ids}
        self.pred: dict[str, list[str]] = {i: [] for i in self.ids}
        self.layer: dict[str, int] = {}
        self.order: list[str] = []
        self.layers: list[list[str]] = []
        # chains[k]: the nodes edge k passes through (src, dummies..., dst); None for a loop
        self.chains: list[list[str] | None] = []
        self.seg_pred: dict[str, list[tuple[str, int]]] = {i: [] for i in self.ids}
        self.seg_succ: dict[str, list[str]] = {i: [] for i in self.ids}
        self.in_pin_of: dict[tuple[str, str], int] = {}

    def run(self) -> Layout:
        self.break_cycles()
        self.assign_layers()
        self.insert_dummies()
        self.order_layers()
        self.place_columns()
        self.place_rows()
        return self.route()

    # 1. cycle breaking ----------------------------------------------------------
    def break_cycles(self) -> None:
        clock_like = {e.src for e in self.s.edges if e.kind != "data"}
        starts = [i for i in self.ids if self.kind[i] == "input" and i not in clock_like]
        starts += [i for i in self.ids if i not in starts]
        state: dict[str, int] = {}  # 1 = on the DFS stack, 2 = finished
        back: set[tuple[str, str]] = set()
        for root in starts:
            if root in state:
                continue
            stack = [(root, iter(self.succ[root]))]
            state[root] = 1
            while stack:
                node, children = stack[-1]
                child = next(children, None)
                if child is None:
                    state[node] = 2
                    stack.pop()
                elif state.get(child) == 1:
                    back.add((node, child))
                elif child not in state:
                    state[child] = 1
                    stack.append((child, iter(self.succ[child])))
        for u in self.ids:
            for v in self.succ[u]:
                if u == v:
                    continue
                a, b = (v, u) if (u, v) in back else (u, v)
                if b not in self.fwd[a]:
                    self.fwd[a].append(b)
                    self.pred[b].append(a)

    # 2. layering ------------------------------------------------------------------
    def assign_layers(self) -> None:
        layer, kind, pred, fwd = self.layer, self.kind, self.pred, self.fwd
        indeg = {i: len(pred[i]) for i in self.ids}
        queue = [i for i in self.ids if indeg[i] == 0]
        while queue:
            u = queue.pop(0)
            self.order.append(u)
            layer.setdefault(u, 0)
            for v in fwd[u]:
                layer[v] = max(layer.get(v, 0), layer[u] + 1)
                indeg[v] -= 1
                if indeg[v] == 0:
                    queue.append(v)
        for u in reversed(self.order):  # pull sources that are not inputs next to their sinks
            if not pred[u] and kind[u] != "input" and fwd[u]:
                layer[u] = max(0, min(layer[v] for v in fwd[u]) - 1)
        last = max((layer[i] for i in self.ids if kind[i] != "output"), default=0) + 1
        for i in self.ids:
            if kind[i] == "output":
                layer[i] = last
            elif kind[i] == "input" and not pred[i]:
                layer[i] = 0
        self.layers = [[] for _ in range(max(layer.values(), default=0) + 1)]
        for i in self.order:
            self.layers[layer[i]].append(i)

    # 3. dummy nodes ---------------------------------------------------------------
    def insert_dummies(self) -> None:
        dummy_of: dict[tuple[str, int, int], str] = {}  # (src, src_pin, layer) -> dummy
        for e in self.s.edges:
            a, b = self.layer[e.src], self.layer[e.dst]
            if b <= a:
                self.chains.append(None)
                continue
            chain = [e.src]
            for k in range(a + 1, b):
                slot = (e.src, e.src_pin, k)
                if slot not in dummy_of:  # a fanned-out net shares its dummies
                    d = f"_d{len(dummy_of) + 1}"
                    dummy_of[slot] = d
                    self.layers[k].append(d)
                    self.boxes[d] = Box(0, 0, 0, 0, [0.0], [0.0], k)
                    self.seg_pred[d], self.seg_succ[d] = [], []
                chain.append(dummy_of[slot])
            chain.append(e.dst)
            self.chains.append(chain)
            for u, v in pairwise(chain):
                if v not in self.seg_succ[u]:
                    self.seg_succ[u].append(v)
                    self.seg_pred[v].append((u, e.src_pin if u == e.src else 0))
            self.in_pin_of.setdefault((chain[-2], e.dst), e.dst_pin)

    # 4. ordering ------------------------------------------------------------------
    def _out_frac(self, u: str, pin: int) -> float:
        n = len(self.boxes[u].out_y)
        return (pin + 1) / (n + 1) if n > 1 else 0.5

    def _crossings(self, layers: list[list[str]]) -> int:
        total = 0
        for k in range(1, len(layers)):
            pos = {u: i for i, u in enumerate(layers[k - 1])}
            segs = sorted(
                (pos[p] + self._out_frac(p, pin), j)
                for j, v in enumerate(layers[k])
                for p, pin in self.seg_pred[v]
                if p in pos
            )
            for x, (ax, aj) in enumerate(segs):
                total += sum(1 for bx, bj in segs[x + 1 :] if bj < aj and bx > ax)
        return total

    def _barycentre(self, v: str, j: int, pos: dict[str, int], down: bool) -> float:
        if down:
            ps = [pos[p] + self._out_frac(p, pin) for p, pin in self.seg_pred[v] if p in pos]
        else:
            ps = [pos[q] + 0.5 for q in self.seg_succ[v] if q in pos]
        return sum(ps) / len(ps) if ps else j + 0.5

    def order_layers(self) -> None:
        n = len(self.layers)
        best = [list(lay) for lay in self.layers]
        best_cross = self._crossings(best)
        cur = [list(lay) for lay in self.layers]
        for sweep in range(8):
            down = sweep % 2 == 0
            for k in range(1, n) if down else range(n - 2, -1, -1):
                pos = {u: i for i, u in enumerate(cur[k - 1] if down else cur[k + 1])}
                keyed = sorted(
                    (self._barycentre(v, j, pos, down), j, v) for j, v in enumerate(cur[k])
                )
                cur[k] = [v for _, _, v in keyed]
            crossings = self._crossings(cur)
            if crossings < best_cross:
                best, best_cross = [list(lay) for lay in cur], crossings
        self.layers = best

    # 5. coordinates ---------------------------------------------------------------
    def place_columns(self) -> None:
        boxes, layers = self.boxes, self.layers
        col_w = [max((boxes[u].w for u in lay), default=0.0) for lay in layers]
        x = float(MARGIN)
        for k, lay in enumerate(layers):
            for u in lay:
                box = boxes[u]
                box.layer = k
                if _is_dummy(u):  # a dummy spans its column so the wire runs straight through
                    box.x, box.w = x, col_w[k]
                else:
                    box.x = x + (col_w[k] - box.w) / 2
            nxt = layers[k + 1] if k + 1 < len(layers) else []
            consts = [
                text_w(p.const)
                for u in nxt
                if not _is_dummy(u)
                for p in self.s.cell(u).inputs
                if p.const is not None
            ]
            n_segs = sum(len(self.seg_pred[v]) for v in nxt)
            x += col_w[k] + 56 + min(n_segs, 24) * 3 + max(consts, default=0.0)

    def _sep(self, u: str, v: str) -> float:
        return 6.0 if _is_dummy(u) or _is_dummy(v) else 22.0

    def _place(self, lay: list[str], want: dict[str, tuple[float, float]]) -> None:
        """Move a layer's nodes towards ``want`` (y, weight), keeping order and spacing."""
        offs, o = [], 0.0
        for i, u in enumerate(lay):
            offs.append(o)
            o += self.boxes[u].h + (self._sep(u, lay[i + 1]) if i + 1 < len(lay) else 0)
        targets = [
            (want[u][0] if u in want else self.boxes[u].y) - offs[i] for i, u in enumerate(lay)
        ]
        weights = [want[u][1] if u in want else 0.25 for u in lay]
        for u, z, off in zip(lay, _pav(targets, weights), offs, strict=True):
            self.boxes[u].y = z + off

    def _pin_y(self, u: str, pin: int, out: bool) -> float:
        box = self.boxes[u]
        ys = box.out_y if out else box.in_y
        return box.y + ys[min(pin, len(ys) - 1)]

    def _want_from_preds(self, u: str) -> list[float]:
        box = self.boxes[u]
        return [
            self._pin_y(p, pin, True) - (box.in_y[self.in_pin_of.get((p, u), 0)] if box.in_y else 0)
            for p, pin in self.seg_pred[u]
        ]

    def _want_from_succs(self, u: str) -> list[float]:
        box = self.boxes[u]
        ys = []
        for q in self.seg_succ[u]:
            pin = next((pin for p, pin in self.seg_pred[q] if p == u), 0)
            off = box.out_y[min(pin, len(box.out_y) - 1)] if box.out_y else 0
            ys.append(self._pin_y(q, self.in_pin_of.get((u, q), 0), False) - off)
        return ys

    def _settle(self, lay: list[str], down: bool) -> None:
        want = {}
        for u in lay:
            ys = self._want_from_preds(u) if down else self._want_from_succs(u)
            if ys:
                want[u] = (sum(ys) / len(ys), float(len(ys)))
        self._place(lay, want)

    def place_rows(self) -> None:
        for lay in self.layers:  # initial stacking
            self._place(lay, {u: (0.0, 1.0) for u in lay})
        n = len(self.layers)
        for sweep in range(10):
            down = sweep % 2 == 0
            for k in range(1, n) if down else range(n - 2, -1, -1):
                self._settle(self.layers[k], down)
            if sweep == 0:  # inputs follow their consumers once, then stay put
                self._settle(self.layers[0], False)
        top = min((self.boxes[i].y for i in self.ids), default=0.0)
        for box in self.boxes.values():
            box.y += MARGIN - top

    # routing ------------------------------------------------------------------------
    def route(self) -> Layout:
        boxes = self.boxes
        floor = [
            max((boxes[u].y + boxes[u].h for u in lay if not _is_dummy(u)), default=0.0)
            for lay in self.layers
        ]
        lanes: dict[str, float] = {}  # one lane under the drawing per looped net
        routes: list[Route] = []
        for e, chain in zip(self.s.edges, self.chains, strict=True):
            src, dst = boxes[e.src], boxes[e.dst]
            start, end = src.out_pin(e.src_pin), dst.in_pin(e.dst_pin)
            if chain is None:
                lo, hi = sorted((src.layer, dst.layer))
                if e.key not in lanes:
                    lanes[e.key] = max(floor[lo : hi + 1]) + 14 + 8 * len(lanes)
                lane = lanes[e.key]
                xo = start[0] + 10 + 3 * (list(lanes).index(e.key) % 4)
                xi = end[0] - 10
                pts = [start, (xo, start[1]), (xo, lane), (xi, lane), (xi, end[1]), end]
                routes.append(Route(pts, back=True))
                continue
            pts = [start]
            for d in chain[1:-1]:
                box = boxes[d]
                pts += [(box.x, box.y), (box.x + box.w, box.y)]
            pts.append(end)
            routes.append(Route(pts))
        real = {i: boxes[i] for i in self.ids}
        width = max((b.x + b.w for b in real.values()), default=0.0) + MARGIN
        bottom = [b.y + b.h for b in boxes.values()] + list(lanes.values())
        return Layout(real, routes, width, max(bottom, default=0.0) + MARGIN)


def layout(s: Schematic) -> Layout:
    """Place every cell and route every edge of ``s``."""
    return _Layouter(s).run()
