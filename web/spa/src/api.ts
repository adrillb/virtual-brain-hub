// Cliente de la API de web-svc. La cookie de sesión viaja sola (mismo origen).

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

// Demostración con datos inventados. El modo se fija al abrir la página; si otra pestaña entra o sale de ella, esta se
// recarga antes de enviar o guardar nada: un gasto de verdad no puede acabar en la demostración, ni al revés.
export const DEMO_FLAG = "vbh-demo";
export const isDemo = localStorage.getItem(DEMO_FLAG) === "1";
const modeChanged = () => (localStorage.getItem(DEMO_FLAG) === "1") !== isDemo;
const restart = () => {
  location.replace("/inicio");
  return new Promise<never>(() => {});
};
window.addEventListener("storage", () => modeChanged() && restart());

let onUnauthorized: () => void = () => {};
export function setUnauthorizedHandler(handler: () => void) {
  onUnauthorized = handler;
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  if (modeChanged()) return restart();
  const res = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      // web-svc exige esta cabecera en los POST (defensa CSRF).
      "X-Requested-With": "vbh",
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => null);
  if (modeChanged()) return restart();
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith("/auth/")) onUnauthorized();
    const err = data?.error ?? {};
    throw new ApiError(res.status, err.code ?? `http_${res.status}`, err.message ?? res.statusText);
  }
  return data as T;
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
};

// ---------------------------------------------------------------------------
// Tipos de las respuestas
// ---------------------------------------------------------------------------

export interface ServiceHealth {
  name: string;
  ok: boolean;
  version?: string;
  uptime_s?: number;
  rss_mb?: number | null;
  error?: string;
}

export interface RebootCount {
  all: number;
  sudden: number; // de golpe
}

export interface SystemStatus {
  pi: {
    temperature_c: number | null;
    memory_mb: { total: number; available: number; used: number; swap_total: number; swap_used: number } | null;
    load_avg: number[] | null;
    uptime_s: number | null;
    disk_gb: { total: number; used: number; free: number };
  };
  services: ServiceHealth[];
  // Horas en segundos (epoch); `since`: desde cuándo se vigila.
  reboots: { since: number | null; month?: RebootCount; total?: RebootCount; events: { sudden: boolean; off: number | null; on: number | null }[] };
}

export interface Task {
  id: number;
  name: string;
  project_id: number;
  project_name: string;
  section_name: string;
  due_local_date: string | null;
  due_local_time: string | null;
}

export interface ProjectRow {
  project_id: number;
  project_name: string;
  open: number;
  overdue: number;
  today: number;
  upcoming: number;
  no_due: number;
}

export interface TasksDashboard {
  today: string;
  until: string;
  overdue: Task[];
  due_today: Task[];
  upcoming: Task[];
  by_project: ProjectRow[];
  totals: { open: number; overdue: number; today: number; upcoming: number };
}

export interface DailySummary {
  text: string;
}

export interface ActivityDay {
  date: string;
  messages: number;
  voice: number;
  errors: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost_eur: number;
}

export interface OpenAIConsumption {
  cost: number;
  requests: number;
  input_tokens: number; // incluye los cacheados
  cached_tokens: number;
  output_tokens: number;
  audio_seconds: number;
}

// Datos reales de OpenAI. Sin clave de administración en el bot solo llega configured: false.
export type OpenAIUsage = { configured: false } | {
  configured: true;
  stale: boolean;
  currency: string;
  from: string;
  to: string;
  days: (OpenAIConsumption & { date: string })[];
  totals: OpenAIConsumption;
  month_cost: number;
  models: (OpenAIConsumption & { model: string })[];
  fetched_at: string;
};

export interface BotActivity {
  from: string;
  to: string;
  days: ActivityDay[];
  totals: Omit<ActivityDay, "date">;
  by_user: { user: string; messages: number }[];
  top_tools: { name: string; count: number }[];
  recent_errors: { ts: string; user: string; text: string; error: string }[];
  price_eur_per_1m: { input: number; output: number };
}
