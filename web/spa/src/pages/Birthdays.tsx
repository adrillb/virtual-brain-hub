// Cumpleaños y santos: un tipo de aviso aparte, en un desplegable de ToDos › Avisos. Datos de todos-svc.

import {
  ActionIcon, Badge, Box, Button, Card, Checkbox, Collapse, Group, Loader, Modal, NativeSelect, Stack, Text, TextInput,
  UnstyledButton,
} from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import {
  IconBell, IconCake, IconChevronDown, IconChevronRight, IconDownload, IconGift, IconLink, IconPlus, IconSearch, IconTrash,
} from "@tabler/icons-react";
import { type FormEvent, type KeyboardEvent, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { LoadState } from "../components";
import { askDelete } from "../dialogs";
import { fold } from "../money/search";
import NoteInput, { cleanUrl, LinkedText, mdLink, type NoteHandle } from "../NoteInput";
import { useApi } from "../useApi";

type Kind = "birthday" | "saint";
type Margin = "3d" | "1w" | "2w" | "1m";

interface PersonDate {
  id: number;
  kind: Kind;
  day: string; // MM-DD
  next: string; // YYYY-MM-DD
  days_left: number;
  turns: number | null; // los que cumple en `next`
  greeted: boolean;
}

interface Idea {
  id?: number;
  title: string; // puede llevar enlaces, como las notas
  done: boolean;
}

export interface Person {
  id: number;
  name: string;
  birth_year: number | null;
  age: number | null; // la de hoy
  margin: Margin | null;
  dates: PersonDate[];
  ideas: Idea[];
  note: string;
}

interface PeopleData {
  today: string;
  margins: Record<Margin, string>;
  people: Person[];
  imported: string[];
}

export const usePeople = () => useApi<PeopleData>("/api/todos/people");
export const kindIcon = (kind: Kind) => (kind === "saint" ? "⛪" : "🎂");
// "Lucía cumple 30", "Cumpleaños de Lucía", "Santo de Lucía"
export const celebration = (name: string, d: PersonDate) =>
  d.kind === "saint" ? `Santo de ${name}` : d.turns ? `${name} cumple ${d.turns}` : `Cumpleaños de ${name}`;

const MONTHS = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre",
  "Noviembre", "Diciembre"];
const asDate = (iso: string) => new Date(`${iso}T00:00`);
const longDay = new Intl.DateTimeFormat("es-ES", { weekday: "long", day: "numeric", month: "long" });
const rowDay = new Intl.DateTimeFormat("es-ES", { weekday: "short", day: "numeric" });
const cap = (s: string) => s[0].toUpperCase() + s.slice(1);
const leftText = (n: number) => (n === 0 ? "hoy" : n === 1 ? "mañana" : `${n} días`);

interface Entry {
  person: Person;
  date: PersonDate;
}

export default function BirthdaysCard() {
  const { data, error, loading, reload } = usePeople();
  const [opened, { toggle }] = useDisclosure(false);
  const [adding, setAdding] = useState(false);
  const [importing, setImporting] = useState(false);
  const [editing, setEditing] = useState<Person | null>(null);
  const [query, setQuery] = useState("");
  const [wholeYear, setWholeYear] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const entries = useMemo<Entry[]>(() => (data?.people ?? [])
    .flatMap((person) => person.dates.map((date) => ({ person, date })))
    .sort((a, b) => a.date.days_left - b.date.days_left), [data]);
  const found = entries.filter((e) => fold(e.person.name).includes(fold(query.trim())));
  // Por meses desde hoy. Los que caen en el mes actual pero ya han pasado salen al final, con su año.
  const months: { key: string; label: string; items: Entry[] }[] = [];
  for (const e of found) {
    const key = e.date.next.slice(0, 7);
    if (months[months.length - 1]?.key !== key) {
      const again = key.slice(5) === data!.today.slice(5, 7) && key.slice(0, 4) !== data!.today.slice(0, 4);
      months.push({ key, label: MONTHS[Number(key.slice(5)) - 1] + (again ? ` ${key.slice(0, 4)}` : ""), items: [] });
    }
    months[months.length - 1].items.push(e);
  }
  const shown = wholeYear || query.trim() ? months : months.slice(0, 3);
  const next = entries.filter((e) => e.date.next === entries[0]?.date.next);

  const save = async (body: object): Promise<string | null> => {
    try {
      await api.post("/api/todos/people", body);
      setNotice(null);
      await reload();
      return null;
    } catch (e) {
      return e instanceof Error ? e.message : String(e);
    }
  };

  return (
    <Card withBorder padding={0}>
      <UnstyledButton onClick={toggle} p="sm" aria-expanded={opened}>
        <Group gap="sm" wrap="nowrap">
          <IconCake size={20} color="var(--mantine-color-accent-6)" style={{ flex: "none" }} />
          <div style={{ flex: 1, minWidth: 0 }}>
            <Text size="sm" fw={600}>Cumpleaños y santos{entries.length ? ` · ${entries.length}` : ""}</Text>
            <Text size="xs" c="dimmed" truncate>
              {!data ? (error ? "No se han podido cargar" : "…") : !next.length ? "Aún no hay ninguno"
                : `${next.length > 1 ? "Los próximos" : "El próximo"}: ${next.map((e) => e.person.name).join(", ")}, ${
                  next[0].date.days_left < 2 ? leftText(next[0].date.days_left) : `en ${leftText(next[0].date.days_left)}`}`}
            </Text>
          </div>
          {opened ? <IconChevronDown size={18} /> : <IconChevronRight size={18} />}
        </Group>
      </UnstyledButton>
      <Collapse expanded={opened}>
        <Stack gap="sm" p="sm" pt={0}>
          <LoadState loading={loading} error={error} hasData={!!data} />
          {next.length > 0 && !query.trim() && (
            <Box p="sm" style={{ borderRadius: "var(--mantine-radius-md)", background: "var(--mantine-color-accent-light)" }}>
              {next.map((e) => (
                <UnstyledButton key={e.date.id} display="block" w="100%" onClick={() => setEditing(e.person)}>
                  <Text fw={700} style={{ overflowWrap: "anywhere" }}>{kindIcon(e.date.kind)} {celebration(e.person.name, e.date)}</Text>
                </UnstyledButton>
              ))}
              <Text size="sm" c="dimmed">{cap(longDay.format(asDate(next[0].date.next)))} · {
                next[0].date.days_left < 2 ? leftText(next[0].date.days_left) : `faltan ${leftText(next[0].date.days_left)}`}</Text>
            </Box>
          )}
          <Group gap="xs" wrap="nowrap">
            <TextInput style={{ flex: 1 }} size="sm" leftSection={<IconSearch size={16} />} placeholder="Buscar por nombre"
              aria-label="Buscar en cumpleaños y santos" value={query} onChange={(e) => setQuery(e.currentTarget.value)} />
            {!adding && (
              <Button size="sm" color="accent" leftSection={<IconPlus size={16} />} onClick={() => setAdding(true)}>Añadir</Button>
            )}
          </Group>
          {data && (
            <Collapse expanded={adding}>
              {adding && (
                <Card withBorder>
                  <PersonForm margins={data.margins} onCancel={() => setAdding(false)}
                    onSave={async (body) => {
                      const problem = await save(body);
                      if (!problem) setAdding(false);
                      return problem;
                    }} />
                </Card>
              )}
            </Collapse>
          )}
          {notice && <Text size="sm">{notice}</Text>}
          {query.trim() && !found.length && <Text size="sm" c="dimmed" ta="center">Nadie con ese nombre.</Text>}
          {shown.map((m) => (
            <div key={m.key}>
              <Text size="xs" fw={600} c="dimmed" mb={2}>{m.label}</Text>
              {m.items.map((e) => <DateRow key={e.date.id} entry={e} onOpen={() => setEditing(e.person)} />)}
            </div>
          ))}
          <Group justify="space-between" gap="xs">
            {!query.trim() && months.length > 3 ? (
              <Button variant="subtle" color="gray" size="compact-sm" onClick={() => setWholeYear(!wholeYear)}
                leftSection={wholeYear ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}>
                {wholeYear ? "Ver solo los próximos" : "Ver el año entero"}
              </Button>
            ) : <span />}
            {!importing && (
              <Button variant="subtle" color="gray" size="compact-sm" leftSection={<IconDownload size={14} />}
                onClick={() => {
                  setNotice(null);
                  setImporting(true);
                }}>Traer de MeisterTask</Button>
            )}
          </Group>
          {importing && data && (
            <ImportPanel data={data} onClose={() => setImporting(false)}
              onDone={(text) => {
                setImporting(false);
                setNotice(text);
                reload();
              }} />
          )}
        </Stack>
      </Collapse>

      <Modal opened={!!editing} onClose={() => setEditing(null)} title={editing?.name} centered>
        {editing && data && (
          <PersonForm key={editing.id} person={editing} margins={data.margins} onCancel={() => setEditing(null)}
            onSave={async (body) => {
              const problem = await save(body);
              if (!problem) setEditing(null);
              return problem;
            }}
            onDelete={async () => {
              if (!(await askDelete(`¿Borrar a ${editing.name}?`, "Se quitan sus fechas, sus avisos, sus ideas de regalo y sus notas."))) return null;
              try {
                await api.post("/api/todos/people/delete", { id: editing.id });
              } catch (e) {
                return e instanceof Error ? e.message : String(e);
              }
              setEditing(null);
              reload();
              return null;
            }} />
        )}
      </Modal>
    </Card>
  );
}

function DateRow({ entry: { person, date }, onOpen }: { entry: Entry; onOpen: () => void }) {
  return (
    <UnstyledButton onClick={onOpen} w="100%" py={6} style={{ borderBottom: "1px solid var(--mantine-color-default-border)" }}>
      <Group gap="xs" wrap="nowrap">
        <Text size="sm" style={{ flex: "none" }}>{kindIcon(date.kind)}</Text>
        <div style={{ flex: 1, minWidth: 0 }}>
          <Text size="sm" fw={500} style={{ overflowWrap: "anywhere" }}>{person.name}</Text>
          <Text size="xs" c="dimmed">{cap(rowDay.format(asDate(date.next)))}{
            date.kind === "saint" ? ", santo" : date.turns ? `, cumple ${date.turns}` : ""}{date.greeted ? ", ya felicitado" : ""}</Text>
        </div>
        {person.ideas.some((i) => !i.done) && <IconGift size={15} color="var(--mantine-color-dimmed)" aria-label="Tiene ideas de regalo" />}
        {person.margin && <IconBell size={15} color="var(--mantine-color-dimmed)" aria-label="Con aviso con margen" />}
        <Badge variant="light" color={date.days_left <= 7 ? "accent" : "gray"} style={{ textTransform: "none", flex: "none" }}>
          {leftText(date.days_left)}
        </Badge>
      </Group>
    </UnstyledButton>
  );
}

// --- Ficha ------------------------------------------------------------------------------------

interface DayMonth {
  d: string;
  m: string; // "01".."12"
}
const NO_DAY: DayMonth = { d: "", m: "" };
const splitDay = (day?: string): DayMonth => (day ? { m: day.slice(0, 2), d: day.slice(3) } : NO_DAY);
const isEmpty = (v: DayMonth) => !v.d && !v.m;
// 'MM-DD', o null si está incompleto o no existe (30 de febrero). 2024 es bisiesto.
function dayOf(v: DayMonth): string | null {
  if (!v.d || !v.m) return null;
  return Number(v.d) <= new Date(2024, Number(v.m), 0).getDate() ? `${v.m}-${v.d}` : null;
}

function DayMonthInput({ label, value, onChange }: { label: string; value: DayMonth; onChange: (v: DayMonth) => void }) {
  return (
    <div>
      <Text size="sm" fw={500} mb={4}>{label}</Text>
      <Group gap="xs" wrap="nowrap">
        <NativeSelect w={84} aria-label={`${label}: día`} value={value.d} onChange={(e) => onChange({ ...value, d: e.currentTarget.value })}
          data={[{ value: "", label: "Día" }, ...Array.from({ length: 31 }, (_, i) => ({ value: String(i + 1).padStart(2, "0"), label: String(i + 1) }))]} />
        <NativeSelect style={{ flex: 1 }} aria-label={`${label}: mes`} value={value.m} onChange={(e) => onChange({ ...value, m: e.currentTarget.value })}
          data={[{ value: "", label: "Mes" }, ...MONTHS.map((m, i) => ({ value: String(i + 1).padStart(2, "0"), label: m }))]} />
      </Group>
      {value.d && value.m && !dayOf(value) && <Text size="xs" c="red" mt={4}>Ese día no existe.</Text>}
    </div>
  );
}

// ¿Ha llegado ya este año el día del cumpleaños? El 29 de febrero cuenta como 28 si no es bisiesto.
function hadBirthday(day: string): boolean {
  const now = new Date();
  const month = Number(day.slice(0, 2));
  const d = Math.min(Number(day.slice(3)), new Date(now.getFullYear(), month, 0).getDate());
  return new Date(now.getFullYear(), month - 1, d) <= now;
}

function PersonForm({ person, margins, onSave, onCancel, onDelete }: {
  person?: Person;
  margins: Record<Margin, string>;
  onSave: (body: object) => Promise<string | null>; // devuelve el problema, si lo hay
  onCancel: () => void;
  onDelete?: () => Promise<string | null>;
}) {
  const dayFor = (kind: Kind) => splitDay(person?.dates.find((d) => d.kind === kind)?.day);
  const [name, setName] = useState(person?.name ?? "");
  const [birthday, setBirthday] = useState(dayFor("birthday"));
  const [saint, setSaint] = useState(dayFor("saint"));
  // Manda lo último que se escribe, la edad o el año; lo otro se calcula.
  const [born, setBorn] = useState<{ by: "age" | "year"; text: string }>({ by: "year", text: person?.birth_year ? String(person.birth_year) : "" });
  const [margin, setMargin] = useState<string>(person?.margin ?? "");
  const [ideas, setIdeas] = useState<Idea[]>(person?.ideas ?? []);
  const [draft, setDraft] = useState<Draft>(NO_DRAFT);
  const [note, setNote] = useState(person?.note ?? "");
  const noteRef = useRef<NoteHandle>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const bday = dayOf(birthday);
  const thisYear = new Date().getFullYear();
  const flip = (n: number) => thisYear - n - (bday && hadBirthday(bday) ? 0 : 1); // edad <-> año, la misma cuenta
  const typed = born.text.trim() === "" ? null : Number(born.text);
  const year = typed === null || !bday ? null : born.by === "year" ? typed : flip(typed);
  const yearOk = year !== null && Number.isInteger(year) && year > thisYear - 130 && year <= thisYear;
  const age = yearOk ? Math.max(flip(year), 0) : null;
  const badYear = !!bday && typed !== null && !yearOk && (born.by === "age" || born.text.length >= 4);

  const daysOk = (isEmpty(birthday) || !!bday) && (isEmpty(saint) || !!dayOf(saint)) && !(isEmpty(birthday) && isEmpty(saint));
  const valid = name.trim() !== "" && daysOk && (typed === null || !bday || yearOk);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!valid) return;
    setBusy(true);
    const pending = draftIdea(draft); // la idea a medio escribir también se guarda
    setProblem(await onSave({
      ...(person ? { id: person.id } : {}), name: name.trim(), birthday: bday, saint: dayOf(saint), birth_year: year,
      margin: margin || null, ideas: pending ? [...ideas, pending] : ideas,
      note: noteRef.current?.final() ?? note,
    }));
    setBusy(false);
  };
  const digits = (text: string, max: number) => text.replace(/\D/g, "").slice(0, max);

  return (
    <form onSubmit={submit}>
      <Stack gap="sm">
        <TextInput label="Nombre" value={name} maxLength={100} onChange={(e) => setName(e.currentTarget.value)} />
        <DayMonthInput label="🎂 Cumpleaños" value={birthday} onChange={setBirthday} />
        <Group grow gap="sm" align="flex-start">
          <TextInput label="Edad" inputMode="numeric" disabled={!bday} placeholder="Opcional"
            value={born.by === "age" ? born.text : age ?? ""}
            onChange={(e) => setBorn({ by: "age", text: digits(e.currentTarget.value, 3) })} />
          <TextInput label="Año de nacimiento" inputMode="numeric" disabled={!bday} placeholder="Opcional"
            value={born.by === "year" ? born.text : yearOk ? year : ""}
            onChange={(e) => setBorn({ by: "year", text: digits(e.currentTarget.value, 4) })} />
        </Group>
        <Text size="xs" c={badYear ? "red" : "dimmed"} mt={-6}>
          {badYear ? "Esa edad o ese año no parecen correctos." : bday ? "Rellena una de las dos; la otra se calcula sola."
            : "Pon primero el día del cumpleaños."}
        </Text>
        <DayMonthInput label="⛪ Santo (opcional)" value={saint} onChange={setSaint} />
        <NativeSelect label="Avisar también antes" value={margin} onChange={(e) => setMargin(e.currentTarget.value)}
          description="El mismo día te llega siempre, a las 00:00."
          data={[{ value: "", label: "No" }, ...Object.entries(margins).map(([value, label]) => ({ value, label }))]} />
        <IdeasEditor ideas={ideas} onChange={setIdeas} draft={draft} onDraft={setDraft} />
        <NoteInput ref={noteRef} label="Notas" minRows={2} value={note} onChange={setNote} />
        {problem && <Text size="sm" c="red">{problem}</Text>}
        <Group justify="space-between">
          {onDelete ? (
            <Button variant="subtle" color="red" leftSection={<IconTrash size={16} />} px="xs"
              onClick={async () => setProblem(await onDelete())}>Borrar</Button>
          ) : <span />}
          <Group gap="sm">
            <Button variant="default" onClick={onCancel}>Cancelar</Button>
            <Button type="submit" color="accent" loading={busy} disabled={!valid}>Guardar</Button>
          </Group>
        </Group>
      </Stack>
    </form>
  );
}

interface Draft {
  text: string;
  url: string | null; // null = sin campo de enlace
}
const NO_DRAFT: Draft = { text: "", url: null };
function draftIdea(d: Draft): Idea | null {
  const url = d.url ? cleanUrl(d.url) : null;
  const title = url ? mdLink(d.text, url) : d.text.trim();
  return title ? { title, done: false } : null;
}

function IdeasEditor({ ideas, onChange, draft, onDraft }: {
  ideas: Idea[];
  onChange: (ideas: Idea[]) => void;
  draft: Draft;
  onDraft: (d: Draft) => void;
}) {
  const badUrl = !!draft.url?.trim() && !cleanUrl(draft.url);
  const add = () => {
    const idea = draftIdea(draft);
    if (!idea || badUrl) return;
    onChange([...ideas, idea]);
    onDraft(NO_DRAFT);
  };
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    add();
  };
  return (
    <div>
      <Text size="sm" fw={500} mb={4}>Ideas de regalo</Text>
      <Stack gap={6}>
        {ideas.map((it, i) => (
          <Group key={it.id ?? `n${i}`} gap={8} wrap="nowrap">
            <Checkbox size="xs" color="accent" checked={it.done} aria-label="Hecho"
              onChange={(e) => onChange(ideas.map((x, j) => (j === i ? { ...x, done: e.currentTarget.checked } : x)))} />
            <Text size="sm" td={it.done ? "line-through" : undefined} c={it.done ? "dimmed" : undefined}
              style={{ flex: 1, minWidth: 0, overflowWrap: "anywhere" }}><LinkedText>{it.title}</LinkedText></Text>
            <ActionIcon size="sm" variant="subtle" color="gray" aria-label="Quitar idea"
              onClick={() => onChange(ideas.filter((_, j) => j !== i))}><IconTrash size={14} /></ActionIcon>
          </Group>
        ))}
        <Group gap="xs" wrap="nowrap">
          <TextInput size="sm" style={{ flex: 1 }} placeholder="Escribe una idea" aria-label="Nueva idea de regalo" value={draft.text}
            enterKeyHint="enter" onKeyDown={onKeyDown} onChange={(e) => onDraft({ ...draft, text: e.currentTarget.value })} />
          <ActionIcon size="lg" variant={draft.url !== null ? "light" : "subtle"} color={draft.url !== null ? "accent" : "gray"}
            aria-label="Añadir un enlace a la idea" onClick={() => onDraft({ ...draft, url: draft.url === null ? "" : null })}>
            <IconLink size={18} />
          </ActionIcon>
          <ActionIcon size="lg" variant="light" color="accent" aria-label="Añadir idea" onClick={add}><IconPlus size={18} /></ActionIcon>
        </Group>
        {draft.url !== null && (
          <TextInput size="sm" placeholder="https://…" aria-label="Dirección del enlace" inputMode="url" autoCapitalize="none" autoCorrect="off"
            value={draft.url} onKeyDown={onKeyDown} onChange={(e) => onDraft({ ...draft, url: e.currentTarget.value })}
            error={badUrl ? "Esa dirección no parece válida." : undefined} />
        )}
      </Stack>
    </div>
  );
}

// --- Importación desde MeisterTask --------------------------------------------------------------

interface MtTask {
  id: number;
  name: string;
  section_name: string;
  due_local_date: string | null;
}
interface Proposal {
  ref: string;
  name: string;
  day: string; // MM-DD
  kind: Kind | "both";
  check: boolean; // conviene mirarlo: lleva ⛪
  on: boolean;
}

const dayLabel = (day: string) => `${Number(day.slice(3))} ${MONTHS[Number(day.slice(0, 2)) - 1].slice(0, 3).toLowerCase()}`;

function ImportPanel({ data, onClose, onDone }: { data: PeopleData; onClose: () => void; onDone: (text: string) => void }) {
  const tasks = useApi<{ tasks: MtTask[] }>("/api/tasks/search-index?include_done=false&refresh=true");
  const [edits, setEdits] = useState<Record<string, Partial<Proposal>>>({});
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const { proposals, undated } = useMemo(() => {
    const all = (tasks.data?.tasks ?? []).filter((t) => /birthday|cumple/i.test(t.section_name));
    const done = new Set(data.imported);
    const known = new Set(data.people.flatMap((p) => p.dates.map((d) => `${fold(p.name)}|${d.kind}|${d.day}`)));
    const list: Proposal[] = [];
    let undated = 0;
    for (const t of all) {
      const ref = `meistertask:${t.id}`;
      const saint = t.name.includes("⛪");
      const name = t.name.replace(/[\p{Extended_Pictographic}\u200d\ufe0f]/gu, " ").replace(/\s+/g, " ").trim();
      if (!t.due_local_date) {
        undated++;
        continue;
      }
      const day = t.due_local_date.slice(5);
      const kind: Kind = saint ? "saint" : "birthday";
      if (done.has(ref) || known.has(`${fold(name)}|${kind}|${day}`)) continue;
      list.push({ ref, name, day, kind, check: saint, on: true });
    }
    return { proposals: list.sort((a, b) => Number(b.check) - Number(a.check) || a.day.localeCompare(b.day)), undated };
  }, [tasks.data, data]);
  const rows = proposals.map((p) => ({ ...p, ...edits[p.ref] }));
  const chosen = rows.filter((r) => r.on);
  const edit = (ref: string, change: Partial<Proposal>) => setEdits((all) => ({ ...all, [ref]: { ...all[ref], ...change } }));

  const submit = async () => {
    setBusy(true);
    try {
      const r = await api.post<{ added: number; skipped: number }>("/api/todos/people/import", {
        people: chosen.map((c) => ({ ref: c.ref, name: c.name, day: c.day, kinds: c.kind === "both" ? ["birthday", "saint"] : [c.kind] })),
      });
      onDone(`Se han añadido ${r.added}.${r.skipped ? ` ${r.skipped} ya estaban.` : ""} En MeisterTask no ha cambiado nada.`);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  };

  return (
    <Card withBorder>
      <Stack gap="sm">
        <Text fw={600}>Traer de MeisterTask</Text>
        {tasks.error ? <Text size="sm" c="red">{tasks.error}</Text> : !tasks.data ? <Loader size="sm" /> : !rows.length ? (
          <Text size="sm" c="dimmed">No queda ninguno por traer.</Text>
        ) : (
          <>
            <Text size="sm" c="dimmed">Revisa los nombres y desmarca los que no quieras. En MeisterTask no se cambia nada.</Text>
            {rows.map((r) => (
              <Group key={r.ref} gap="xs" wrap="nowrap">
                <Checkbox color="accent" checked={r.on} aria-label={`Traer a ${r.name}`} onChange={(e) => edit(r.ref, { on: e.currentTarget.checked })} />
                <TextInput size="xs" style={{ flex: 1, minWidth: 0 }} aria-label="Nombre" maxLength={100} value={r.name}
                  error={r.on && !r.name.trim()} onChange={(e) => edit(r.ref, { name: e.currentTarget.value })} />
                <Text size="xs" w={44} ta="right" style={{ flex: "none" }}>{dayLabel(r.day)}</Text>
                <NativeSelect size="xs" w={r.check ? 96 : 68} aria-label="Tipo" value={r.kind}
                  onChange={(e) => edit(r.ref, { kind: e.currentTarget.value as Proposal["kind"] })}
                  data={[{ value: "birthday", label: "🎂" }, { value: "saint", label: r.check ? "⛪ Santo" : "⛪" }, { value: "both", label: "🎂⛪" }]} />
              </Group>
            ))}
          </>
        )}
        {undated > 0 && <Text size="xs" c="dimmed">{undated} sin fecha en MeisterTask: no se pueden traer.</Text>}
        {problem && <Text size="sm" c="red">{problem}</Text>}
        <Group justify="flex-end" gap="sm">
          <Button variant="default" onClick={onClose}>Cerrar</Button>
          {rows.length > 0 && (
            <Button color="accent" loading={busy} disabled={!chosen.length || chosen.some((c) => !c.name.trim())} onClick={submit}>
              Añadir {chosen.length}
            </Button>
          )}
        </Group>
      </Stack>
    </Card>
  );
}
