import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

// Carga un GET de la API, con recarga manual y, opcionalmente, periódica. Con path null no carga nada.
export function useApi<T>(path: string | null, refreshMs?: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  // Con mala red las respuestas pueden llegar desordenadas: solo vale la de la última petición.
  const last = useRef(0);

  const reload = useCallback(async () => {
    if (path === null) {
      setLoading(false);
      return;
    }
    const mine = ++last.current;
    setLoading(true);
    try {
      const fresh = await api.get<T>(path);
      if (mine !== last.current) return;
      setData(fresh);
      setError(null);
    } catch (e) {
      if (mine === last.current) setError(e instanceof Error ? e.message : String(e));
    } finally {
      if (mine === last.current) setLoading(false);
    }
  }, [path]);

  useEffect(() => {
    reload();
    if (!refreshMs) return;
    const id = setInterval(reload, refreshMs);
    return () => clearInterval(id);
  }, [reload, refreshMs]);

  return { data, error, loading, reload };
}
