// Bucket list para enlazar ahorros desde la app. Se guarda una copia para poder elegir sin conexión.

import { useCallback, useEffect, useState } from "react";
import { api } from "../api";

export interface GoalOption {
  id: string;
  name: string;
  done: boolean;
}

const KEY = "vbh-money-goals";

function read(): GoalOption[] {
  try {
    const list = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

export function useGoals() {
  const [goals, setGoals] = useState<GoalOption[]>(read);
  const reload = useCallback(() => {
    api.get<{ goals: { id: string; name: string; done: number }[] }>("/api/finances/goals")
      .then((r) => {
        const list = r.goals.map(({ id, name, done }) => ({ id, name, done: !!done }));
        localStorage.setItem(KEY, JSON.stringify(list));
        setGoals(list);
      })
      .catch(() => {}); // sin conexión: siguen los guardados
  }, []);
  useEffect(reload, [reload]);
  return { goals, reload };
}
