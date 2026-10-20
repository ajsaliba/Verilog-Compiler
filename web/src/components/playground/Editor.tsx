import { type KeyboardEvent, type Ref, useImperativeHandle, useMemo, useRef } from "react";
import { highlightPython, tokenLines } from "../../lib/highlight.ts";
import { cx } from "../ui.tsx";

export interface EditorHandle {
  /** Focus the editor with the caret at a 1-based line and column, scrolled into view. */
  goto(line: number, col?: number): void;
}

const INDENT = "    ";
const METRICS = "font-mono text-[13px] leading-[1.65] tracking-normal [tab-size:4]";

/** Replace the selection with `text`, keeping the browser's undo history when possible. */
function insert(el: HTMLTextAreaElement, text: string) {
  el.focus();
  if (!document.execCommand("insertText", false, text)) {
    el.setRangeText(text, el.selectionStart, el.selectionEnd, "end");
    el.dispatchEvent(new Event("input", { bubbles: true }));
  }
}

/** Rewrite every line touched by the selection with `edit`, keeping it selected. */
function editLines(el: HTMLTextAreaElement, edit: (line: string) => string) {
  const { value, selectionStart: s, selectionEnd: e } = el;
  const start = value.lastIndexOf("\n", s - 1) + 1;
  const endNl = value.indexOf("\n", e === s ? e : e - 1);
  const end = endNl === -1 ? value.length : endNl;
  const block = value.slice(start, end).split("\n").map(edit).join("\n");
  el.setSelectionRange(start, end);
  insert(el, block);
  el.setSelectionRange(start, start + block.length);
}

export function Editor({
  value,
  onChange,
  onRun,
  errorLine,
  label,
  ref,
}: {
  value: string;
  onChange: (value: string) => void;
  onRun: () => void;
  errorLine?: number | null;
  label: string;
  ref?: Ref<EditorHandle>;
}) {
  const area = useRef<HTMLTextAreaElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const lines = useMemo(() => tokenLines(highlightPython(value)), [value]);

  useImperativeHandle(ref, () => ({
    goto(line, col = 1) {
      const el = area.current;
      if (!el) return;
      const rows = el.value.split("\n");
      const offset = rows.slice(0, line - 1).reduce((n, r) => n + r.length + 1, 0) + Math.max(0, col - 1);
      el.focus({ preventScroll: true });
      el.setSelectionRange(offset, offset);
      const lineHeight = 13 * 1.65;
      scroller.current?.scrollTo({ top: Math.max(0, (line - 4) * lineHeight), behavior: "smooth" });
    },
  }));

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    const el = e.currentTarget;
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      onRun();
    } else if (e.key === "Tab" && !e.altKey && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      if (e.shiftKey) editLines(el, (l) => l.replace(/^ {1,4}/, ""));
      else if (el.value.slice(el.selectionStart, el.selectionEnd).includes("\n")) editLines(el, (l) => INDENT + l);
      else insert(el, INDENT);
    } else if ((e.ctrlKey || e.metaKey) && e.key === "/") {
      e.preventDefault();
      const start = el.value.lastIndexOf("\n", el.selectionStart - 1) + 1;
      const end = el.value.indexOf("\n", el.selectionEnd);
      const selected = el.value.slice(start, end === -1 ? undefined : end).split("\n").filter((l) => l.trim());
      const uncomment = selected.length > 0 && selected.every((l) => /^\s*#/.test(l));
      editLines(el, (l) => (uncomment ? l.replace(/^(\s*)# ?/, "$1") : l.trim() ? l.replace(/^(\s*)/, "$1# ") : l));
    } else if (e.key === "Enter" && !e.shiftKey && !e.ctrlKey && !e.metaKey && !e.altKey) {
      // Keep the indentation, and indent one more level after a line ending in ':'.
      e.preventDefault();
      const before = el.value.slice(0, el.selectionStart);
      const current = before.slice(before.lastIndexOf("\n") + 1);
      const indent = /^\s*/.exec(current)![0] + (/:\s*(#.*)?$/.test(current) ? INDENT : "");
      insert(el, "\n" + indent);
    } else if (e.key === "Backspace" && el.selectionStart === el.selectionEnd) {
      // Delete a whole indent level inside leading whitespace.
      const before = el.value.slice(0, el.selectionStart);
      const current = before.slice(before.lastIndexOf("\n") + 1);
      if (current.length > 0 && /^ +$/.test(current) && current.length % 4 === 0) {
        e.preventDefault();
        el.setSelectionRange(el.selectionStart - 4, el.selectionStart);
        insert(el, "");
      }
    }
  };

  return (
    <div ref={scroller} className="relative h-full overflow-auto scrollbar-thin bg-recessed/40">
      <div className="flex min-h-full w-max min-w-full">
        <div aria-hidden className={cx(METRICS, "sticky left-0 z-10 shrink-0 select-none border-r border-line bg-surface py-4 pr-3 pl-4 text-right text-muted/60 tabular-nums")}>
          {lines.map((_, i) => (
            <div key={i} className={cx(i + 1 === errorLine && "font-semibold text-danger")}>
              {i + 1}
            </div>
          ))}
        </div>
        <div className="relative flex-1">
          <pre aria-hidden className={cx(METRICS, "m-0 min-h-full py-4 pr-6 pl-4 whitespace-pre")}>
            {lines.map((line, i) => (
              <div key={i} className={cx(i + 1 === errorLine && "-mr-6 -ml-4 bg-danger-soft pr-6 pl-4 shadow-[inset_2px_0_0_var(--danger)]")}>
                {line.map((t, k) => (
                  <span key={k} className={t.kind === "plain" ? undefined : `tok-${t.kind}`}>
                    {t.text}
                  </span>
                ))}
                {"\n"}
              </div>
            ))}
          </pre>
          <textarea
            ref={area}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={onKeyDown}
            aria-label={label}
            spellCheck={false}
            autoCapitalize="off"
            autoComplete="off"
            autoCorrect="off"
            wrap="off"
            className={cx(
              METRICS,
              "absolute inset-0 m-0 block size-full resize-none overflow-hidden border-0 bg-transparent py-4 pr-6 pl-4 whitespace-pre",
              "text-transparent caret-accent outline-none selection:bg-accent/25 selection:text-transparent",
            )}
          />
        </div>
      </div>
    </div>
  );
}
