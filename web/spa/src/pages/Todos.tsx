// ToDos (con etiqueta temporal) y Objetivos. Datos de todos-svc.

import {
  ActionIcon, Badge, Button, Card, Checkbox, Chip, Collapse, Group, Menu, Modal, NumberInput, Progress,
  SegmentedControl, Select, SimpleGrid, Stack, Switch, TagsInput, Text, Textarea, TextInput, Title, UnstyledButton,
} from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import {
  IconBell, IconCalendarEvent, IconSearch, IconChevronDown, IconChevronRight, IconDots, IconPencil, IconPlus, IconTarget, IconTrash,
  IconTrophy,
} from "@tabler/icons-react";
import { type FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { Leaving, useCompleting } from "../completing";
import { LoadState } from "../components";
import { askDelete } from "../dialogs";
import { useApi } from "../useApi";
import { useSwipe } from "../useSwipe";
import TodoSearch from "./TodoSearch";
import { type Reminder, ReminderModal, RemindersView, UrgentCheckbox, useReminders, whenText } from "./Reminders";

type Horizon = "today" | "tomorrow" | "next_3_days" | "week" | "month" | "date" | "long_term";

interface Todo {
  id: number;
  title: string;
  note: string;
  horizon: Horizon;
  due_date: string | null;
  done_at: string | null;
  tags: string[];
  overdue: boolean;
  group: Horizon | "overdue"; // dónde se muestra según lo que le queda hoy
  items: CheckItem[]; // lista de control opcional
  days_left: number | null;
}

interface CheckItem {
  id?: number;
  title: string;
  done: boolean;
}

interface TodosData {
  today: string;
  horizons: Record<Horizon, string>;
  todos: Todo[];
  tags: TagInfo[];
  done_total?: number;
}

export interface TagInfo {
  name: string;
  color: string | null;
  open: number;
  total: number;
}

// Color de cada etiqueta (Ajustes > ToDos); sin color, gris.
const tagColor = (colors: Record<string, string | null>, name: string) => colors[name.toLowerCase()] ?? "gray";

// Propuestas de etiquetas: lista teñida del color de la web y con título, para que no se confunda con el formulario.
const tagProposals = (tags: string[]) => ({
  data: tags.length ? [{ group: "Etiquetas que ya usas", items: tags }] : [],
  classNames: { dropdown: "vbh-proposals" },
  renderOption: ({ option }: { option: { value: string } }) => <Text size="sm" fw={600}>#{option.value}</Text>,
});

interface Milestone {
  id?: number;
  title: string;
  done: boolean;
}

interface Goal {
  id: number;
  title: string;
  note: string;
  target_date: string | null;
  progress: number | null;
  progress_value: number | null;
  done_at: string | null;
  milestones: Milestone[];
}

const HORIZONS: { value: Horizon; label: string }[] = [
  { value: "today", label: "Hoy" },
  { value: "tomorrow", label: "Mañana" },
  { value: "next_3_days", label: "Próximos 3 días" },
  { value: "week", label: "Esta semana" },
  { value: "month", label: "Este mes" },
  { value: "date", label: "Fecha concreta" },
  { value: "long_term", label: "Largo plazo" },
];
// Secciones de la lista: "Fecha concreta" no es una sección; esos ToDos bajan de sección según se acerca su día.
const SECTIONS = HORIZONS.filter((h) => h.value !== "date");

const pad2 = (n: number) => String(n).padStart(2, "0");
const isoDay = (d: Date) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
const tomorrowIso = () => {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  return isoDay(d);
};

// Día y hora del aviso (opcional) para la etiqueta "Fecha concreta".
function DateFields({ day, time, urgent, onDay, onTime, onUrgent, timeHint }: {
  day: string;
  time: string;
  urgent: boolean;
  onDay: (v: string) => void;
  onTime: (v: string) => void;
  onUrgent: (v: boolean) => void;
  timeHint?: string;
}) {
  return (
    <Stack gap="xs">
      <Group grow gap="sm" align="flex-start">
        <TextInput type="date" label="Día" value={day} min={isoDay(new Date())} onChange={(e) => onDay(e.currentTarget.value)} />
        <TextInput type="time" label="Aviso (opcional)" value={time} onChange={(e) => onTime(e.currentTarget.value)}
          description={timeHint ?? (time ? "Te llegará por Telegram a esa hora" : "Sin hora, sin aviso")} />
      </Group>
      {time && <UrgentCheckbox checked={urgent} onChange={onUrgent} />}
    </Stack>
  );
}
const LABEL = Object.fromEntries(HORIZONS.map((h) => [h.value, h.label])) as Record<Horizon, string>;

const asDate = (iso: string) => new Date(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10)));
const dayFmt = new Intl.DateTimeFormat("es-ES", { weekday: "short", day: "numeric", month: "short" });
const longFmt = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "long", year: "numeric" });

function dueText(t: Todo): string | null {
  if (t.days_left === null || t.due_date === null) return null;
  if (t.days_left < 0) return t.days_left === -1 ? "venció ayer" : `venció hace ${-t.days_left} días`;
  if (t.days_left === 0) return "hoy";
  if (t.days_left === 1) return "mañana";
  if (t.horizon === "date") return `el ${dayFmt.format(asDate(t.due_date))}`;
  return `hasta el ${dayFmt.format(asDate(t.due_date))}`;
}

type Tab = "todos" | "goals" | "reminders";
const TABS: Tab[] = ["todos", "goals", "reminders"];
const TAB_LABELS: Record<Tab, string> = { todos: "ToDos", goals: "Objetivos", reminders: "Avisos" };

export default function TodosPage() {
  const [tab, setTab] = useState<Tab>("todos");
  const [searching, { toggle: toggleSearch, close: closeSearch }] = useDisclosure(false);
  const [enterFrom, setEnterFrom] = useState<"left" | "right" | null>(null);

  const go = (next: Tab) => {
    if (next === tab) return;
    setEnterFrom(TABS.indexOf(next) > TABS.indexOf(tab) ? "right" : "left");
    setTab(next);
  };

  // Swipe horizontal para cambiar de pestaña; en la primera, hacia la derecha, abre el menú (App).
  const swipe = useSwipe((direction) => {
    const next = TABS[TABS.indexOf(tab) + (direction === "left" ? 1 : -1)];
    if (next) go(next);
    return !!next;
  });

  return (
    <Stack {...swipe} style={{ minHeight: "70vh" }}>
      <Group justify="space-between">
        <Title order={3}>{TAB_LABELS[tab]}</Title>
        <Group gap="xs">
          <SegmentedControl value={tab} onChange={(v) => go(v as Tab)}
            data={TABS.map((t) => ({ value: t, label: TAB_LABELS[t] }))} />
          <ActionIcon variant={searching ? "filled" : "light"} color="accent" size="lg" onClick={toggleSearch}
            aria-label="Buscar en ToDos, Objetivos y Avisos">
            <IconSearch size={18} />
          </ActionIcon>
        </Group>
      </Group>
      {searching && (
        <div data-no-swipe>
          <TodoSearch onOpen={(t) => {
            go(t);
            closeSearch();
          }} />
        </div>
      )}
      <Stack key={tab} className={enterFrom ? `vbh-in-from-${enterFrom}` : undefined}>
        {tab === "todos" ? <TodosView /> : tab === "goals" ? <GoalsView /> : <RemindersView />}
      </Stack>
    </Stack>
  );
}

// ---------------------------------------------------------------------------------------
// ToDos
// ---------------------------------------------------------------------------------------

function TodosView() {
  const { data, error, loading, reload } = useApi<TodosData>("/api/todos/todos?done_days=0");
  const settings = useApi<{ settings: { default_horizon: Horizon } }>("/api/todos/settings");
  const [doneVersion, setDoneVersion] = useState(0);
  const [tag, setTag] = useState<string | null>(null);
  const [editing, setEditing] = useState<Todo | null>(null);
  const [reminding, setReminding] = useState<Todo | null>(null);
  const reminders = useReminders();
  // Próximo aviso de cada ToDo (los avisos ya vienen ordenados por fecha).
  const nextReminder = useMemo(() => {
    const map = new Map<number, Reminder>();
    for (const r of reminders.data?.reminders ?? []) if (r.active && r.todo_id && !map.has(r.todo_id)) map.set(r.todo_id, r);
    return map;
  }, [reminders.data]);
  const [actionError, setActionError] = useState<string | null>(null);

  const run = async (fn: () => Promise<unknown>): Promise<boolean> => {
    let ok = true;
    try {
      await fn();
      setActionError(null);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
      ok = false;
    }
    reload();
    setDoneVersion((v) => v + 1);
    reminders.reload(); // por si se ha creado o movido un aviso
    return ok;
  };
  const { leaving, complete } = useCompleting({
    openIds: data ? data.todos.filter((t) => !t.done_at).map((t) => t.id) : null,
    save: (id) => api.post("/api/todos/todos/done", { id, done: true }).then(() => setActionError(null)),
    onSettled: () => {
      reload();
      setDoneVersion((v) => v + 1);
      reminders.reload();
    },
    onError: setActionError,
  });
  // Total de hechos, o los de la etiqueta por la que se filtra.
  const doneTotal = tag
    ? data?.tags.filter((t) => t.name.toLowerCase() === tag.toLowerCase()).reduce((n, t) => n + t.total - t.open, 0)
    : data?.done_total;

  const todos = useMemo(
    () => (data?.todos ?? []).filter((t) => !tag || t.tags.some((g) => g.toLowerCase() === tag.toLowerCase())),
    [data, tag],
  );
  const open = todos.filter((t) => !t.done_at);
  const colors = useMemo(
    () => Object.fromEntries((data?.tags ?? []).map((t) => [t.name.toLowerCase(), t.color])), [data]);
  const sections = [
    { key: "overdue", label: "Atrasados", color: "red", items: open.filter((t) => t.group === "overdue") },
    ...SECTIONS.map((h) => ({ key: h.value, label: h.label, color: undefined,
      items: open.filter((t) => t.group === h.value) })),
  ];
  const tagNames = (data?.tags ?? []).map((t) => t.name);

  return (
    <>
      <QuickAdd tags={tagNames} defaultHorizon={settings.data?.settings.default_horizon ?? "today"}
        onAdd={(body) => run(() => api.post("/api/todos/todos", body))} />
      {actionError && <Text c="red" size="sm">{actionError}</Text>}
      <LoadState loading={loading} error={error} hasData={!!data} />

      {tagNames.length > 0 && (
        <Chip.Group multiple={false} value={tag ?? ""} onChange={(v) => setTag(v || null)}>
          <Group gap={6}>
            <Chip value="" size="xs" variant="light">Todas</Chip>
            {data!.tags.map((t) => (
              <Chip key={t.name} value={t.name} size="xs" variant="light" color={t.color ?? undefined}>
                #{t.name}{t.open ? ` · ${t.open}` : ""}
              </Chip>
            ))}
          </Group>
        </Chip.Group>
      )}

      {data && open.length === 0 && (
        <Text c="dimmed" ta="center" py="lg">{tag ? `Nada pendiente con #${tag}.` : "Nada pendiente. 🎉"}</Text>
      )}

      {sections.filter((s) => s.items.length).map((s) => (
        <Leaving key={s.key} leaving={s.items.every((t) => leaving.has(t.id))}>
        <Card withBorder padding="sm" style={s.color ? { borderColor: "var(--mantine-color-red-6)" } : undefined}>
          <Group gap={8} mb={6}>
            <Text fw={700} c={s.color}>{s.label}</Text>
            <Badge size="sm" variant="light" color={s.color ?? "gray"}>{s.items.filter((t) => !leaving.has(t.id)).length}</Badge>
          </Group>
          <Stack gap={2}>
            {s.items.map((t) => (
              <Leaving key={t.id} leaving={leaving.has(t.id)}>
              <TodoRow todo={t} completing={leaving.has(t.id)} onTag={setTag} colors={colors}
                onDone={() => complete(t.id)}
                onMove={(h) => run(() => api.post("/api/todos/todos", { id: t.id, horizon: h }))}
                onItems={(items) => run(() => api.post("/api/todos/todos", { id: t.id, items }))}
                reminder={nextReminder.get(t.id)}
                onRemind={() => setReminding(t)}
                onEdit={() => setEditing(t)}
                onDelete={async () => await askDelete("¿Borrar este ToDo?", `«${t.title}»`) && run(() => api.post("/api/todos/todos/delete", { id: t.id }))} />
              </Leaving>
            ))}
          </Stack>
        </Card>
        </Leaving>
      ))}

      <DoneList total={doneTotal === undefined ? undefined : doneTotal + todos.filter((t) => !t.done_at && leaving.has(t.id)).length} tag={tag} colors={colors} version={doneVersion} onTag={setTag}
        onDone={(id, v) => run(() => api.post("/api/todos/todos/done", { id, done: v }))}
        onDelete={(id) => run(() => api.post("/api/todos/todos/delete", { id }))} />

      <ReminderModal opened={!!reminding} title="Programar aviso" onClose={() => setReminding(null)}
        onSaved={reminders.reload} fixedTodo={reminding ? { id: reminding.id, title: reminding.title } : undefined} />
      <TodoEditor todo={editing} tags={tagNames} reminder={editing ? nextReminder.get(editing.id) : undefined}
        onClose={() => setEditing(null)}
        onSave={(body) => run(() => api.post("/api/todos/todos", body)).then(() => setEditing(null))} />
    </>
  );
}

// Hechos: todos, sin límite de días. Plegados; al abrirlos se cargan de 50 en 50 y se agrupan por mes.
const MONTH_FMT = new Intl.DateTimeFormat("es-ES", { month: "long", year: "numeric" });

function DoneList({ total, tag, colors, version, onTag, onDone, onDelete }: {
  total: number | undefined;
  tag: string | null;
  colors: Record<string, string | null>;
  version: number;
  onTag: (tag: string) => void;
  onDone: (id: number, done: boolean) => void;
  onDelete: (id: number) => void;
}) {
  const [opened, { toggle }] = useDisclosure(false);
  const [pages, setPages] = useState<Todo[][]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async (before: string, replace: boolean) => {
    setBusy(true);
    try {
      const r = await api.get<{ todos: Todo[]; next_before: string | null }>(
        `/api/todos/todos/done?limit=50&before=${encodeURIComponent(before)}`);
      setPages((p) => (replace ? [r.todos] : [...p, r.todos]));
      setNext(r.next_before);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
    setBusy(false);
  };
  // Al abrir y tras cada cambio (marcar, desmarcar, borrar) se vuelve a cargar la primera página.
  useEffect(() => {
    if (opened) load("", true);
  }, [opened, version]);

  const all = pages.flat().filter((t) => !tag || t.tags.some((g) => g.toLowerCase() === tag.toLowerCase()));
  const months: [string, Todo[]][] = [];
  for (const t of all) {
    const d = new Date(t.done_at!);
    const label = MONTH_FMT.format(d);
    const last = months[months.length - 1];
    if (last && last[0] === label) last[1].push(t);
    else months.push([label, [t]]);
  }

  return (
    <div>
      <Button variant="subtle" color="gray" size="compact-sm" onClick={toggle}
        leftSection={opened ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}
        rightSection={total !== undefined && <Badge size="sm" variant="light" color="gray">{total}</Badge>}>
        Hechos
      </Button>
      <Collapse expanded={opened}>
        <Stack gap="sm" mt={4}>
          {error && <Text c="red" size="sm">{error}</Text>}
          {opened && !busy && all.length === 0 && !error && (
            <Text size="sm" c="dimmed">{tag ? `Ningún hecho con #${tag}.` : "Aún no hay ToDos hechos."}</Text>
          )}
          {months.map(([label, items]) => (
            <div key={label}>
              <Text size="xs" fw={700} c="dimmed" tt="capitalize" mb={2}>{label} · {items.length}</Text>
              <Stack gap={2}>
                {items.map((t) => (
                  <TodoRow key={t.id} todo={t} onTag={onTag} colors={colors}
                    onDone={(v) => onDone(t.id, v)} onDelete={() => onDelete(t.id)} />
                ))}
              </Stack>
            </div>
          ))}
          {next && (
            <Button variant="light" color="gray" size="xs" loading={busy} onClick={() => load(next, false)}>
              Cargar más
            </Button>
          )}
        </Stack>
      </Collapse>
    </div>
  );
}

function QuickAdd({ tags, defaultHorizon, onAdd }: {
  tags: string[];
  defaultHorizon: Horizon;
  onAdd: (body: object) => Promise<boolean>;
}) {
  // Primero solo el botón; al pulsarlo se despliega el formulario, empezando por el título.
  const [opened, setOpened] = useState(false);
  const [title, setTitle] = useState("");
  const [horizon, setHorizon] = useState<Horizon>(defaultHorizon);
  const [chosen, setChosen] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const [items, setItems] = useState<CheckItem[]>([]);
  const [day, setDay] = useState(tomorrowIso());
  const [time, setTime] = useState("");
  const [urgent, setUrgent] = useState(false);
  const [busy, setBusy] = useState(false);
  const titleRef = useRef<HTMLInputElement>(null);
  // Los ajustes llegan después de montar: si aún no se ha tocado, el plazo pasa al de Ajustes.
  useEffect(() => {
    if (!title) setHorizon(defaultHorizon);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [defaultHorizon]);

  const reset = () => {
    setTitle("");
    setHorizon(defaultHorizon);
    setChosen([]);
    setNote("");
    setItems([]);
    setDay(tomorrowIso());
    setTime("");
    setUrgent(false);
  };
  const close = () => {
    setOpened(false);
    reset();
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    setBusy(true);
    const ok = await onAdd({ title, horizon, tags: chosen, note, items,
      ...(horizon === "date" ? { due_date: day, ...(time ? { remind_time: time, remind_urgent: urgent } : {}) } : {}) });
    setBusy(false);
    if (ok) close(); // si falla, el formulario se queda con lo escrito
  };

  return (
    <>
      <Group justify="space-between">
        <Text c="dimmed" size="sm">Cosas que tienes que hacer, con cuándo y etiquetas.</Text>
        {!opened && (
          <Button leftSection={<IconPlus size={16} />} color="accent" onClick={() => setOpened(true)}>Nuevo ToDo</Button>
        )}
      </Group>
      <Collapse expanded={opened} onTransitionEnd={() => opened && titleRef.current?.focus()}>
        <Card withBorder padding="md">
          <form onSubmit={submit}>
            <Stack gap="sm">
              <TextInput ref={titleRef} label="Qué hay que hacer" placeholder="Llamar al banco" value={title}
                onChange={(e) => setTitle(e.currentTarget.value)} />
              <div>
                <Text size="sm" fw={500} mb={6}>Cuándo</Text>
                <Chip.Group multiple={false} value={horizon} onChange={(v) => setHorizon(v as Horizon)}>
                  <Group gap={6}>
                    {HORIZONS.map((h) => <Chip key={h.value} value={h.value} color="accent">{h.label}</Chip>)}
                  </Group>
                </Chip.Group>
              </div>
              {horizon === "date" && (
                <DateFields day={day} time={time} urgent={urgent} onDay={setDay} onTime={setTime} onUrgent={setUrgent} />
              )}
              <TagsInput label="Etiquetas (opcional)" placeholder="Escribe y pulsa Enter" {...tagProposals(tags)} value={chosen}
                onChange={setChosen} clearable acceptValueOnBlur splitChars={[","]} />
              <ChecklistEditor items={items} onChange={setItems} />
              <Textarea label="Nota (opcional)" autosize minRows={1} value={note} onChange={(e) => setNote(e.currentTarget.value)} />
              <Group justify="flex-end">
                <Button variant="default" onClick={close}>Cerrar</Button>
                <Button type="submit" color="accent" loading={busy} disabled={!title.trim() || (horizon === "date" && !day)}>Añadir</Button>
              </Group>
            </Stack>
          </form>
        </Card>
      </Collapse>
    </>
  );
}

// Listas de control contraídas, por ToDo y en este dispositivo. Por defecto, desplegadas.
const FOLDED_KEY = "vbh-todos-folded";
const readFolded = (): number[] => {
  try {
    const ids = JSON.parse(localStorage.getItem(FOLDED_KEY) ?? "[]");
    return Array.isArray(ids) ? ids : [];
  } catch {
    return [];
  }
};

function useFolded(id: number) {
  const [folded, setFolded] = useState(() => readFolded().includes(id));
  const toggle = () => {
    const others = readFolded().filter((x) => x !== id);
    localStorage.setItem(FOLDED_KEY, JSON.stringify(folded ? others : [...others, id].slice(-200)));
    setFolded(!folded);
  };
  return [folded, toggle] as const;
}

function TodoRow({ todo: t, completing = false, onDone, onMove, onEdit, onDelete, onTag, onItems, reminder, onRemind, colors = {} }: {
  todo: Todo;
  completing?: boolean; // recién marcado: se anima y se pliega
  colors?: Record<string, string | null>;
  reminder?: Reminder;
  onRemind?: () => void;
  onDone: (done: boolean) => void;
  onItems?: (items: CheckItem[]) => void;
  onMove?: (h: Horizon) => void;
  onEdit?: () => void;
  onDelete: () => void;
  onTag: (tag: string) => void;
}) {
  const due = dueText(t);
  // La lista de control también se marca al momento; al llegar los datos nuevos manda lo guardado.
  const [draft, setDraft] = useState<CheckItem[] | null>(null);
  useEffect(() => setDraft(null), [t]);
  const items = draft ?? t.items;
  const [folded, toggleFolded] = useFolded(t.id);
  return (
    <Group gap="sm" wrap="nowrap" align="flex-start" py={6} style={{ borderBottom: "1px solid var(--mantine-color-default-border)" }}>
      <Checkbox mt={2} radius="xl" color="accent" checked={completing || !!t.done_at} classNames={{ inner: "vbh-check" }} onChange={(e) => onDone(e.currentTarget.checked)}
        aria-label={`Marcar «${t.title}»`} />
      <div style={{ flex: 1, minWidth: 0 }} onClick={onEdit} role={onEdit ? "button" : undefined}>
        <Text size="sm" fw={500} td={t.done_at ? "line-through" : undefined} c={t.done_at ? "dimmed" : undefined}
          style={{ cursor: onEdit ? "pointer" : undefined, overflowWrap: "anywhere" }}>
          <span className="vbh-strike">{t.title}</span>
        </Text>
        {t.note && <Text size="xs" c="dimmed" lineClamp={2}>{t.note}</Text>}
        {t.items.length > 0 && (
          <UnstyledButton mt={2} py={4} pr="sm" aria-expanded={!folded} aria-label={`Lista de control de «${t.title}»`}
            onClick={(e) => {
              e.stopPropagation();
              toggleFolded();
            }}>
            <Group gap={4} wrap="nowrap">
              {folded ? <IconChevronRight size={14} /> : <IconChevronDown size={14} />}
              <Text size="xs" c="dimmed">Lista · {items.filter((x) => x.done).length}/{items.length}</Text>
            </Group>
          </UnstyledButton>
        )}
        {t.items.length > 0 && <Collapse expanded={!folded}>
          <Stack gap={2} mt={2} onClick={(e) => e.stopPropagation()}>
            {items.map((it, i) => (
              <Checkbox key={it.id ?? i} size="xs" color="accent" checked={it.done} label={it.title} disabled={!onItems}
                styles={{ label: { textDecoration: it.done ? "line-through" : undefined, color: it.done ? "var(--mantine-color-dimmed)" : undefined } }}
                onChange={(e) => {
                  const next = items.map((x, j) => (j === i ? { ...x, done: e.currentTarget.checked } : x));
                  setDraft(next);
                  onItems?.(next);
                }} />
            ))}
          </Stack>
        </Collapse>}
        {(t.tags.length > 0 || reminder || (due && !t.done_at)) && (
          <Group gap={4} mt={2}>
            {due && !t.done_at && (
              <Text size="xs" c={t.overdue ? "red" : "dimmed"} fw={t.overdue ? 600 : undefined}>{due}</Text>
            )}
            {reminder && (
              <Group gap={2} wrap="nowrap">
                <IconBell size={12} color={`var(--mantine-color-${reminder.urgent ? "red" : "accent"}-6)`} />
                <Text size="xs" c={reminder.urgent ? "red.7" : "accent.7"}>
                  {reminder.waiting ? "insistiendo" : whenText(reminder.next_at)}
                </Text>
              </Group>
            )}
            {t.tags.map((g) => (
              <Badge key={g} size="xs" variant="light" color={tagColor(colors, g)} style={{ textTransform: "none", cursor: "pointer" }}
                onClick={(e) => {
                  e.stopPropagation();
                  onTag(g);
                }}>#{g}</Badge>
            ))}
          </Group>
        )}
      </div>
      <Menu position="bottom-end" withinPortal shadow="md">
        <Menu.Target>
          <ActionIcon variant="subtle" color="gray" aria-label="Opciones"><IconDots size={16} /></ActionIcon>
        </Menu.Target>
        <Menu.Dropdown>
          {onMove && (
            <>
              <Menu.Label>Mover a</Menu.Label>
              {SECTIONS.map((h) => (
                <Menu.Item key={h.value} onClick={() => onMove(h.value)} disabled={h.value === t.group && t.horizon !== "date"}>
                  {h.label}
                </Menu.Item>
              ))}
              {onEdit && <Menu.Item leftSection={<IconCalendarEvent size={14} />} onClick={onEdit}>Fecha concreta…</Menu.Item>}
              <Menu.Divider />
            </>
          )}
          {onRemind && <Menu.Item leftSection={<IconBell size={14} />} onClick={onRemind}>Programar aviso</Menu.Item>}
          {onEdit && <Menu.Item leftSection={<IconPencil size={14} />} onClick={onEdit}>Editar</Menu.Item>}
          <Menu.Item leftSection={<IconTrash size={14} />} color="red" onClick={onDelete}>Borrar</Menu.Item>
        </Menu.Dropdown>
      </Menu>
    </Group>
  );
}

// Lista de control editable: marcar, quitar y añadir (Enter). Sirve para el alta y para editar.
function ChecklistEditor({ items, onChange }: { items: CheckItem[]; onChange: (items: CheckItem[]) => void }) {
  const [text, setText] = useState("");
  const add = () => {
    if (!text.trim()) return;
    onChange([...items, { title: text.trim(), done: false }]);
    setText("");
  };
  return (
    <div>
      <Text size="sm" fw={500} mb={4}>Lista de control (opcional)</Text>
      <Stack gap={4}>
        {items.map((it, i) => (
          <Group key={it.id ?? `n${i}`} gap={6} wrap="nowrap">
            <Checkbox size="xs" color="accent" checked={it.done} style={{ flex: 1 }} label={it.title}
              onChange={(e) => onChange(items.map((x, j) => (j === i ? { ...x, done: e.currentTarget.checked } : x)))} />
            <ActionIcon size="sm" variant="subtle" color="gray" aria-label={`Quitar «${it.title}»`}
              onClick={() => onChange(items.filter((_, j) => j !== i))}>
              <IconTrash size={14} />
            </ActionIcon>
          </Group>
        ))}
        <TextInput size="sm" placeholder="Escribe un elemento y pulsa Enter" value={text}
          onChange={(e) => setText(e.currentTarget.value)} onBlur={add}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              add();
            }
          }} />
      </Stack>
    </div>
  );
}

function TodoEditor({ todo, tags, reminder, onClose, onSave }: {
  todo: Todo | null;
  tags: string[];
  reminder?: Reminder; // su aviso pendiente, para mostrar y cambiar la hora
  onClose: () => void;
  onSave: (body: object) => void;
}) {
  const [form, setForm] = useState<{
    title: string; note: string; horizon: Horizon; tags: string[]; items: CheckItem[]; day: string; time: string;
    urgent: boolean;
  } | null>(null);
  const [lastId, setLastId] = useState<number | null>(null);
  const reminderTime = reminder && reminder.repeat === "none" ? reminder.next_at?.slice(11, 16) ?? "" : "";
  if (todo && todo.id !== lastId) {
    setLastId(todo.id);
    setForm({ title: todo.title, note: todo.note, horizon: todo.horizon, tags: todo.tags, items: todo.items,
      day: todo.horizon === "date" && todo.due_date ? todo.due_date : tomorrowIso(), time: reminderTime,
      urgent: !!reminder?.urgent });
  }
  if (!todo && lastId !== null) setLastId(null);

  return (
    <Modal opened={!!todo} onClose={onClose} title="Editar ToDo" centered>
      {form && todo && (
        <Stack>
          <TextInput label="Qué hay que hacer" value={form.title} onChange={(e) => setForm({ ...form, title: e.currentTarget.value })} />
          <Select label="Cuándo" data={HORIZONS} value={form.horizon} allowDeselect={false}
            description={form.horizon !== todo.horizon && form.horizon !== "date" ? "La fecha límite se recalcula desde hoy." : undefined}
            onChange={(v) => v && setForm({ ...form, horizon: v as Horizon })} />
          {form.horizon === "date" && (
            <DateFields day={form.day} time={form.time} urgent={form.urgent} onDay={(day) => setForm({ ...form, day })}
              onTime={(time) => setForm({ ...form, time })} onUrgent={(urgent) => setForm({ ...form, urgent })}
              timeHint={reminderTime && form.time === reminderTime ? "Ya tiene aviso a esta hora" : undefined} />
          )}
          <TagsInput label="Etiquetas" {...tagProposals(tags)} value={form.tags} onChange={(v) => setForm({ ...form, tags: v })}
            clearable acceptValueOnBlur splitChars={[","]} />
          <ChecklistEditor items={form.items} onChange={(items) => setForm({ ...form, items })} />
          <Textarea label="Nota" autosize minRows={2} value={form.note} onChange={(e) => setForm({ ...form, note: e.currentTarget.value })} />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>Cancelar</Button>
            <Button disabled={!form.title.trim() || (form.horizon === "date" && !form.day)} onClick={() => onSave({
              id: todo.id, title: form.title, note: form.note, tags: form.tags, items: form.items,
              ...(form.horizon !== todo.horizon ? { horizon: form.horizon } : {}),
              ...(form.horizon === "date" ? { horizon: "date", due_date: form.day } : {}),
              ...(form.horizon === "date" && form.time && form.time !== reminderTime ? { remind_time: form.time } : {}),
              ...(form.horizon === "date" && form.time && form.urgent !== !!reminder?.urgent ? { remind_urgent: form.urgent } : {}),
            })}>Guardar</Button>
          </Group>
        </Stack>
      )}
    </Modal>
  );
}

// ---------------------------------------------------------------------------------------
// Objetivos
// ---------------------------------------------------------------------------------------

function GoalsView() {
  const { data, error, loading, reload } = useApi<{ goals: Goal[] }>("/api/todos/goals");
  const [editing, setEditing] = useState<Goal | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  // Devuelve si ha ido bien, para que el formulario de alta solo se vacíe al guardar.
  const run = async (fn: () => Promise<unknown>) => {
    let ok = true;
    try {
      await fn();
      setActionError(null);
    } catch (e) {
      ok = false;
      setActionError(e instanceof Error ? e.message : String(e));
    }
    reload();
    return ok;
  };

  const goals = data?.goals ?? [];
  const active = goals.filter((g) => !g.done_at);
  const achieved = goals.filter((g) => g.done_at);

  return (
    <>
      <NewGoal onAdd={(body) => run(() => api.post("/api/todos/goals", body))} />
      {actionError && <Text c="red" size="sm">{actionError}</Text>}
      <LoadState loading={loading} error={error} hasData={!!data} />
      {data && goals.length === 0 && <Text c="dimmed" ta="center" py="lg">Aún no hay objetivos.</Text>}

      <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
        {active.map((g) => <GoalCard key={g.id} goal={g} run={run} onEdit={() => setEditing(g)} />)}
      </SimpleGrid>

      {achieved.length > 0 && (
        <>
          <Group gap={6} mt="md"><IconTrophy size={18} /><Text fw={700}>Cumplidos</Text></Group>
          <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
            {achieved.map((g) => <GoalCard key={g.id} goal={g} run={run} onEdit={() => setEditing(g)} />)}
          </SimpleGrid>
        </>
      )}

      <GoalEditor goal={editing} onClose={() => setEditing(null)}
        onSave={(body) => run(() => api.post("/api/todos/goals", body)).then(() => setEditing(null))} />
    </>
  );
}

function NewGoal({ onAdd }: { onAdd: (body: object) => Promise<boolean> }) {
  // Como en ToDos: primero el botón y, al pulsarlo, el formulario en la propia pantalla.
  const empty = { title: "", target_date: "", note: "", manual: false, progress: 0, milestones: [] as string[] };
  const [opened, setOpened] = useState(false);
  const [form, setForm] = useState(empty);
  const [milestone, setMilestone] = useState("");
  const [busy, setBusy] = useState(false);
  const titleRef = useRef<HTMLInputElement>(null);

  const close = () => {
    setOpened(false);
    setForm(empty);
    setMilestone("");
  };
  const addMilestone = () => {
    if (!milestone.trim()) return;
    setForm({ ...form, milestones: [...form.milestones, milestone.trim()] });
    setMilestone("");
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!form.title.trim()) return;
    // Un hito escrito pero sin añadir con Enter también cuenta.
    const milestones = milestone.trim() ? [...form.milestones, milestone.trim()] : form.milestones;
    setBusy(true);
    const ok = await onAdd({
      title: form.title, note: form.note, target_date: form.target_date || null,
      progress: form.manual ? form.progress : null,
      milestones: milestones.map((title) => ({ title, done: false })),
    });
    setBusy(false);
    if (ok) close();
  };

  return (
    <>
      <Group justify="space-between">
        <Text c="dimmed" size="sm">Cosas que quieres hacer, sin obligación. Fecha, hitos y progreso son opcionales.</Text>
        {!opened && (
          <Button leftSection={<IconPlus size={16} />} color="accent" onClick={() => setOpened(true)}>Nuevo objetivo</Button>
        )}
      </Group>
      <Collapse expanded={opened} onTransitionEnd={() => opened && titleRef.current?.focus()}>
        <Card withBorder padding="md">
          <form onSubmit={submit}>
            <Stack gap="sm">
              <TextInput ref={titleRef} label="Objetivo" placeholder="Correr una media maratón" value={form.title}
                onChange={(e) => setForm({ ...form, title: e.currentTarget.value })} />
              <TextInput label="Fecha objetivo (opcional)" type="date" value={form.target_date}
                onChange={(e) => setForm({ ...form, target_date: e.currentTarget.value })} />
              <div>
                <Text size="sm" fw={500} mb={4}>Hitos (opcional)</Text>
                <Stack gap={4}>
                  {form.milestones.map((m, i) => (
                    <Group key={i} gap={6} wrap="nowrap">
                      <Text size="sm" style={{ flex: 1 }}>• {m}</Text>
                      <ActionIcon size="sm" variant="subtle" color="gray" aria-label={`Quitar «${m}»`}
                        onClick={() => setForm({ ...form, milestones: form.milestones.filter((_, j) => j !== i) })}>
                        <IconTrash size={14} />
                      </ActionIcon>
                    </Group>
                  ))}
                  <TextInput size="sm" placeholder="Escribe un hito y pulsa Enter" value={milestone}
                    onChange={(e) => setMilestone(e.currentTarget.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        addMilestone();
                      }
                    }} />
                </Stack>
              </div>
              <Textarea label="Nota (opcional)" autosize minRows={1} value={form.note}
                onChange={(e) => setForm({ ...form, note: e.currentTarget.value })} />
              <Switch label="Progreso manual" description="Si no, se calcula con los hitos." checked={form.manual}
                onChange={(e) => setForm({ ...form, manual: e.currentTarget.checked })} />
              {form.manual && (
                <NumberInput label="Progreso" suffix=" %" min={0} max={100} clampBehavior="strict" value={form.progress}
                  onChange={(v) => setForm({ ...form, progress: Number(v) || 0 })} />
              )}
              <Group justify="flex-end">
                <Button variant="default" onClick={close}>Cerrar</Button>
                <Button type="submit" color="accent" loading={busy} disabled={!form.title.trim()}>Crear objetivo</Button>
              </Group>
            </Stack>
          </form>
        </Card>
      </Collapse>
    </>
  );
}

function GoalCard({ goal: g, run, onEdit }: {
  goal: Goal;
  run: (fn: () => Promise<unknown>) => Promise<boolean>;
  onEdit: () => void;
}) {
  const [newMilestone, setNewMilestone] = useState("");
  const saveMilestones = (milestones: Milestone[]) => run(() => api.post("/api/todos/goals", { id: g.id, milestones }));
  const past = g.target_date && !g.done_at && asDate(g.target_date) < new Date(new Date().toDateString());

  return (
    <Card withBorder padding="md" style={{ opacity: g.done_at ? 0.75 : 1 }}>
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <Group gap={8} wrap="nowrap" style={{ minWidth: 0 }}>
          {g.done_at ? <IconTrophy size={20} color="var(--mantine-color-yellow-6)" /> : <IconTarget size={20} />}
          <Text fw={700} style={{ overflowWrap: "anywhere" }}>{g.title}</Text>
        </Group>
        <Menu position="bottom-end" shadow="md">
          <Menu.Target>
            <ActionIcon variant="subtle" color="gray" aria-label="Opciones"><IconDots size={16} /></ActionIcon>
          </Menu.Target>
          <Menu.Dropdown>
            <Menu.Item leftSection={<IconPencil size={14} />} onClick={onEdit}>Editar</Menu.Item>
            <Menu.Item leftSection={<IconTrophy size={14} />}
              onClick={() => run(() => api.post("/api/todos/goals/done", { id: g.id, done: !g.done_at }))}>
              {g.done_at ? "Marcar como no cumplido" : "Marcar como cumplido"}
            </Menu.Item>
            <Menu.Item leftSection={<IconTrash size={14} />} color="red"
              onClick={async () => await askDelete("¿Borrar este objetivo?", `«${g.title}»`) && run(() => api.post("/api/todos/goals/delete", { id: g.id }))}>
              Borrar
            </Menu.Item>
          </Menu.Dropdown>
        </Menu>
      </Group>

      {g.target_date && (
        <Group gap={4} mt={4}>
          <IconCalendarEvent size={14} color={past ? "var(--mantine-color-red-6)" : undefined} />
          <Text size="xs" c={past ? "red" : "dimmed"}>Para el {longFmt.format(asDate(g.target_date))}</Text>
        </Group>
      )}
      {g.note && <Text size="sm" c="dimmed" mt={6} style={{ whiteSpace: "pre-wrap" }}>{g.note}</Text>}

      {g.progress_value !== null && (
        <Group gap="xs" mt="sm" wrap="nowrap">
          <Progress value={g.progress_value} color={g.done_at ? "yellow" : "accent"} style={{ flex: 1 }} radius="xl" />
          <Text size="xs" fw={600} w={36} ta="right">{g.progress_value}%</Text>
        </Group>
      )}

      {(g.milestones.length > 0 || !g.done_at) && (
        <Stack gap={4} mt="sm">
          {g.milestones.map((m, i) => (
            <Group key={m.id ?? i} gap={6} wrap="nowrap">
              <Checkbox size="xs" color="accent" checked={m.done} label={m.title}
                styles={{ label: { textDecoration: m.done ? "line-through" : undefined } }}
                onChange={(e) => saveMilestones(g.milestones.map((x, j) => (j === i ? { ...x, done: e.currentTarget.checked } : x)))} />
            </Group>
          ))}
          {!g.done_at && (
            <form onSubmit={(e) => {
              e.preventDefault();
              if (!newMilestone.trim()) return;
              saveMilestones([...g.milestones, { title: newMilestone, done: false }]);
              setNewMilestone("");
            }}>
              <TextInput size="xs" variant="unstyled" placeholder="+ Añadir hito" value={newMilestone}
                onChange={(e) => setNewMilestone(e.currentTarget.value)} aria-label="Añadir hito" />
            </form>
          )}
        </Stack>
      )}
    </Card>
  );
}

function GoalEditor({ goal, onClose, onSave }: {
  goal: Goal | null;
  onClose: () => void;
  onSave: (body: object) => void;
}) {
  type Form = { title: string; note: string; target_date: string; manual: boolean; progress: number };
  const [form, setForm] = useState<Form | null>(null);
  const [lastKey, setLastKey] = useState<string | null>(null);
  const key = goal === null ? null : String(goal.id);
  if (key !== lastKey) {
    setLastKey(key);
    if (goal) setForm({ title: goal.title, note: goal.note, target_date: goal.target_date ?? "",
      manual: goal.progress !== null, progress: goal.progress ?? goal.progress_value ?? 0 });
  }
  const existing = goal;

  return (
    <Modal opened={goal !== null} onClose={onClose} title="Editar objetivo" centered>
      {form && (
        <Stack>
          <TextInput label="Objetivo" placeholder="Correr una media maratón" value={form.title}
            onChange={(e) => setForm({ ...form, title: e.currentTarget.value })} />
          <TextInput label="Fecha objetivo (opcional)" type="date" value={form.target_date}
            onChange={(e) => setForm({ ...form, target_date: e.currentTarget.value })} />
          <Textarea label="Nota (opcional)" autosize minRows={2} value={form.note}
            onChange={(e) => setForm({ ...form, note: e.currentTarget.value })} />
          <Switch label="Progreso manual" description="Si no, se calcula con los hitos (si los tiene)." checked={form.manual}
            onChange={(e) => setForm({ ...form, manual: e.currentTarget.checked })} />
          {form.manual && (
            <NumberInput label="Progreso" suffix=" %" min={0} max={100} clampBehavior="strict" value={form.progress}
              onChange={(v) => setForm({ ...form, progress: Number(v) || 0 })} />
          )}
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>Cancelar</Button>
            <Button disabled={!form.title.trim()} onClick={() => onSave({
              ...(existing ? { id: existing.id } : {}),
              title: form.title, note: form.note, target_date: form.target_date || null,
              progress: form.manual ? form.progress : null,
            })}>Guardar</Button>
          </Group>
        </Stack>
      )}
    </Modal>
  );
}
