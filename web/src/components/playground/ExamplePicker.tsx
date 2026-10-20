import { type KeyboardEvent, useEffect, useMemo, useState } from "react";
import type { Example } from "../../../shared/api.ts";
import { IconCheck, IconChevron, IconFile, IconSearch, cx, usePopover } from "../ui.tsx";

export const CATEGORY_ORDER = ["Basics", "Displays", "Communication", "Input & output"];

const title = (name: string) => name.replace(/_/g, " ");

/** The examples as a searchable menu, grouped by category; the button shows the open file. */
export function ExamplePicker({
  examples,
  current,
  fileName,
  onPick,
}: {
  examples: Example[];
  current: string | null;
  fileName: string;
  onPick: (e: Example) => void;
}) {
  const { open, setOpen, ref } = usePopover();
  const [query, setQuery] = useState("");
  // The highlighted option, by name: the list is regrouped and filtered, so indices move.
  const [active, setActive] = useState<string | null>(null);

  const groups = useMemo(() => {
    const q = query.trim().toLowerCase();
    const hit = (e: Example) => !q || e.name.replace(/_/g, " ").includes(q) || e.description.toLowerCase().includes(q);
    const order = [...CATEGORY_ORDER, ...new Set(examples.map((e) => e.category).filter((c) => !CATEGORY_ORDER.includes(c)))];
    return order.map((category) => ({ category, items: examples.filter((e) => e.category === category && hit(e)) })).filter((g) => g.items.length);
  }, [examples, query]);
  const flat = groups.flatMap((g) => g.items);

  // Open on the current example with an empty search.
  useEffect(() => {
    if (!open) return;
    setQuery("");
    setActive(current);
  }, [open, current]);
  const search = (q: string) => {
    setQuery(q);
    const t = q.trim().toLowerCase();
    setActive(examples.find((e) => !t || e.name.replace(/_/g, " ").includes(t) || e.description.toLowerCase().includes(t))?.name ?? null);
  };
  useEffect(() => {
    if (active) document.getElementById(`example-${active}`)?.scrollIntoView({ block: "nearest" });
  }, [active, open]);

  const choose = (e: Example | undefined) => {
    if (!e) return;
    onPick(e);
    setOpen(false);
  };
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!flat.length) return;
      const i = flat.findIndex((x) => x.name === active);
      const step = e.key === "ArrowDown" ? 1 : -1;
      setActive(flat[(i + step + flat.length) % flat.length].name);
    } else if (e.key === "Enter") {
      e.preventDefault();
      choose(flat.find((x) => x.name === active) ?? flat[0]);
    }
  };

  return (
    <div ref={ref} className="min-w-0 max-md:flex-1 md:relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={`Example: ${fileName}. Choose another`}
        className={cx(
          "flex h-9 w-full min-w-0 cursor-pointer items-center gap-2 rounded-md border px-2.5 font-mono text-xs transition-colors",
          open ? "border-line-strong bg-surface text-fg" : "border-line bg-page text-fg-2 hover:border-line-strong hover:text-fg",
        )}
      >
        <IconFile className="text-accent" />
        <span className="min-w-0 flex-1 truncate text-left">{fileName}</span>
        <IconChevron className={cx("size-3.5 text-muted transition-transform", open && "rotate-180")} />
      </button>
      {open && (
        <div className="absolute top-full z-40 mt-2 origin-top-left max-md:inset-x-2 md:left-0 md:w-[26rem] animate-[pop_0.16s_var(--ease-out-soft)] overflow-hidden rounded-xl border border-line bg-elevated shadow-panel">
          <label className="flex items-center gap-2 border-b border-line px-3">
            <IconSearch className="text-muted" />
            <input
              autoFocus
              value={query}
              onChange={(e) => search(e.target.value)}
              onKeyDown={onKey}
              placeholder={`Search ${examples.length} examples`}
              aria-label="Search examples"
              aria-controls="example-list"
              aria-activedescendant={active ? `example-${active}` : undefined}
              className="h-11 min-w-0 flex-1 bg-transparent text-sm text-fg outline-none placeholder:text-muted"
            />
          </label>
          <ul id="example-list" role="listbox" aria-label="Examples" className="max-h-[min(24rem,55dvh)] overflow-y-auto overscroll-contain py-1.5 scrollbar-thin">
            {groups.map((g) => (
              <li key={g.category} role="presentation">
                <p className="px-3.5 pt-2.5 pb-1 font-mono text-[10.5px] font-semibold tracking-[0.1em] text-muted uppercase">{g.category}</p>
                <ul role="presentation">
                  {g.items.map((e) => {
                    const selected = e.name === current;
                    return (
                      <li
                        key={e.name}
                        id={`example-${e.name}`}
                        role="option"
                        aria-selected={selected}
                        onPointerMove={() => setActive(e.name)}
                        onClick={() => choose(e)}
                        className={cx("mx-1.5 flex cursor-pointer gap-3 rounded-lg px-2.5 py-2", e.name === active && "bg-surface")}
                      >
                        <span className="mt-0.5 w-3.5 shrink-0 text-accent">{selected && <IconCheck className="size-3.5" />}</span>
                        <span className="min-w-0">
                          <span className={cx("block font-mono text-[12.5px]", selected ? "text-accent" : "text-fg")}>{title(e.name)}</span>
                          <span className="mt-0.5 line-clamp-2 block text-xs leading-5 text-muted">{e.description}</span>
                        </span>
                      </li>
                    );
                  })}
                </ul>
              </li>
            ))}
            {flat.length === 0 && <li className="px-4 py-6 text-center text-sm text-muted">No example matches “{query}”.</li>}
          </ul>
        </div>
      )}
    </div>
  );
}
