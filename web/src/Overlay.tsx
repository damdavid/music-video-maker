import { type ReactNode, useEffect, useId, useRef } from "react";

type Props = { title: string; onClose: () => void; children: ReactNode; /** A drawer slides in from the right; a dialog sits in the middle, a small one only as wide as a short form needs. */ kind?: "drawer" | "dialog" | "small" };

/** A panel over the whole app. Escape, the close button or a click outside closes it. */
export function Overlay({ title, onClose, children, kind = "dialog" }: Props) {
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    // Unless something inside asked for the focus, like the only field of a short form.
    if (!box.current?.contains(before)) box.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      // Only the topmost panel reacts, so Escape in a folder picker doesn't also close what opened it.
      const open = document.querySelectorAll("[role=dialog]");
      if (e.key === "Escape" && open[open.length - 1] === box.current) close.current();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      before?.focus();
    };
  }, []);
  return (
    <div className={`modal-backdrop ${kind}`} onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={box} tabIndex={-1} className={{ drawer: "drawer", dialog: "modal wide", small: "modal wide small" }[kind]} role="dialog" aria-modal="true" aria-labelledby={id}>
        <header className="overlay-head">
          <h2 id={id}>{title}</h2>
          <button className="iconbtn" aria-label="Close" onClick={onClose}>✕</button>
        </header>
        <div className="overlay-body">{children}</div>
      </div>
    </div>
  );
}
