// Gesto de deslizar en horizontal. `onSwipe` devuelve true si lo ha usado: entonces no sigue subiendo.
// Así una página con pestañas lo aprovecha y, cuando no tiene a dónde ir, le llega a App, que abre el menú.

import { type TouchEvent, useRef } from "react";

// Donde deslizar ya significa otra cosa: escribir, gráficas (tooltip), selectores de color, ventanas abiertas.
const IGNORE = "input, textarea, select, [data-no-swipe], [role=dialog], .recharts-wrapper, .mantine-ColorPicker-root, .mantine-Slider-root";

// ¿Está el dedo sobre algo que se desplaza en horizontal (una tabla ancha)?
function scrollsSideways(target: Element, root: Element): boolean {
  for (let el: Element | null = target; el && el !== root; el = el.parentElement) {
    if (el.scrollWidth > el.clientWidth + 1 && /auto|scroll/.test(getComputedStyle(el).overflowX)) return true;
  }
  return false;
}

export function useSwipe(onSwipe: (direction: "left" | "right") => boolean) {
  const start = useRef<{ x: number; y: number } | null>(null);
  return {
    onTouchStart: (e: TouchEvent) => {
      const target = e.target as Element;
      start.current = e.touches.length > 1 || target.closest(IGNORE) || scrollsSideways(target, e.currentTarget) ? null
        : { x: e.touches[0].clientX, y: e.touches[0].clientY };
    },
    onTouchEnd: (e: TouchEvent) => {
      const from = start.current;
      start.current = null;
      if (!from) return;
      const dx = e.changedTouches[0].clientX - from.x;
      const dy = e.changedTouches[0].clientY - from.y;
      if (Math.abs(dx) < 60 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
      if (onSwipe(dx < 0 ? "left" : "right")) e.stopPropagation();
    },
  };
}
