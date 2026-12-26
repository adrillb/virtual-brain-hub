// Ordenar una lista arrastrando cada fila por su asa, con el dedo o el ratón, o con las flechas del teclado.
// Mientras se arrastra, las filas solo se desplazan a la vista; el orden nuevo se avisa una vez, al soltar.

import { type CSSProperties, type KeyboardEvent, type PointerEvent, useEffect, useRef, useState } from "react";

const EDGE = 70; // cerca del borde de la pantalla, la lista se desplaza sola

function scrollParent(el: Element): Element {
  for (let p = el.parentElement; p; p = p.parentElement)
    if (p.scrollHeight > p.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(p).overflowY)) return p;
  return document.scrollingElement ?? document.documentElement;
}

export function useSortable<T>(items: T[], onChange: (items: T[]) => void) {
  const rows = useRef<(HTMLElement | null)[]>([]);
  const handles = useRef<(HTMLElement | null)[]>([]);
  const [drag, setDrag] = useState<{ from: number; to: number; dy: number; step: number } | null>(null);
  const stop = useRef<(() => void) | null>(null);
  const latest = useRef({ items, onChange });
  latest.current = { items, onChange };
  useEffect(() => () => stop.current?.(), []);

  const move = (from: number, to: number) => {
    const { items: list, onChange: change } = latest.current;
    if (from === to || to < 0 || to >= list.length) return;
    const next = [...list];
    next.splice(to, 0, ...next.splice(from, 1));
    change(next);
  };

  const begin = (from: number, e: PointerEvent) => {
    const row = rows.current[from];
    if (e.button !== 0 || !row || stop.current) return;
    e.preventDefault();
    const boxes = latest.current.items.map((_, i) => rows.current[i]!.getBoundingClientRect());
    const count = boxes.length;
    // Lo que se apartan las demás: el alto de la que se mueve y el hueco entre filas.
    const step = boxes[from].height + (from + 1 < count ? boxes[from + 1].top - boxes[from].bottom : boxes[from].top - boxes[from - 1].bottom);
    const scroller = scrollParent(row);
    const scroll0 = scroller.scrollTop;
    const id = e.pointerId;
    const y0 = e.clientY;
    let y = y0;
    let to = from;
    let frame = 0;
    const update = () => {
      const dy = y - y0 + scroller.scrollTop - scroll0;
      const center = boxes[from].top + boxes[from].height / 2 + dy;
      to = boxes.filter((b, i) => i !== from && b.top + b.height / 2 < center).length;
      setDrag({ from, to, dy, step });
    };
    const tick = () => {
      const by = y < EDGE ? -6 : y > window.innerHeight - EDGE ? 6 : 0;
      if (by) {
        const before = scroller.scrollTop;
        scroller.scrollTop += by;
        if (scroller.scrollTop !== before) update();
      }
      frame = requestAnimationFrame(tick);
    };
    const onMove = (ev: globalThis.PointerEvent) => {
      if (ev.pointerId !== id) return;
      y = ev.clientY;
      update();
    };
    const end = (save: boolean) => {
      stop.current?.();
      setDrag(null);
      if (save) move(from, to);
    };
    const onUp = (ev: globalThis.PointerEvent) => ev.pointerId === id && end(true);
    const onCancel = (ev: globalThis.PointerEvent) => ev.pointerId === id && end(false);
    stop.current = () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onCancel);
      stop.current = null;
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onCancel);
    frame = requestAnimationFrame(tick);
    setDrag({ from, to: from, dy: 0, step });
  };

  const shift = (i: number): CSSProperties | undefined => {
    if (!drag) return undefined;
    if (i === drag.from) return { transform: `translateY(${drag.dy}px)`, position: "relative", zIndex: 1,
      background: "var(--mantine-color-default-hover)", borderRadius: 6 };
    const by = i > drag.from && i <= drag.to ? -drag.step : i < drag.from && i >= drag.to ? drag.step : 0;
    return { transform: `translateY(${by}px)`, transition: "transform 120ms" };
  };

  return {
    row: (i: number) => ({
      ref: (el: HTMLElement | null) => {
        rows.current[i] = el;
      },
      style: shift(i),
    }),
    handle: (i: number) => ({
      ref: (el: HTMLElement | null) => {
        handles.current[i] = el;
      },
      "data-no-swipe": true,
      style: { cursor: drag ? "grabbing" : "grab", touchAction: "none" } as CSSProperties,
      onPointerDown: (e: PointerEvent) => begin(i, e),
      onKeyDown: (e: KeyboardEvent) => {
        const to = e.key === "ArrowUp" ? i - 1 : e.key === "ArrowDown" ? i + 1 : -1;
        if (to < 0 || to >= items.length) return;
        e.preventDefault();
        move(i, to);
        requestAnimationFrame(() => handles.current[to]?.focus());
      },
    }),
  };
}
