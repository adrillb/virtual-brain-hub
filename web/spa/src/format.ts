// Formatos en español.

const dayFmt = new Intl.DateTimeFormat("es-ES", { weekday: "short", day: "numeric", month: "short" });
const shortFmt = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "numeric" });
const dateTimeFmt = new Intl.DateTimeFormat("es-ES", { dateStyle: "short", timeStyle: "short" });

// "2026-12-21" es una fecha local: construirla sin zona para que no cambie de día.
const localDate = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
};

export const formatDay = (iso: string) => dayFmt.format(localDate(iso));
export const formatShortDay = (iso: string) => shortFmt.format(localDate(iso));
export const formatDateTime = (iso: string) => dateTimeFmt.format(new Date(iso));

export const formatEur = (value: number) =>
  new Intl.NumberFormat("es-ES", {
    style: "currency",
    currency: "EUR",
    minimumFractionDigits: value < 1 ? 3 : 2,
    maximumFractionDigits: value < 1 ? 4 : 2,
  }).format(value);

export const formatNumber = (value: number) => new Intl.NumberFormat("es-ES").format(value);

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null) return "—";
  const d = Math.floor(seconds / 86400);
  const h = Math.floor((seconds % 86400) / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (d) return `${d} d ${h} h`;
  if (h) return `${h} h ${m} min`;
  return `${m} min`;
}
