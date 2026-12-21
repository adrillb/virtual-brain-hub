import {
  IconBallFootball,
  IconBasket,
  IconBriefcase,
  IconChartLine,
  IconCar,
  IconCoin,
  IconDog,
  IconDental,
  IconGift,
  IconGlassCocktail,
  IconHome,
  IconParking,
  IconPigMoney,
  IconPlane,
  IconReceiptTax,
  IconShirt,
  IconThermometer,
  IconToolsKitchen2,
  IconTrain,
  type Icon,
} from "@tabler/icons-react";

export interface Category {
  id: string;
  name: string;
  icon: Icon;
  color: string;
  // Nombres con los que aparece en el CSV exportado de Monefy.
  aliases: string[];
}

// Gastos: 14 categorías, las mismas del CSV. El orden es el de las casillas alrededor del anillo:
// fila de arriba (4), columna izquierda (3), columna derecha (3) y fila de abajo (4).
export const EXPENSE_CATEGORIES: Category[] = [
  { id: "toiletry", name: "Higiene", icon: IconDental, color: "#5b7ba6", aliases: ["Toiletry"] },
  { id: "vehicles", name: "Vehículos", icon: IconCar, color: "#7d8aa3", aliases: ["Vehículos", "Car"] },
  { id: "clothes", name: "Ropa", icon: IconShirt, color: "#a86fd6", aliases: ["Clothes"] },
  { id: "sports", name: "Deporte", icon: IconBallFootball, color: "#79c9b7", aliases: ["Sports"] },
  { id: "entertainment", name: "Ocio", icon: IconGlassCocktail, color: "#e8a64b", aliases: ["Entertainment"] },
  { id: "taxes", name: "Impuestos", icon: IconReceiptTax, color: "#b48ec7", aliases: ["Taxes"] },
  { id: "travel", name: "Viajes", icon: IconPlane, color: "#e0b52e", aliases: ["Travel", "Taxi"] },
  { id: "groceries", name: "Supermercado", icon: IconBasket, color: "#f08ab4", aliases: ["Groceries"] },
  { id: "gifts", name: "Regalos", icon: IconGift, color: "#c9b3bf", aliases: ["Gifts"] },
  { id: "health", name: "Salud", icon: IconThermometer, color: "#e04f4f", aliases: ["Health"] },
  { id: "transport", name: "Transporte", icon: IconTrain, color: "#e06c6c", aliases: ["Transport"] },
  { id: "house", name: "Casa", icon: IconHome, color: "#6fb1e0", aliases: ["House"] },
  { id: "horus", name: "Horus", icon: IconDog, color: "#d4772c", aliases: ["Horus", "Pets"] },
  { id: "eating_out", name: "Comer fuera", icon: IconToolsKitchen2, color: "#8fb59a", aliases: ["Eating out"] },
];

export const INCOME_CATEGORIES: Category[] = [
  { id: "salary", name: "Nómina", icon: IconBriefcase, color: "#4caf7a", aliases: ["Salary", "Paycheck"] },
  { id: "parking", name: "Parking", icon: IconParking, color: "#66bb8f", aliases: ["Parking"] },
  { id: "other_income", name: "Otros", icon: IconCoin, color: "#8fcfa9", aliases: ["Other"] },
];

// Apartar: dinero que va a Ahorro o a Inversión. No es gasto, pero sale de lo que sobra en el mes.
export const SET_ASIDE_CATEGORIES: Category[] = [
  { id: "to_savings", name: "Ahorro", icon: IconPigMoney, color: "#5a9bd8", aliases: [] },
  { id: "to_investment", name: "Inversión", icon: IconChartLine, color: "#3f74b8", aliases: [] },
];

const ALL = [...EXPENSE_CATEGORIES, ...INCOME_CATEGORIES, ...SET_ASIDE_CATEGORIES];
export const ALL_CATEGORIES = ALL;

// Colores de serie de cada categoría; los que elijas en Ajustes los sustituyen (setCategoryColors).
const DEFAULT_COLORS = new Map(ALL.map((c) => [c.id, c.color]));
export const defaultCategoryColor = (id: string) => DEFAULT_COLORS.get(id) ?? "#868e96";

export function setCategoryColors(overrides: Record<string, string>) {
  for (const c of ALL) c.color = overrides[c.id] ?? DEFAULT_COLORS.get(c.id)!;
}

export const categoryById = (id: string): Category | undefined => ALL.find((c) => c.id === id);

// --- Nombres y casillas elegidos en Ajustes > Finanzas (los guarda finances-svc) --------------
// Se guardan también en el navegador para que la app los tenga sin conexión.

const DEFAULT_NAMES = new Map(ALL.map((c) => [c.id, c.name]));
export const defaultCategoryName = (id: string) => DEFAULT_NAMES.get(id) ?? id;

// Casillas alrededor del anillo: una categoría de gasto o null (casilla vacía).
export let ringSlots: (Category | null)[] = [...EXPENSE_CATEGORIES];
// Las de gasto que se pueden elegir al apuntar (las que están en alguna casilla), en orden de casilla.
export let visibleExpense: Category[] = [...EXPENSE_CATEGORIES];

export interface CategorySettings {
  names: Record<string, string>;
  slots: (string | null)[];
}

const CACHE_KEY = "vbh-money-categories";

export function applyCategorySettings(cfg: CategorySettings | null) {
  for (const c of ALL) c.name = cfg?.names[c.id] || DEFAULT_NAMES.get(c.id)!;
  const valid = cfg?.slots?.length === EXPENSE_CATEGORIES.length;
  ringSlots = valid ? cfg!.slots.map((id) => (id ? categoryById(id) ?? null : null)) : [...EXPENSE_CATEGORIES];
  visibleExpense = ringSlots.filter((c): c is Category => !!c);
}

applyCategorySettings((() => {
  try {
    return JSON.parse(localStorage.getItem(CACHE_KEY) || "null");
  } catch {
    return null;
  }
})());

export function cacheCategorySettings(cfg: CategorySettings) {
  localStorage.setItem(CACHE_KEY, JSON.stringify(cfg));
  applyCategorySettings(cfg);
}

export function categoryFromMonefy(name: string, isIncome: boolean): Category {
  const list = isIncome ? INCOME_CATEGORIES : EXPENSE_CATEGORIES;
  const lower = name.trim().toLowerCase();
  return (
    list.find((c) => c.aliases.some((a) => a.toLowerCase() === lower) || c.name.toLowerCase() === lower
      || DEFAULT_NAMES.get(c.id)!.toLowerCase() === lower) ??
    list[list.length - 1]
  );
}
