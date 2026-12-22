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

// Importes muy pequeños (fracciones de céntimo): dos cifras significativas, sin llegar a "0,00".
export const formatCost = (value: number, currency: string) =>
  new Intl.NumberFormat("es-ES", {
    style: "currency", currency, currencyDisplay: "narrowSymbol",
    ...(value > 0 && value < 1 ? { maximumSignificantDigits: 2 } : { minimumFractionDigits: 2, maximumFractionDigits: 2 }),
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

// Importes de finanzas: siempre 2 decimales y separador de miles ("2.199,48 €", no "2199,48 €").
const moneyFmt = new Intl.NumberFormat("es-ES", {
  style: "currency", currency: "EUR", minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: "always",
} as unknown as Intl.NumberFormatOptions);
const moneyFmt0 = new Intl.NumberFormat("es-ES", {
  style: "currency", currency: "EUR", maximumFractionDigits: 0, useGrouping: "always",
} as unknown as Intl.NumberFormatOptions);
export const formatMoney = (euros: number) => moneyFmt.format(euros);
export const formatMoney0 = (euros: number) => moneyFmt0.format(euros);
