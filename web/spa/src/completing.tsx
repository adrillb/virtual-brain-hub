// Completar un ToDo al instante: se marca, se tacha y se pliega sin esperar a la Pi, que lo guarda mientras tanto.
// Si no se puede guardar, vuelve a aparecer con el error.

import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";

const ANIMATION_MS = 900; // lo que dura en app.css (.vbh-leaving)

export function useCompleting({ openIds, save, onSettled, onError }: {
  openIds: number[] | null; // pendientes según los últimos datos; null = aún sin datos
  save: (id: number) => Promise<unknown>;
  onSettled: () => void; // recargar los datos
  onError: (message: string) => void;
}) {
  const [leaving, setLeaving] = useState<ReadonlySet<number>>(new Set());
  const running = useRef(0);

  // Se olvidan cuando los datos ya no los traen como pendientes; así una respuesta vieja no los hace reaparecer.
  const key = openIds?.join(",");
  useEffect(() => {
    if (!openIds) return;
    setLeaving((prev) => {
      const next = new Set([...prev].filter((id) => openIds.includes(id)));
      return next.size === prev.size ? prev : next;
    });
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps

  const complete = useCallback(async (id: number) => {
    setLeaving((prev) => new Set(prev).add(id));
    navigator.vibrate?.(12);
    running.current += 1;
    const animation = new Promise((r) => setTimeout(r, ANIMATION_MS));
    try {
      await save(id);
    } catch (e) {
      setLeaving((prev) => new Set([...prev].filter((x) => x !== id)));
      onError(e instanceof Error ? e.message : String(e));
    }
    await animation;
    running.current -= 1;
    // Marcando varios seguidos, se recarga una vez al final: antes cortaría las animaciones de los demás.
    if (running.current === 0) onSettled();
  }, [save, onSettled, onError]);

  return { leaving, complete };
}

// Envuelve una fila (o una sección entera) y la pliega cuando `leaving`.
export function Leaving({ leaving, children }: { leaving: boolean; children: ReactNode }) {
  return <div className={`vbh-row${leaving ? " vbh-leaving" : ""}`}><div>{children}</div></div>;
}
