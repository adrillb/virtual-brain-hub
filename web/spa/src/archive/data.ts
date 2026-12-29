// Archivo: tipos, iconos y textos que comparten la sección y sus ajustes.

import {
  IconBallFootball, IconBook, IconBuildingMonument, IconDeviceGamepad2, IconGift, IconGlassFull, IconMapPin, IconMovie, IconMusic,
  IconPlane, IconPlant2, IconShoppingBag, IconSoup, IconStar, IconTicket, IconToolsKitchen2,
} from "@tabler/icons-react";
import { fold } from "../money/search";

export type Kind = "text" | "long" | "number" | "choice" | "link" | "date" | "list";
export interface Item {
  title: string;
  done: boolean;
}
export type Value = string | number | Item[] | null;

export interface Field {
  id: number;
  name: string;
  kind: Kind;
  options: string[];
}
export interface Collection {
  id: number;
  name: string;
  icon: string;
  todo_label: string;
  done_label: string;
  holds: boolean; // sus fichas agrupan otras, como un viaje
  fields: Field[];
}
export interface Visit {
  id: number;
  day: string | null;
  rating: number | null;
  who: string[];
  comment: string;
}
export interface Entry {
  id: number;
  collection_id: number;
  title: string;
  note: string;
  tags: string[];
  done: boolean;
  parent_id: number | null;
  values: Record<string, Value>;
  visits: Visit[]; // la más reciente primero; las que no tienen fecha, al final
  created_at: string;
}
export interface Overview {
  today: string;
  kinds: Record<Kind, string>;
  collections: Collection[];
  entries: Entry[];
}

export const ICONS: Record<string, typeof IconStar> = {
  restaurant: IconToolsKitchen2, movie: IconMovie, book: IconBook, soup: IconSoup, plane: IconPlane, ticket: IconTicket,
  star: IconStar, music: IconMusic, gift: IconGift, glass: IconGlassFull, game: IconDeviceGamepad2, place: IconMapPin,
  monument: IconBuildingMonument, plant: IconPlant2, sport: IconBallFootball, shopping: IconShoppingBag,
};
export const iconOf = (key: string) => ICONS[key] ?? IconStar;

const dayFmt = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short", year: "numeric" });
export const dayText = (iso: string) => dayFmt.format(new Date(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10))));

const isList = (v: Value | undefined): v is Item[] => Array.isArray(v);
export const listOf = (entry: Entry, field: Field) => {
  const v = entry.values[field.id];
  return isList(v) ? v : [];
};
/** La nota de la última vez que se puso una. */
export const ratingOf = (entry: Entry) => entry.visits.find((v) => v.rating !== null)?.rating ?? null;
export const lastDay = (entry: Entry) => entry.visits.find((v) => v.day)?.day ?? null;

/** Un valor corto, para la lista y el resumen de la ficha. */
export function shortValue(field: Field, value: Value | undefined): string | null {
  if (value === undefined || value === null || isList(value) || field.kind === "long" || field.kind === "link") return null;
  return field.kind === "date" ? `${field.name}: ${dayText(String(value))}` : field.kind === "number" ? `${field.name}: ${value}` : String(value);
}

/** La línea gris de cada ficha: sus opciones y fechas y, si está hecha, cómo y cuándo fue. */
export function summary(entry: Entry, collection: Collection): string {
  const values = collection.fields.filter((f) => f.kind === "choice" || f.kind === "date")
    .map((f) => shortValue(f, entry.values[f.id])).filter((x): x is string => !!x);
  if (!entry.done) return [...values, ...entry.tags.map((t) => `#${t}`)].join(" · ");
  const rating = ratingOf(entry);
  const last = lastDay(entry);
  return [rating !== null && `${rating}/10`, entry.visits.length > 1 && `${entry.visits.length} veces`, last && dayText(last),
    ...values.slice(0, last ? 1 : 3)].filter(Boolean).join(" · ");
}

/** Todo lo buscable de una ficha, sin tildes ni mayúsculas. */
export function searchText(entry: Entry, collection: Collection): string {
  const values = collection.fields.map((f) => {
    const v = entry.values[f.id];
    return isList(v) ? v.map((i) => i.title).join(" ") : v ?? "";
  });
  return fold([entry.title, entry.note, ...entry.tags.map((t) => `#${t}`), ...values,
    ...entry.visits.flatMap((v) => [v.comment, ...v.who])].join(" "));
}
export const matches = (text: string, query: string) => fold(query).trim().split(/\s+/).every((w) => text.includes(w));

export type Sort = "recent" | "name" | "rating";
const later = (a: string | null, b: string | null) => (a === b ? 0 : a === null ? 1 : b === null ? -1 : b.localeCompare(a));
/** Pendientes: lo último apuntado (en los viajes, el que antes empieza). Hechas: lo más reciente. */
export function sorter(collection: Collection, done: boolean, sort: Sort) {
  const byName = (a: Entry, b: Entry) => a.title.localeCompare(b.title, "es");
  const start = collection.holds ? collection.fields.find((f) => f.kind === "date") : undefined;
  return (a: Entry, b: Entry) => {
    if (sort === "name") return byName(a, b);
    if (sort === "rating") return (ratingOf(b) ?? 0) - (ratingOf(a) ?? 0) || byName(a, b);
    if (done) return later(lastDay(a), lastDay(b)) || b.id - a.id;
    const [x, y] = start ? [a.values[start.id], b.values[start.id]] : [null, null];
    if (x && y) return String(x).localeCompare(String(y));
    return x ? -1 : y ? 1 : b.id - a.id;
  };
}

export const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));
