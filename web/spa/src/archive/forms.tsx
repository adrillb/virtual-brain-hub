// Formularios del Archivo: los campos de una ficha y los datos de cada vez que se ha hecho. Todo es opcional.

import { Autocomplete, Group, NumberInput, Rating, Stack, TagsInput, Text, Textarea, TextInput } from "@mantine/core";
import { useEffect, useState } from "react";
import { api } from "../api";
import { cleanUrl } from "../NoteInput";
import { ChecklistEditor } from "../pages/Todos";
import type { Field, Item, Value, Visit } from "./data";

export type Values = Record<string, Value>;

/** Listos para enviar: las direcciones, completas («ejemplo.com» -> «https://ejemplo.com»). */
export function readyValues(fields: Field[], values: Values): Values {
  const out: Values = {};
  for (const f of fields) {
    const v = values[f.id];
    if (v === undefined) continue;
    out[f.id] = f.kind === "link" && typeof v === "string" && v.trim() ? cleanUrl(v) ?? v : v;
  }
  return out;
}
export const badLink = (fields: Field[], values: Values) =>
  fields.find((f) => f.kind === "link" && typeof values[f.id] === "string" && String(values[f.id]).trim() && !cleanUrl(String(values[f.id])));

export function ValueFields({ fields, values, onChange }: { fields: Field[]; values: Values; onChange: (values: Values) => void }) {
  const set = (f: Field, v: Value) => onChange({ ...values, [f.id]: v });
  return (
    <>
      {fields.map((f) => {
        const v = values[f.id];
        const text = v === undefined || v === null || Array.isArray(v) ? "" : String(v);
        if (f.kind === "list") {
          return <ChecklistEditor key={f.id} label={f.name} items={Array.isArray(v) ? v : []}
            onChange={(items) => set(f, items.map(({ title, done }): Item => ({ title, done })))} />;
        }
        if (f.kind === "long") {
          return <Textarea key={f.id} label={f.name} autosize minRows={2} value={text} onChange={(e) => set(f, e.currentTarget.value)} />;
        }
        if (f.kind === "choice") {
          return <Autocomplete key={f.id} label={f.name} data={f.options} value={text} maxLength={60} onChange={(x) => set(f, x)}
            placeholder={f.options.length ? "Elige o escribe otra" : undefined} />;
        }
        if (f.kind === "number") {
          return <NumberInput key={f.id} label={f.name} value={typeof v === "number" ? v : ""} decimalSeparator="," hideControls
            inputMode="decimal" onChange={(x) => set(f, typeof x === "number" ? x : x === "" ? null : Number(x))} />;
        }
        return (
          <TextInput key={f.id} label={f.name} value={text} type={f.kind === "date" ? "date" : "text"}
            {...(f.kind === "link" ? { inputMode: "url" as const, autoCapitalize: "none", placeholder: "https://…",
              error: badLink([f], values) ? "Esa dirección no parece válida" : undefined } : {})}
            onChange={(e) => set(f, e.currentTarget.value)} />
        );
      })}
    </>
  );
}

export type VisitDraft = Omit<Visit, "id">;
export const NO_VISIT: VisitDraft = { day: null, rating: null, who: [], comment: "" };

// Los nombres de Cumpleaños, para no tener que escribirlos. Si no se pueden leer, se escriben.
let people: Promise<string[]> | null = null;
function usePeople() {
  const [names, setNames] = useState<string[]>([]);
  useEffect(() => {
    people ??= api.get<{ people: { name: string }[] }>("/api/todos/people").then((r) => [...new Set(r.people.map((p) => p.name))]);
    people.then(setNames).catch(() => (people = null));
  }, []);
  return names;
}

export function VisitFields({ value, today, onChange }: { value: VisitDraft; today: string; onChange: (v: VisitDraft) => void }) {
  const names = usePeople();
  return (
    <Stack gap="xs">
      <TextInput type="date" label="Día (opcional)" max={today} value={value.day ?? ""}
        onChange={(e) => onChange({ ...value, day: e.currentTarget.value || null })} />
      <div>
        <Text size="sm" fw={500} mb={4}>Nota (opcional)</Text>
        <Group gap="sm" data-no-swipe>
          <Rating count={10} size="sm" color="accent" value={value.rating ?? 0} aria-label="Nota del 1 al 10"
            onChange={(n) => onChange({ ...value, rating: n === value.rating ? null : n })} />
          <Text size="sm" c="dimmed">{value.rating ? `${value.rating}/10` : "Sin nota"}</Text>
        </Group>
      </div>
      <TagsInput label="Con quién (opcional)" data={names} limit={8} value={value.who} acceptValueOnBlur splitChars={[","]} enterKeyHint="enter"
        placeholder={value.who.length ? undefined : "Elige o escribe un nombre"} onChange={(who) => onChange({ ...value, who })} />
      <Textarea label="Comentario (opcional)" autosize minRows={2} maxLength={4000} value={value.comment}
        onChange={(e) => onChange({ ...value, comment: e.currentTarget.value })} />
    </Stack>
  );
}
