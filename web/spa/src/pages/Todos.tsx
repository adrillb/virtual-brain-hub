// ToDos (con etiqueta temporal) y Objetivos. Datos de todos-svc.

import {
  ActionIcon, Badge, Box, Button, Card, Checkbox, Chip, Collapse, Group, Menu, Modal, NumberInput, Progress,
  SegmentedControl, Select, SimpleGrid, Stack, Switch, TagsInput, Text, TextInput, Title, UnstyledButton,
} from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import {
  IconBell, IconCalendarEvent, IconCheck, IconCircleCheck, IconSearch, IconTag, IconX, IconChevronDown, IconChevronRight, IconDots, IconGripVertical, IconLink, IconPencil, IconPlus, IconTarget, IconTrash,
  IconTrophy, IconUnlink,
} from "@tabler/icons-react";
import { type FormEvent, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { api } from "../api";
import EmojiInput from "../EmojiInput";
import MeisterIcon from "../MeisterIcon";
import NoteInput, { LinkedText, type NoteHandle } from "../NoteInput";
import { Leaving, useCompleting } from "../completing";
import { LoadState } from "../components";
import { askDelete } from "../dialogs";
import { useApi } from "../useApi";
import { useSwipe } from "../useSwipe";
import { useSortable } from "../useSortable";
import MeisterLink, { confirmUnlink, createTask, MeisterFields, MeisterForm, taskUrl, taskWhen, unlinkTask, type Target } from "./MeisterLink";
import TodoSearch from "./TodoSearch";
import { type Reminder, ReminderModal, RemindersView, UrgentCheckbox, UrgentPill, useReminders, whenText } from "./Reminders";

type Horizon = "today" | "tomorrow" | "next_3_days" | "week" | "month" | "date" | "long_term";

interface Todo {
  id: number;
  title: string;
  note: string;
  horizon: Horizon;
  due_date: string | null;
  created_at: string;
  updated_at?: string; // el último cambio (completarlo no cuenta)
  done_at: string | null;
  tags: string[];
  overdue: boolean;
  group: Horizon | "overdue"; // dónde se muestra según lo que le queda hoy
  items: CheckItem[]; // lista de control opcional
  days_left: number | null;
  mt_task_id: number | null; // su tarea de Meister, si está enlazado
  mt_token: string | null;
  parent: { id: number; title: string } | null; // el ToDo que lo tiene en su lista de control
}

interface CheckItem {
  id?: number;
  title: string;
  done: boolean;
  linked_id?: number | null; // el elemento es otro ToDo: el título y si está hecho son los suyos
  progress?: { done: number; total: number } | null; // de la lista de control de ese ToDo
}

// Un solo nivel y cada ToDo en una sola lista: se pueden enlazar los sueltos que no contengan otros.
const canLink = (t: Todo) => !t.done_at && !t.parent && !t.items.some((i) => i.linked_id);

function LinkedTitle({ item }: { item: CheckItem }) {
  return (
    <Group gap={4} wrap="nowrap" align="flex-start" component="span">
      <IconLink size={13} style={{ flexShrink: 0, marginTop: 2 }} color="var(--mantine-color-accent-6)" aria-label="ToDo enlazado" />
      <span style={{ overflowWrap: "anywhere", textDecoration: item.done ? "line-through" : undefined,
        color: item.done ? "var(--mantine-color-dimmed)" : undefined }}>
        {item.title}{item.progress && ` · ${item.progress.done}/${item.progress.total}`}
      </span>
    </Group>
  );
}

interface TodosData {
  today: string;
  horizons: Record<Horizon, string>;
  todos: Todo[];
  tags: TagInfo[];
  done_total?: number;
  untagged_done?: number;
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

// Último día de cada plazo, contado desde hoy (como due_for en todos-svc). Largo plazo no tiene.
function lastDay(horizon: Horizon, date: string): string | null {
  const d = new Date();
  if (horizon === "date") return date || null;
  if (horizon === "long_term") return null;
  if (horizon === "tomorrow") d.setDate(d.getDate() + 1);
  if (horizon === "next_3_days") d.setDate(d.getDate() + 3);
  if (horizon === "week") d.setDate(d.getDate() + ((7 - d.getDay()) % 7));
  if (horizon === "month") d.setMonth(d.getMonth() + 1, 0);
  return isoDay(d);
}

// Aviso opcional por Telegram, con cualquier plazo. `day` null = el último día del plazo.
interface Remind {
  on: boolean;
  day: string | null;
  time: string;
  urgent: boolean;
}
const NO_REMIND: Remind = { on: false, day: null, time: "", urgent: false };

// Hora propuesta: las 9:00; si el aviso es para hoy, la próxima hora en punto.
function proposedTime(day: string): string {
  const h = new Date().getHours() + 1;
  return day === isoDay(new Date()) && h > 9 ? `${pad2(Math.min(h, 23))}:${h > 23 ? "59" : "00"}` : "09:00";
}

// El día se elige salvo donde ya está claro (hoy, mañana y fecha concreta).
const fixedDay = (h: Horizon) => h === "today" || h === "tomorrow" || h === "date";
const remindDay = (r: Remind, due: string | null) => r.day ?? due ?? tomorrowIso();
const remindProblem = (r: Remind, due: string | null): string | null => {
  if (!r.on) return null;
  if (!r.time) return "Elige la hora";
  const now = new Date();
  return `${remindDay(r, due)}T${r.time}` < `${isoDay(now)}T${pad2(now.getHours())}:${pad2(now.getMinutes())}`
    ? "Esa hora ya ha pasado" : null;
};

function RemindFields({ value, horizon, due, onChange }: {
  value: Remind;
  horizon: Horizon;
  due: string | null; // último día del plazo
  onChange: (r: Remind) => void;
}) {
  const day = remindDay(value, due);
  return (
    <Stack gap="xs">
      <Switch label="Avisarme por Telegram" checked={value.on} color="accent"
        onChange={(e) => onChange({ ...value, on: e.currentTarget.checked, time: value.time || proposedTime(day) })} />
      {value.on && (
        <>
          <Group grow gap="sm" align="flex-start">
            {(!fixedDay(horizon) || (value.day && value.day !== due)) && (
              <TextInput type="date" label="Día del aviso" value={day} min={isoDay(new Date())}
                onChange={(e) => onChange({ ...value, day: e.currentTarget.value || null })} />
            )}
            <TextInput type="time" label="Hora del aviso" value={value.time} error={remindProblem(value, due)}
              onChange={(e) => onChange({ ...value, time: e.currentTarget.value })} />
          </Group>
          {value.time && <Text size="xs" c="dimmed">Te llegará {whenText(`${day}T${value.time}`)}.</Text>}
          <UrgentCheckbox checked={value.urgent} onChange={(urgent) => onChange({ ...value, urgent })} />
        </>
      )}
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
  const [tab, setTab] = useState<Tab>((useLocation().state as { tab?: Tab } | null)?.tab ?? "todos"); // Inicio puede pedir Avisos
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

// Filtro por etiquetas: ninguna, una o varias. Con varias, solo los ToDos que las tienen todas.
type TagFilterValue = string[];
const NO_FILTER: TagFilterValue = [];
const NO_TAG = "\u0000sin"; // «Sin etiqueta», que no se combina con otras; no puede coincidir con una etiqueta real
const sameTag = (a: string, b: string) => a.toLowerCase() === b.toLowerCase();
const isUntagged = (f: TagFilterValue) => f[0] === NO_TAG;
const matchesTags = (t: Todo, f: TagFilterValue) =>
  isUntagged(f) ? t.tags.length === 0 : f.every((tag) => t.tags.some((g) => sameTag(g, tag)));
const toggleTag = (f: TagFilterValue, tag: string): TagFilterValue => {
  if (f.some((x) => sameTag(x, tag))) return f.filter((x) => !sameTag(x, tag));
  return tag === NO_TAG ? [NO_TAG] : [...f.filter((x) => x !== NO_TAG), tag];
};
const filterLabel = (f: TagFilterValue) => f.map((t) => `#${t}`).join(" y ");
const filterQuery = (f: TagFilterValue) => isUntagged(f) ? "&untagged=true"
  : f.length ? `${f.map((t) => `&tag=${encodeURIComponent(t)}`).join("")}&match=all` : "";

// Un botón que despliega las etiquetas, para marcar las que se quieran. Se ve cuáles hay, y la X las quita.
function TagFilter({ tags, open, untagged, value, onChange }: {
  tags: TagInfo[];
  open: Todo[]; // los pendientes que se ven: con algo marcado, el número dice cuántos quedarían al añadir esa etiqueta
  untagged: number;
  value: TagFilterValue;
  onChange: (value: TagFilterValue) => void;
}) {
  const active = value.length > 0;
  const single = value.length === 1 ? tags.find((t) => sameTag(t.name, value[0])) : undefined;
  const color = isUntagged(value) ? "gray" : single?.color ?? "accent";
  const item = (key: string, label: string, open: number, dot: string) => {
    const on = value.some((x) => sameTag(x, key));
    return (
      <Menu.Item key={key} onClick={() => onChange(toggleTag(value, key))} aria-label={on ? `${label}, marcada` : label}
        leftSection={<IconTag size={16} color={`var(--mantine-color-${dot}-6)`} />}
        rightSection={on ? <IconCheck size={16} /> : open ? <Text size="xs" c="dimmed">{open}</Text> : undefined}>
        {label}
      </Menu.Item>
    );
  };
  return (
    <Group gap={4} wrap="nowrap">
      <Menu position="bottom-start" withinPortal closeOnItemClick={false}>
        <Menu.Target>
          <Button size="xs" variant={active ? "light" : "default"} color={active ? color : undefined} style={{ minWidth: 0 }}
            leftSection={<IconTag size={14} />} rightSection={<IconChevronDown size={14} />}>
            {isUntagged(value) ? "Sin etiqueta" : active ? filterLabel(value) : "Etiquetas"}
          </Button>
        </Menu.Target>
        <Menu.Dropdown mah="50vh" miw={200} style={{ overflowY: "auto" }}>
          {tags.map((t) => item(t.name, `#${t.name}`, active && !isUntagged(value) ? open.filter((x) => matchesTags(x, [t.name])).length : t.open, t.color ?? "gray"))}
          <Menu.Divider />
          {item(NO_TAG, "Sin etiqueta", untagged, "gray")}
        </Menu.Dropdown>
      </Menu>
      {active && (
        <ActionIcon variant="subtle" color="gray" onClick={() => onChange(NO_FILTER)} aria-label="Quitar el filtro de etiquetas">
          <IconX size={16} />
        </ActionIcon>
      )}
    </Group>
  );
}

function TodosView() {
  const { data, error, loading, reload } = useApi<TodosData>("/api/todos/todos?done_days=0");
  const settings = useApi<{ settings: { default_horizon: Horizon } }>("/api/todos/settings");
  const [doneVersion, setDoneVersion] = useState(0);
  const [filter, setFilter] = useState(NO_FILTER);
  const onTag = (tag: string) => setFilter((f) => toggleTag(f, tag));
  const [editing, setEditing] = useState<Todo | null>(null);
  const [reminding, setReminding] = useState<Todo | null>(null);
  const [sending, setSending] = useState<number | null>(null); // el que muestra «Crear en Meister» debajo
  const reminders = useReminders();
  // Próximo aviso de cada ToDo (los avisos ya vienen ordenados por fecha).
  // El que se cambia al editar es el próximo de una sola vez (los que se repiten se cambian en Avisos).
  const onceReminder = (id: number) => (reminders.data?.reminders ?? [])
    .find((r) => r.todo_id === id && r.repeat === "none" && r.next_at);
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
  // Total de hechos, o los de las etiquetas por las que se filtra (con varias, los cuenta el servidor).
  const several = filter.length > 1 ? filterQuery(filter) : "";
  const [counted, setCounted] = useState<{ query: string; total: number } | null>(null);
  useEffect(() => {
    if (!several) return;
    let current = true;
    api.get<{ total: number }>(`/api/todos/todos/done?limit=1${several}`)
      .then((r) => current && setCounted({ query: several, total: r.total })).catch(() => {});
    return () => {
      current = false;
    };
  }, [several, doneVersion]);
  const doneTotal = several ? (counted?.query === several ? counted.total : undefined)
    : isUntagged(filter) ? data?.untagged_done : filter.length
      ? data?.tags.filter((t) => sameTag(t.name, filter[0])).reduce((n, t) => n + t.total - t.open, 0)
      : data?.done_total;

  const todos = useMemo(
    () => (data?.todos ?? []).filter((t) => matchesTags(t, filter)),
    [data, filter],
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
  // Marcar un elemento enlazado es marcar su ToDo.
  const setLinked = (id: number, done: boolean) =>
    done && data?.todos.some((t) => t.id === id && !t.done_at) ? complete(id)
      : run(() => api.post("/api/todos/todos/done", { id, done }));
  const openTodo = (id: number) => data?.todos.find((t) => t.id === id && !t.done_at);
  const untagged = (data?.todos ?? []).filter((t) => !t.done_at && t.tags.length === 0).length;

  return (
    <>
      <QuickAdd tags={tagNames} linkable={(data?.todos ?? []).filter(canLink)} defaultHorizon={settings.data?.settings.default_horizon ?? "today"}
        onAdd={async (body, target) => {
          let problem: string | null = null;
          const ok = await run(async () => {
            const { todo } = await api.post<{ todo: Todo }>("/api/todos/todos", body);
            // El ToDo ya está: si falla Meister no se repite el alta, solo se avisa.
            if (target) await createTask(todo.id, target).catch((e) => { problem = e instanceof Error ? e.message : String(e); });
          });
          if (problem) setActionError(`El ToDo se ha creado, pero su tarea en Meister no: ${problem} Puedes crearla desde el ToDo.`);
          return ok;
        }} />
      {actionError && <Text c="red" size="sm">{actionError}</Text>}
      <LoadState loading={loading} error={error} hasData={!!data} />

      {tagNames.length > 0 && <TagFilter tags={data!.tags} open={open} untagged={untagged} value={filter} onChange={setFilter} />}

      {data && open.length === 0 && (
        <Text c="dimmed" ta="center" py="lg">{isUntagged(filter) ? "Todo lo pendiente tiene etiqueta." : filter.length ? `Nada pendiente con ${filterLabel(filter)}.` : "Nada pendiente. 🎉"}</Text>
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
              <TodoRow todo={t} completing={leaving.has(t.id)} onTag={onTag} colors={colors}
                onDone={() => complete(t.id)}
                onMove={(h) => run(() => api.post("/api/todos/todos", { id: t.id, horizon: h }))}
                onItems={(items) => run(() => api.post("/api/todos/todos", { id: t.id, items }))}
                onLinked={setLinked}
                onOpenLinked={(id) => {
                  const linked = openTodo(id);
                  if (linked) setEditing(linked);
                }}
                reminder={nextReminder.get(t.id)}
                onRemind={() => setReminding(t)}
                onMeister={() => setSending(t.id)}
                onUnlink={async () => await confirmUnlink() && run(() => unlinkTask(t.id))}
                onEdit={() => {
                  setSending(null);
                  setEditing(t);
                }}
                onDelete={async () => await askDelete("¿Borrar este ToDo?", `«${t.title}»${t.mt_task_id ? ". Su tarea de Meister no se borra." : ""}`) && run(() => api.post("/api/todos/todos/delete", { id: t.id }))} />
              <Collapse expanded={sending === t.id}>
                {sending === t.id && (
                  <Box my={6} data-no-swipe>
                    <MeisterForm todoId={t.id} when={todoWhen(t.due_date, onceReminder(t.id))} onClose={() => setSending(null)}
                      onCreated={() => {
                        setSending(null);
                        reload();
                      }} />
                  </Box>
                )}
              </Collapse>
              </Leaving>
            ))}
          </Stack>
        </Card>
        </Leaving>
      ))}

      <DoneList total={doneTotal === undefined ? undefined : doneTotal + todos.filter((t) => !t.done_at && leaving.has(t.id)).length} filter={filter} colors={colors} version={doneVersion} onTag={onTag}
        onDone={(id, v) => run(() => api.post("/api/todos/todos/done", { id, done: v }))}
        onDelete={(id) => run(() => api.post("/api/todos/todos/delete", { id }))} />

      <ReminderModal opened={!!reminding} title="Programar aviso" onClose={() => setReminding(null)}
        onSaved={reminders.reload} fixedTodo={reminding ? { id: reminding.id, title: reminding.title } : undefined} />
      <TodoEditor todo={editing} tags={tagNames} linkable={(data?.todos ?? []).filter(canLink)} onLinked={setLinked}
        reminder={editing ? onceReminder(editing.id) : undefined}
        onClose={() => setEditing(null)} onItemsSaved={reload}
        onMeister={(link) => {
          setEditing((t) => t && { ...t, ...link });
          reload();
        }}
        onSave={async (body) => {
          const ok = await run(() => api.post("/api/todos/todos", body));
          if (ok) setEditing(null); // si falla, la ventana sigue abierta con lo escrito
          return ok;
        }} />
    </>
  );
}

// Hechos: todos, sin límite de días. Plegados; al abrirlos se cargan de 50 en 50 y se agrupan por mes.
const MONTH_FMT = new Intl.DateTimeFormat("es-ES", { month: "long", year: "numeric" });

function DoneList({ total, filter, colors, version, onTag, onDone, onDelete }: {
  total: number | undefined;
  filter: TagFilterValue;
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

  const query = filterQuery(filter);
  const asked = useRef(0); // si se cambia el filtro deprisa, solo vale la última respuesta

  const load = async (before: string, replace: boolean) => {
    const n = ++asked.current;
    setBusy(true);
    try {
      const r = await api.get<{ todos: Todo[]; next_before: string | null }>(
        `/api/todos/todos/done?limit=50&before=${encodeURIComponent(before)}${query}`);
      if (n !== asked.current) return;
      setPages((p) => (replace ? [r.todos] : [...p, r.todos]));
      setNext(r.next_before);
      setError(null);
    } catch (e) {
      if (n !== asked.current) return;
      setError(e instanceof Error ? e.message : String(e));
    }
    setBusy(false);
  };
  // Al abrir, al filtrar y tras cada cambio (marcar, desmarcar, borrar) se vuelve a cargar la primera página.
  useEffect(() => {
    if (opened) load("", true);
  }, [opened, version, query]);

  const all = pages.flat().filter((t) => matchesTags(t, filter));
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
            <Text size="sm" c="dimmed">{isUntagged(filter) ? "Ningún hecho sin etiqueta." : filter.length ? `Ningún hecho con ${filterLabel(filter)}.` : "Aún no hay ToDos hechos."}</Text>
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

// El ToDo a medias se guarda en este dispositivo mientras se escribe: no se pierde al cerrar el formulario ni la app.
interface Draft {
  title: string;
  horizon: Horizon;
  tags: string[];
  note: string;
  items: CheckItem[];
  day: string;
  remind: Remind;
}
const DRAFT_KEY = "vbh-todo-draft";
function readDraft(): Draft | null {
  try {
    const d = JSON.parse(localStorage.getItem(DRAFT_KEY) ?? "null") as Draft | null;
    if (!d || typeof d.title !== "string" || !Array.isArray(d.items) || !Array.isArray(d.tags) || !d.remind) return null;
    const today = isoDay(new Date());
    // De otro día: las fechas ya pasadas vuelven a la propuesta de siempre.
    return { ...d, day: d.day >= today ? d.day : tomorrowIso(),
      remind: d.remind.day && d.remind.day < today ? { ...d.remind, day: null } : d.remind };
  } catch {
    return null;
  }
}

function QuickAdd({ tags, linkable, defaultHorizon, onAdd }: {
  tags: string[];
  linkable: Todo[];
  defaultHorizon: Horizon;
  onAdd: (body: object, target: Target | null) => Promise<boolean>; // target: crear también su tarea en Meister
}) {
  // Primero solo el botón; al pulsarlo se despliega el formulario, empezando por el título.
  const [opened, setOpened] = useState(false);
  const [draft] = useState(readDraft);
  const [title, setTitle] = useState(draft?.title ?? "");
  const [horizon, setHorizon] = useState<Horizon>(draft?.horizon ?? defaultHorizon);
  const [chosen, setChosen] = useState<string[]>(draft?.tags ?? []);
  const [note, setNote] = useState(draft?.note ?? "");
  const noteRef = useRef<NoteHandle>(null);
  const [items, setItems] = useState<CheckItem[]>(draft?.items ?? []);
  const [day, setDay] = useState(draft?.day ?? tomorrowIso());
  const [remind, setRemind] = useState<Remind>(draft?.remind ?? NO_REMIND);
  const started = !!(title.trim() || note.trim() || items.length || chosen.length);
  useEffect(() => {
    if (started) localStorage.setItem(DRAFT_KEY, JSON.stringify({ title, horizon, tags: chosen, note, items, day, remind }));
    else localStorage.removeItem(DRAFT_KEY);
  }, [started, title, horizon, chosen, note, items, day, remind]);
  const due = lastDay(horizon, day);
  const [meister, setMeister] = useState(false); // crear también su tarea en Meister
  const [target, setTarget] = useState<Target | null>(null);
  const [busy, setBusy] = useState(false);
  const titleRef = useRef<HTMLInputElement>(null);
  // Los ajustes llegan después de montar: si aún no se ha tocado, el plazo pasa al de Ajustes.
  useEffect(() => {
    if (!started) setHorizon(defaultHorizon);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [defaultHorizon]);

  const reset = () => {
    setTitle("");
    setHorizon(defaultHorizon);
    setChosen([]);
    setNote("");
    setItems([]);
    setDay(tomorrowIso());
    setRemind(NO_REMIND);
    setMeister(false);
  };
  // Cerrar conserva lo escrito (también un enlace a medio añadir en la nota); Descartar lo borra.
  const close = () => {
    setNote(noteRef.current?.final() ?? note);
    setOpened(false);
  };
  const discard = async () => {
    if (!await askDelete("¿Descartar este ToDo?", title.trim() ? `«${title.trim()}»` : undefined, "Descartar")) return;
    setOpened(false);
    reset();
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim() || remindProblem(remind, due) || (meister && !target)) return;
    setBusy(true);
    const ok = await onAdd({ title, horizon, tags: chosen, note: noteRef.current?.final() ?? note, items,
      ...(horizon === "date" ? { due_date: day } : {}),
      ...(remind.on ? { remind_date: remindDay(remind, due), remind_time: remind.time, remind_urgent: remind.urgent } : {}) }, meister ? target : null);
    setBusy(false);
    if (ok) { // si falla, el formulario se queda con lo escrito
      setOpened(false);
      reset();
    }
  };

  return (
    <>
      {!opened && (
        <Group justify="flex-end">
          <Button leftSection={started ? <IconPencil size={16} /> : <IconPlus size={16} />} color="accent"
            onClick={() => setOpened(true)}>{started ? "Seguir con el ToDo" : "Nuevo ToDo"}</Button>
        </Group>
      )}
      <Collapse expanded={opened} onTransitionEnd={() => opened && titleRef.current?.focus()}>
        <Card withBorder padding="md">
          <form onSubmit={submit}>
            <Stack gap="sm">
              <EmojiInput key={String(opened)} ref={titleRef} label="Qué hay que hacer" placeholder="Llamar al banco" value={title} onChange={setTitle} />
              <div>
                <Text size="sm" fw={500} mb={6}>Cuándo</Text>
                <Chip.Group multiple={false} value={horizon} onChange={(v) => {
                  setHorizon(v as Horizon);
                  setRemind({ ...remind, day: null }); // vuelve a proponer el último día del plazo
                }}>
                  <Group gap={6}>
                    {HORIZONS.map((h) => <Chip key={h.value} value={h.value} color="accent">{h.label}</Chip>)}
                  </Group>
                </Chip.Group>
              </div>
              {horizon === "date" && (
                <TextInput type="date" label="Día" value={day} min={isoDay(new Date())} onChange={(e) => setDay(e.currentTarget.value)} />
              )}
              <RemindFields value={remind} horizon={horizon} due={due} onChange={setRemind} />
              <TagsInput label="Etiquetas (opcional)" placeholder="Escribe y pulsa Enter" {...tagProposals(tags)} value={chosen}
                onChange={setChosen} clearable acceptValueOnBlur enterKeyHint="enter" splitChars={[","]} />
              <ChecklistEditor items={items} onChange={setItems} linkable={linkable} />
              <NoteInput ref={noteRef} key={`note-${opened}`} label="Nota (opcional)" value={note} onChange={setNote} />
              {meister ? (
                <MeisterFields when={taskWhen(due, remind.on ? remindDay(remind, due) : null, remind.time)} onTarget={setTarget}>
                  <Group justify="space-between" gap="xs" wrap="nowrap">
                    <Text size="xs" c="dimmed">La tarea se crea al pulsar «Añadir».</Text>
                    <Button size="xs" variant="default" onClick={() => setMeister(false)}>Quitar</Button>
                  </Group>
                </MeisterFields>
              ) : (
                <Button variant="default" leftSection={<MeisterIcon size={18} />} onClick={() => setMeister(true)}>Crear en Meister</Button>
              )}
              {started && <Text size="xs" c="dimmed">Se guarda en este dispositivo mientras escribes: si cierras, podrás seguir luego.</Text>}
              <Group justify="flex-end">
                {started && <Button variant="subtle" color="red" mr="auto" px="xs" onClick={discard}>Descartar</Button>}
                <Button variant="default" onClick={close}>Cerrar</Button>
                <Button type="submit" color="accent" loading={busy} disabled={!title.trim() || (horizon === "date" && !day) || !!remindProblem(remind, due) || (meister && !target)}>Añadir</Button>
              </Group>
            </Stack>
          </form>
        </Card>
      </Collapse>
    </>
  );
}

// Listas de control contraídas, por ToDo y en este dispositivo. Por defecto, desplegadas en los pendientes
// (se recuerda lo que contraes) y contraídas en los hechos (desplegar una vale solo mientras la miras).
const FOLDED_KEY = "vbh-todos-folded";
const readFolded = (): number[] => {
  try {
    const ids = JSON.parse(localStorage.getItem(FOLDED_KEY) ?? "[]");
    return Array.isArray(ids) ? ids : [];
  } catch {
    return [];
  }
};

function useFolded(id: number, done: boolean) {
  const [folded, setFolded] = useState(() => done || readFolded().includes(id));
  const toggle = () => {
    if (done) {
      setFolded(!folded);
      return;
    }
    const others = readFolded().filter((x) => x !== id);
    localStorage.setItem(FOLDED_KEY, JSON.stringify(folded ? others : [...others, id].slice(-200)));
    setFolded(!folded);
  };
  return [folded, toggle] as const;
}

const dayText = (iso: string) => new Date(iso).toLocaleDateString("es-ES", { day: "numeric", month: "short", year: "numeric" });

// Cuándo se creó, se cambió y se completó. Solo se ve al abrir el ToDo, para no cargar la lista.
// El cambio se calla si fue el mismo día en que se creó o se completó: no diría nada nuevo.
function datesText(t: Todo): string {
  const created = dayText(t.created_at);
  const updated = t.updated_at ? dayText(t.updated_at) : created;
  const done = t.done_at ? dayText(t.done_at) : null;
  return [`Creado: ${created}`, updated !== created && updated !== done && `Modificado: ${updated}`, done && `Completado: ${done}`]
    .filter(Boolean).join(" · ");
}

function TodoRow({ todo: t, completing = false, onDone, onMove, onEdit, onDelete, onTag, onItems, onLinked, onOpenLinked, reminder, onRemind, onMeister, onUnlink, colors = {} }: {
  todo: Todo;
  completing?: boolean; // recién marcado: se anima y se pliega
  colors?: Record<string, string | null>;
  reminder?: Reminder;
  onRemind?: () => void;
  onMeister?: () => void; // crear su tarea en Meister
  onUnlink?: () => void;
  onDone: (done: boolean) => void;
  onItems?: (items: CheckItem[]) => void;
  onLinked?: (id: number, done: boolean) => void;
  onOpenLinked?: (id: number) => void;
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
  const [folded, toggleFolded] = useFolded(t.id, !!t.done_at);
  return (
    <Group gap="sm" wrap="nowrap" align="flex-start" py={6} style={{ borderBottom: "1px solid var(--mantine-color-default-border)" }}>
      <Checkbox mt={2} radius="xl" color="accent" checked={completing || !!t.done_at} classNames={{ inner: "vbh-check" }} onChange={(e) => onDone(e.currentTarget.checked)}
        aria-label={`Marcar «${t.title}»`} />
      <div style={{ flex: 1, minWidth: 0 }} onClick={onEdit} role={onEdit ? "button" : undefined}>
        <Text size="sm" fw={500} td={t.done_at ? "line-through" : undefined} c={t.done_at ? "dimmed" : undefined}
          style={{ cursor: onEdit ? "pointer" : undefined, overflowWrap: "anywhere" }}>
          <span className="vbh-strike">{t.title}</span>
        </Text>
        {t.note && <Text size="xs" c="dimmed" lineClamp={2} style={{ overflowWrap: "anywhere" }}><LinkedText>{t.note}</LinkedText></Text>}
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
            {items.map((it, i) => it.linked_id ? (
              <Group key={it.id ?? i} gap="xs" wrap="nowrap" align="flex-start">
                <Checkbox size="xs" color="accent" checked={it.done} disabled={!onLinked} aria-label={`Marcar «${it.title}»`}
                  onChange={(e) => {
                    const done = e.currentTarget.checked;
                    setDraft(items.map((x, j) => (j === i ? { ...x, done } : x)));
                    onLinked?.(it.linked_id!, done);
                  }} />
                <UnstyledButton fz="xs" lh="16px" disabled={it.done || !onOpenLinked} onClick={() => onOpenLinked?.(it.linked_id!)}>
                  <LinkedTitle item={it} />
                </UnstyledButton>
              </Group>
            ) : (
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
        {t.parent && !t.done_at && (
          <Group gap={4} mt={2} wrap="nowrap">
            <IconLink size={12} style={{ flexShrink: 0 }} color="var(--mantine-color-dimmed)" />
            <Text size="xs" c="dimmed" truncate>Parte de «{t.parent.title}»</Text>
          </Group>
        )}
        {(t.tags.length > 0 || reminder || t.mt_task_id || (due && !t.done_at)) && (
          <Group gap={4} mt={2}>
            {t.mt_task_id && <span role="img" aria-label="También en Meister" title="También en Meister"><MeisterIcon size={14} /></span>}
            {due && !t.done_at && (
              <Text size="xs" c={t.overdue ? "red" : "dimmed"} fw={t.overdue ? 600 : undefined}>{due}</Text>
            )}
            {reminder && (reminder.urgent ? (
              <UrgentPill bell>{reminder.waiting ? "insistiendo" : whenText(reminder.next_at)}</UrgentPill>
            ) : (
              <Group gap={2} wrap="nowrap">
                <IconBell size={12} color="var(--mantine-color-accent-6)" />
                <Text size="xs" c="accent.7">{whenText(reminder.next_at)}</Text>
              </Group>
            ))}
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
      {t.done_at && (
        <Group gap={3} wrap="nowrap" mt={3} style={{ flexShrink: 0 }} role="img" aria-label={`Completado el ${dayText(t.done_at)}`}>
          <IconCircleCheck size={13} stroke={1.8} color="var(--mantine-color-dimmed)" />
          <Text size="xs" c="dimmed" style={{ fontVariantNumeric: "tabular-nums" }}>
            {new Date(t.done_at).toLocaleDateString("es-ES", { day: "2-digit", month: "2-digit", year: "2-digit" })}
          </Text>
        </Group>
      )}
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
          {onMeister && !t.mt_task_id && <Menu.Item leftSection={<MeisterIcon size={14} />} onClick={onMeister}>Crear en Meister</Menu.Item>}
          {t.mt_task_id && t.mt_token && (
            <Menu.Item leftSection={<MeisterIcon size={14} />} component="a" href={taskUrl(t.mt_token)} target="_blank" rel="noreferrer">Abrir en Meister</Menu.Item>
          )}
          {onUnlink && t.mt_task_id && <Menu.Item leftSection={<IconUnlink size={14} />} onClick={onUnlink}>Separar de Meister</Menu.Item>}
          <Menu.Item leftSection={<IconTrash size={14} />} color="red" onClick={onDelete}>Borrar</Menu.Item>
        </Menu.Dropdown>
      </Menu>
    </Group>
  );
}

// Texto de un elemento mientras se cambia: Enter o salir del campo lo guarda; Escape, o dejarlo vacío, no toca nada.
function ItemInput({ value, onDone }: { value: string; onDone: (title: string) => void }) {
  const [text, setText] = useState(value);
  const closed = useRef(false); // al cerrarse, el campo también pierde el foco: que no cuente dos veces
  const finish = (title: string) => {
    if (closed.current) return;
    closed.current = true;
    onDone(title.trim() || value);
  };
  return (
    <TextInput size="sm" style={{ flex: 1 }} value={text} autoFocus maxLength={200} enterKeyHint="done"
      aria-label={`Cambiar «${value}»`} data-mantine-stop-propagation="true" // Escape no cierra el formulario
      onChange={(e) => setText(e.currentTarget.value)} onBlur={() => finish(text)}
      onKeyDown={(e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          finish(text);
        } else if (e.key === "Escape") finish(value);
      }} />
  );
}

// Lista de control editable: marcar, cambiar, ordenar (arrastrando el asa), quitar y añadir (Enter). Sirve para el alta y para editar.
// linkable: ToDos que se pueden añadir como un elemento más (vacío = no se ofrece).
export function ChecklistEditor({ items, onChange, status, linkable = [], onLinked, label = "Lista de control (opcional)" }: {
  label?: string;
  items: CheckItem[];
  linkable?: Todo[];
  onLinked?: (id: number, done: boolean) => void;
  onChange: (items: CheckItem[]) => void;
  status?: ReactNode;
}) {
  const [text, setText] = useState("");
  const [editing, setEditing] = useState<number | null>(null);
  const [linking, setLinking] = useState(false);
  const linkRef = useRef<HTMLInputElement>(null);
  const sortable = useSortable(items, onChange);
  useEffect(() => {
    if (linking) linkRef.current?.focus();
  }, [linking]);
  const options = linkable.filter((t) => !items.some((i) => i.linked_id === t.id)).map((t) => ({ value: String(t.id), label: t.title }));
  const rename = (i: number, title: string) => {
    setEditing(null);
    if (title !== items[i].title) onChange(items.map((x, j) => (j === i ? { ...x, title } : x)));
  };
  const add = () => {
    if (!text.trim()) return;
    onChange([...items, { title: text.trim(), done: false }]);
    setText("");
  };
  return (
    <div>
      <Text size="sm" fw={500} mb={4}>{label}</Text>
      <Stack gap={4}>
        {items.map((it, i) => (
          <Group key={it.id ?? `n${i}`} gap={6} wrap="nowrap" {...sortable.row(i)}>
            {items.length > 1 && (
              <ActionIcon size="md" variant="subtle" color="gray" disabled={editing !== null} {...sortable.handle(i)}
                aria-label={`Mover «${it.title}» (flechas arriba y abajo)`}>
                <IconGripVertical size={16} />
              </ActionIcon>
            )}
            {editing === i ? <ItemInput value={it.title} onDone={(title) => rename(i, title)} /> : (
              <>
                <Checkbox size="xs" color="accent" checked={it.done} style={{ flex: 1 }} label={it.linked_id ? <LinkedTitle item={it} /> : it.title}
                  disabled={!!it.linked_id && !onLinked}
                  onChange={(e) => {
                    const done = e.currentTarget.checked;
                    onChange(items.map((x, j) => (j === i ? { ...x, done } : x)));
                    if (it.linked_id) onLinked?.(it.linked_id, done);
                  }} />
                {!it.linked_id && (
                  <ActionIcon size="sm" variant="subtle" color="gray" aria-label={`Cambiar «${it.title}»`} onClick={() => setEditing(i)}>
                    <IconPencil size={14} />
                  </ActionIcon>
                )}
              </>
            )}
            <ActionIcon size="sm" variant="subtle" color="gray" aria-label={`Quitar «${it.title}»`}
              onClick={() => onChange(items.filter((_, j) => j !== i))}>
              <IconTrash size={14} />
            </ActionIcon>
          </Group>
        ))}
        {/* enterKeyHint: sin él, el teclado del móvil pone "Siguiente" y salta al campo de debajo. */}
        <TextInput size="sm" placeholder="Escribe un elemento y pulsa Enter" value={text} enterKeyHint="enter"
          onChange={(e) => setText(e.currentTarget.value)} onBlur={add}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              add();
            }
          }} />
        {options.length > 0 && (linking ? (
          <Select size="sm" searchable ref={linkRef} dropdownOpened onDropdownClose={() => setLinking(false)}
            data-mantine-stop-propagation="true" placeholder="Busca el ToDo" data={options} value={null}
            aria-label="ToDo que enlazar" nothingFoundMessage="Ninguno que se pueda enlazar" onBlur={() => setLinking(false)}
            onChange={(v) => {
              const t = linkable.find((x) => String(x.id) === v);
              if (!t) return;
              onChange([...items, { title: t.title, done: false, linked_id: t.id,
                progress: t.items.length ? { done: t.items.filter((x) => x.done).length, total: t.items.length } : null }]);
              setLinking(false);
            }} />
        ) : (
          <Button variant="subtle" color="gray" size="compact-xs" leftSection={<IconLink size={13} />} style={{ alignSelf: "flex-start" }}
            onClick={() => setLinking(true)}>Enlazar otro ToDo</Button>
        ))}
        {status}
      </Stack>
    </div>
  );
}

// Guarda la lista de control en cuanto cambia. Los envíos van en fila: cada uno lleva la lista completa
// del momento, así que el último siempre es el bueno aunque se añadan varios elementos seguidos.
function useLiveItems(todoId: number | null, onSaved: () => void) {
  const latest = useRef<CheckItem[]>([]);
  const queue = useRef<Promise<void>>(Promise.resolve());
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setError(null), [todoId]);
  const save = (items: CheckItem[]) => {
    latest.current = items;
    queue.current = queue.current.then(async () => {
      if (latest.current !== items) return; // ya hay una lista más nueva en la fila
      try {
        await api.post("/api/todos/todos", { id: todoId, items });
        setError(null);
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      }
      onSaved();
    });
  };
  return { save, error, settled: () => queue.current };
}

const todoWhen = (due: string | null, reminder?: Reminder) =>
  taskWhen(due, reminder?.next_at?.slice(0, 10) ?? null, reminder?.next_at?.slice(11, 16) ?? "");

function TodoEditor({ todo, tags, linkable, onLinked, reminder, onClose, onSave, onItemsSaved, onMeister }: {
  todo: Todo | null;
  tags: string[];
  linkable: Todo[];
  onLinked: (id: number, done: boolean) => void;
  reminder?: Reminder; // su aviso pendiente (de una vez), para mostrarlo, cambiarlo o quitarlo
  onClose: () => void;
  onSave: (body: object) => Promise<boolean>;
  onItemsSaved: () => void;
  onMeister: (link: Pick<Todo, "mt_task_id" | "mt_token">) => void; // enlazado con su tarea, o separado
}) {
  const [form, setForm] = useState<{
    title: string; note: string; horizon: Horizon; tags: string[]; items: CheckItem[]; day: string; remind: Remind;
    touched: boolean; // se ha cambiado el aviso; si no, no se toca (y el servidor lo mueve con la fecha)
  } | null>(null);
  const [lastId, setLastId] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);
  const noteRef = useRef<NoteHandle>(null);
  const live = useLiveItems(todo?.id ?? null, onItemsSaved);
  const current: Remind = reminder
    ? { on: true, day: reminder.next_at!.slice(0, 10) === todo?.due_date ? null : reminder.next_at!.slice(0, 10), time: reminder.next_at!.slice(11, 16), urgent: reminder.urgent } : NO_REMIND;
  if (todo && todo.id !== lastId) {
    setLastId(todo.id);
    setFailed(false);
    setForm({ title: todo.title, note: todo.note, horizon: todo.horizon, tags: todo.tags, items: todo.items,
      day: todo.horizon === "date" && todo.due_date ? todo.due_date : tomorrowIso(), remind: current, touched: false });
  }
  if (!todo && lastId !== null) setLastId(null);

  // Si no se cambia el plazo, manda la fecha que ya tenía (uno de "mañana" puesto ayer es para hoy);
  // si ya venció, el aviso se propone para hoy.
  const kept = todo && form && form.horizon === todo.horizon && form.horizon !== "date" ? todo.due_date : null;
  const due = form && (kept ? (kept < isoDay(new Date()) ? isoDay(new Date()) : kept) : lastDay(form.horizon, form.day));
  const day = form ? remindDay(form.remind, due) : "";
  const moved = !!form && form.remind.on && form.touched;
  const problem = form && moved ? remindProblem(form.remind, due) : null;

  return (
    <Modal opened={!!todo} onClose={onClose} title="Editar ToDo" centered>
      {form && todo && (
        <Stack>
          <EmojiInput label="Qué hay que hacer" value={form.title} onChange={(title) => setForm({ ...form, title })} />
          <Select label="Cuándo" data={HORIZONS} value={form.horizon} allowDeselect={false}
            description={form.horizon !== todo.horizon && form.horizon !== "date" ? "La fecha límite se recalcula desde hoy." : undefined}
            onChange={(v) => v && setForm({ ...form, horizon: v as Horizon,
              // A largo plazo no hay último día: el aviso se queda en el que tenía.
              remind: v === "long_term" && form.remind.on ? { ...form.remind, day } : form.remind })} />
          {form.horizon === "date" && (
            <TextInput type="date" label="Día" value={form.day} min={isoDay(new Date())}
              onChange={(e) => setForm({ ...form, day: e.currentTarget.value })} />
          )}
          <RemindFields value={form.remind} horizon={form.horizon} due={due} onChange={(remind) => setForm({ ...form, remind, touched: true })} />
          <TagsInput label="Etiquetas" {...tagProposals(tags)} value={form.tags} onChange={(v) => setForm({ ...form, tags: v })}
            clearable acceptValueOnBlur enterKeyHint="enter" splitChars={[","]} />
          <ChecklistEditor items={form.items} onLinked={onLinked}
            linkable={todo.parent ? [] : linkable.filter((t) => t.id !== todo.id)}
            onChange={(items) => {
              setForm({ ...form, items });
              live.save(items);
            }}
            status={live.error ? <Text size="xs" c="red">No se ha guardado la lista: {live.error}</Text>
              : <Text size="xs" c="dimmed">La lista se guarda sola, sin pulsar Guardar.</Text>} />
          <NoteInput ref={noteRef} label="Nota" minRows={2} value={form.note} onChange={(note) => setForm({ ...form, note })} />
          <MeisterLink key={todo.id} todo={todo} onChange={onMeister}
            when={taskWhen(kept ?? due, form.remind.on ? day : null, form.remind.time)} />
          {failed && <Text size="sm" c="red">No se ha podido guardar. Inténtalo otra vez.</Text>}
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>Cancelar</Button>
            <Button disabled={!form.title.trim() || (form.horizon === "date" && !form.day) || !!problem} onClick={async () => {
              const note = noteRef.current?.final() ?? form.note;
              await live.settled(); // primero la lista, por si quedaba algo por enviar
              setFailed(!(await onSave({
                id: todo.id, title: form.title, note, tags: form.tags,
                ...(live.error ? { items: form.items } : {}),
                ...(form.horizon !== todo.horizon ? { horizon: form.horizon } : {}),
                ...(form.horizon === "date" ? { horizon: "date", due_date: form.day } : {}),
                ...(moved ? { remind_date: day, remind_time: form.remind.time, remind_urgent: form.remind.urgent } : {}),
                ...(reminder && !form.remind.on ? { remind_off: true } : {}),
              })));
            }}>Guardar</Button>
          </Group>
          <Text size="xs" c="dimmed" ta="center">{datesText(todo)}</Text>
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
  const noteRef = useRef<NoteHandle>(null);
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
      title: form.title, note: noteRef.current?.final() ?? form.note, target_date: form.target_date || null,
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
              <EmojiInput key={String(opened)} ref={titleRef} label="Objetivo" placeholder="Correr una media maratón" value={form.title}
                onChange={(title) => setForm({ ...form, title })} />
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
                  <TextInput size="sm" placeholder="Escribe un hito y pulsa Enter" value={milestone} enterKeyHint="enter"
                    onChange={(e) => setMilestone(e.currentTarget.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        addMilestone();
                      }
                    }} />
                </Stack>
              </div>
              <NoteInput ref={noteRef} key={`note-${opened}`} label="Nota (opcional)" value={form.note} onChange={(note) => setForm({ ...form, note })} />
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
      {g.note && <Text size="sm" c="dimmed" mt={6} style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}><LinkedText>{g.note}</LinkedText></Text>}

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
              <TextInput size="xs" variant="unstyled" placeholder="+ Añadir hito" value={newMilestone} enterKeyHint="enter"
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
  const noteRef = useRef<NoteHandle>(null);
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
          <EmojiInput label="Objetivo" placeholder="Correr una media maratón" value={form.title}
            onChange={(title) => setForm({ ...form, title })} />
          <TextInput label="Fecha objetivo (opcional)" type="date" value={form.target_date}
            onChange={(e) => setForm({ ...form, target_date: e.currentTarget.value })} />
          <NoteInput ref={noteRef} label="Nota (opcional)" minRows={2} value={form.note} onChange={(note) => setForm({ ...form, note })} />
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
              title: form.title, note: noteRef.current?.final() ?? form.note, target_date: form.target_date || null,
              progress: form.manual ? form.progress : null,
            })}>Guardar</Button>
          </Group>
        </Stack>
      )}
    </Modal>
  );
}
