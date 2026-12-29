// Apariencia: estilos (Índigo y cian, Clásico), colores por sección, de la app de gastos y de cada
// categoría. Se guarda en la Pi (/api/appearance) para que el móvil y el ordenador vean lo mismo, y en
// el navegador para que la app abra ya con sus colores (también sin conexión).

import { createTheme, DEFAULT_THEME, type CSSVariablesResolver, type MantineColorsTuple } from "@mantine/core";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { api } from "./api";
import { setCategoryColors } from "./money/categories";

export type Preset = "pantone" | "classic";
export const SECTION_KEYS = ["inicio", "todos", "finanzas", "gastos", "tareas", "archivo", "bot", "sistema"] as const;
export type SectionKey = (typeof SECTION_KEYS)[number];
export const MONEY_KEYS = ["primary", "income", "expense", "set_aside", "bg", "ink"] as const;
export type MoneyKey = (typeof MONEY_KEYS)[number];

// Ajustes > Web: modo y qué secciones se ven (menú e Inicio) y en qué orden. Inicio va siempre primero.
export const LAYOUT_KEYS = ["todos", "finanzas", "gastos", "tareas", "archivo", "bot", "sistema"] as const;
export type LayoutKey = (typeof LAYOUT_KEYS)[number];
// En Inicio no sale: es para consultar, no hay nada que avisar.
export const NOT_IN_HOME: LayoutKey[] = ["archivo"];
export type Mode = "auto" | "light" | "dark";
export interface Layout {
  mode: Mode;
  order: LayoutKey[];
  hidden_menu: LayoutKey[];
  hidden_home: LayoutKey[];
  day: boolean;
}
export const DEFAULT_LAYOUT: Layout = { mode: "auto", order: [...LAYOUT_KEYS], hidden_menu: ["gastos"], hidden_home: [], day: true };

export interface Appearance {
  web: { preset: Preset; sections: Partial<Record<SectionKey, string>> };
  money: { preset: Preset; colors: Partial<Record<MoneyKey, string>> };
  categories: Record<string, string>;
  layout: Layout;
}

export const PRESET_LABELS: Record<Preset, string> = { pantone: "Índigo y cian", classic: "Clásico" };
export const SECTION_LABELS: Record<SectionKey, string> = {
  inicio: "Inicio", todos: "ToDos", finanzas: "Finanzas", gastos: "Gastos", tareas: "Meister", archivo: "Archivo", bot: "Bot", sistema: "Sistema",
};
export const MONEY_LABELS: Record<MoneyKey, string> = {
  primary: "Cabecera y botones", income: "Ingresos", expense: "Gastos", set_aside: "Apartar", bg: "Fondo", ink: "Texto",
};

// La paleta Pantone "Índigo y cian".
export const PANTONE = {
  fondo: "#dde5ed", // 656 C
  apoyo: "#98a4ae", // 7543 C
  texto: "#041e42", // 282 C
  principal: "#685bc7", // 2725 C
  acento: "#05c3de", // 311 C
};

const SECTION_PRESETS: Record<Preset, Record<SectionKey, string>> = {
  // Los colores de siempre en las secciones; Bot y Sistema, de la paleta (principal y apoyo).
  pantone: {
    inicio: "#12b886", todos: "#15aabf", finanzas: "#4c6ef5", gastos: "#40c057",
    tareas: "#be4bdb", archivo: "#228be6", bot: PANTONE.principal, sistema: "#7d8b99",
  },
  // Los de antes (colores de Mantine).
  classic: {
    inicio: "#12b886", todos: "#15aabf", finanzas: "#4c6ef5", gastos: "#40c057",
    tareas: "#be4bdb", archivo: "#228be6", bot: "#868e96", sistema: "#868e96",
  },
};

const MONEY_PRESETS: Record<Preset, Record<MoneyKey, string>> = {
  pantone: {
    primary: PANTONE.principal, income: "#0aafc7", expense: "#e5677d", set_aside: "#3460b8",
    bg: PANTONE.fondo, ink: PANTONE.texto,
  },
  classic: {
    primary: "#7cc794", income: "#7cc794", expense: "#f08080", set_aside: "#5a9bd8", bg: "#f1fbf4", ink: "#4a5a52",
  },
};
// En Clásico, los tonos oscuros exactos de antes; en el resto se calculan oscureciendo el color.
const CLASSIC_DARK: Partial<Record<MoneyKey, string>> = { primary: "#5fb37b", income: "#5fb37b", expense: "#e06666" };

// Colores de Mantine que corresponden a los de Clásico, para que se vean exactamente igual que antes.
const MANTINE_NAMES: Record<string, string> = {
  "#12b886": "teal", "#15aabf": "cyan", "#4c6ef5": "indigo", "#40c057": "green", "#be4bdb": "grape", "#228be6": "blue", "#868e96": "gray",
};

export const DEFAULT_APPEARANCE: Appearance = {
  web: { preset: "pantone", sections: {} },
  money: { preset: "pantone", colors: {} },
  categories: {},
  layout: DEFAULT_LAYOUT,
};

// Clásico deja la app exactamente como era (también las categorías); Índigo y cian conserva tus categorías.
export function applyMoneyPreset(a: Appearance, preset: Preset): Appearance {
  return { ...a, money: { preset, colors: {} }, categories: preset === "classic" ? {} : a.categories };
}

export const sectionDefault = (a: Appearance, key: SectionKey) => SECTION_PRESETS[a.web.preset][key];
export const moneyDefault = (a: Appearance, key: MoneyKey) => MONEY_PRESETS[a.money.preset][key];
export const sectionHex = (a: Appearance, key: SectionKey) => a.web.sections[key] ?? sectionDefault(a, key);
export const moneyHex = (a: Appearance, key: MoneyKey) => a.money.colors[key] ?? moneyDefault(a, key);

// --- Colores ---------------------------------------------------------------------------------

function rgb(hex: string): [number, number, number] {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

export function mix(hex: string, other: string, amount: number): string {
  const a = rgb(hex);
  const b = rgb(other);
  return `#${a.map((v, i) => Math.round(v + (b[i] - v) * amount).toString(16).padStart(2, "0")).join("")}`;
}

// Diez tonos para Mantine: claros mezclando con blanco, el 6 es el color elegido, oscuros con negro.
function shades(hex: string): MantineColorsTuple {
  const name = MANTINE_NAMES[hex.toLowerCase()];
  if (name) return DEFAULT_THEME.colors[name];
  const light = [0.92, 0.82, 0.66, 0.5, 0.32, 0.15].map((t) => mix(hex, "#ffffff", t));
  const dark = [0.14, 0.28, 0.42].map((t) => mix(hex, "#000000", t));
  return [...light, hex, ...dark] as unknown as MantineColorsTuple;
}

// Modo oscuro de Índigo y cian: los grises de Mantine teñidos del azul marino de la paleta.
const NAVY_DARK: MantineColorsTuple = [
  "#c9d1dc", "#b1bccb", "#8391a6", "#66758c", "#3a4a63", "#2e3d56", "#22314a", "#18273f", "#0f1e36", "#08152a",
];

export const sectionColor = (key: SectionKey) => `vb-${key}`;
// Color de texto o icono de la sección (más claro en modo oscuro).
export const sectionVar = (key: SectionKey) => `var(--mantine-color-vb-${key}-text)`;

export function buildTheme(a: Appearance) {
  const pantone = a.web.preset === "pantone";
  const colors: Record<string, MantineColorsTuple> = {};
  for (const key of SECTION_KEYS) colors[sectionColor(key)] = shades(sectionHex(a, key));
  // accent: botones y casillas de la interfaz (en Índigo y cian, el principal).
  colors.accent = pantone ? shades(PANTONE.principal) : DEFAULT_THEME.colors.teal;
  if (pantone) {
    colors.brand = colors.accent;
    colors.dark = NAVY_DARK;
  }
  return createTheme({
    primaryColor: pantone ? "brand" : "indigo",
    defaultRadius: "md",
    autoContrast: pantone,
    colors,
  });
}

const NO_VARS: Record<string, string> = {};
export const buildCssResolver = (a: Appearance): CSSVariablesResolver => () =>
  a.web.preset === "pantone"
    ? {
        variables: {},
        light: { "--mantine-color-text": PANTONE.texto, "--mantine-color-dimmed": "#5f6e7d", "--vbh-page": PANTONE.fondo },
        dark: { "--vbh-page": NAVY_DARK[8] },
      }
    : { variables: NO_VARS, light: NO_VARS, dark: NO_VARS };

// Variables CSS de la app de gastos.
export function moneyVars(a: Appearance): Record<string, string> {
  const c = (k: MoneyKey) => moneyHex(a, k);
  const dark = (k: MoneyKey) =>
    a.money.preset === "classic" && !a.money.colors[k] && CLASSIC_DARK[k] ? CLASSIC_DARK[k]! : mix(c(k), "#000000", 0.16);
  return {
    "--primary": c("primary"),
    "--primary-dark": dark("primary"),
    "--income": c("income"),
    "--income-dark": dark("income"),
    "--expense": c("expense"),
    "--expense-dark": dark("expense"),
    "--set-aside": c("set_aside"),
    "--bg": c("bg"),
    "--ink": c("ink"),
  };
}

// --- Guardado y contexto -----------------------------------------------------------------------

const STORAGE_KEY = "vbh-appearance";

function normalize(raw: unknown): Appearance {
  const r = (raw ?? {}) as Partial<Appearance>;
  const preset = (p: unknown): Preset => (p === "classic" ? "classic" : "pantone");
  return {
    web: { preset: preset(r.web?.preset), sections: { ...(r.web?.sections ?? {}) } },
    money: { preset: preset(r.money?.preset), colors: { ...(r.money?.colors ?? {}) } },
    categories: { ...(r.categories ?? {}) },
    layout: normalizeLayout(r.layout),
  };
}

function normalizeLayout(raw: Partial<Layout> | undefined): Layout {
  const keys = (v: unknown, fallback: LayoutKey[]) =>
    Array.isArray(v) ? v.filter((k): k is LayoutKey => (LAYOUT_KEYS as readonly string[]).includes(k)) : fallback;
  const order = keys(raw?.order, [...LAYOUT_KEYS]);
  return {
    mode: raw?.mode === "light" || raw?.mode === "dark" ? raw.mode : "auto",
    order: [...new Set([...order, ...LAYOUT_KEYS])],
    hidden_menu: keys(raw?.hidden_menu, DEFAULT_LAYOUT.hidden_menu),
    hidden_home: keys(raw?.hidden_home, []),
    day: raw?.day !== false,
  };
}

function readLocal(): Appearance {
  try {
    return normalize(JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null"));
  } catch {
    return normalize(null);
  }
}

interface AppearanceCtx {
  appearance: Appearance;
  update: (change: (a: Appearance) => Appearance) => void;
  refresh: () => void;
  saveError: string | null;
}

const Ctx = createContext<AppearanceCtx | null>(null);

export function useAppearance(): AppearanceCtx {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useAppearance fuera de AppearanceProvider");
  return ctx;
}

export function AppearanceProvider({ children }: { children: (a: Appearance) => ReactNode }) {
  const [appearance, setAppearance] = useState<Appearance>(readLocal);
  const [saveError, setSaveError] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const dirty = useRef(false);

  // Sin pasar por api.get: un 401 aquí (antes de iniciar sesión) no debe cerrar la sesión de la web.
  const refresh = useCallback(() => {
    fetch("/api/appearance", { credentials: "same-origin" })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!data || dirty.current) return;
        const next = normalize(data);
        localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
        setAppearance(next);
      })
      .catch(() => {});
  }, []);

  useEffect(refresh, [refresh]);

  const update = useCallback((change: (a: Appearance) => Appearance) => {
    setAppearance((prev) => {
      const next = normalize(change(prev));
      localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      dirty.current = true;
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => {
        api
          .post<Appearance>("/api/appearance", next)
          .then(() => setSaveError(null))
          .catch((e) => setSaveError(e instanceof Error ? e.message : "No se pudo guardar"))
          .finally(() => (dirty.current = false));
      }, 500);
      return next;
    });
  }, []);

  // Las categorías se pintan desde categories.ts: se actualizan antes de dibujar.
  useMemo(() => setCategoryColors(appearance.categories), [appearance.categories]);

  // Color de la barra de estado del móvil: el de la app de gastos dentro de ella, el principal fuera.
  const { pathname } = useLocation();
  useEffect(() => {
    const meta = document.querySelector('meta[name="theme-color"]');
    if (!meta) return;
    meta.setAttribute("content", pathname.startsWith("/dinero") ? moneyHex(appearance, "primary") : sectionHex(appearance, "inicio"));
  }, [pathname, appearance]);

  const value = useMemo(() => ({ appearance, update, refresh, saveError }), [appearance, update, refresh, saveError]);
  return <Ctx.Provider value={value}>{children(appearance)}</Ctx.Provider>;
}
