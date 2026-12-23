// Deudas para enlazar gastos desde la app. Se guarda una copia para poder elegirlas sin conexión.

import { useCallback, useEffect, useState } from "react";
import { api } from "../api";

export interface DebtOption {
  id: string;
  creditor: string;
  remaining_cents: number;
}

const KEY = "vbh-money-debts";

function read(): DebtOption[] {
  try {
    const list = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

export function useDebts() {
  const [debts, setDebts] = useState<DebtOption[]>(read);
  const reload = useCallback(() => {
    api.get<{ debts: DebtOption[] }>("/api/finances/debts")
      .then((r) => {
        const list = r.debts.map(({ id, creditor, remaining_cents }) => ({ id, creditor, remaining_cents }));
        localStorage.setItem(KEY, JSON.stringify(list));
        setDebts(list);
      })
      .catch(() => {}); // sin conexión: siguen las guardadas
  }, []);
  useEffect(reload, [reload]);
  return { debts, reload };
}
