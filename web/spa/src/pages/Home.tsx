// Inicio: un botón grande por sección, con su dato clave, y "Tu día" (avisos, ToDos y tareas de hoy).

import { Badge, Card, Checkbox, Group, Progress, Stack, Text, Title, UnstyledButton } from "@mantine/core";
import {
  IconAlertTriangle, IconBell, IconListCheck, IconMessageChatbot, IconServer, IconSettings, IconWallet,
} from "@tabler/icons-react";
import { Fragment, type ReactNode, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { type LayoutKey, type SectionKey, sectionColor, sectionVar, useAppearance } from "../appearance";
import { api, type BotActivity, type SystemStatus, type TasksDashboard } from "../api";
import { formatMoney0, formatNumber } from "../format";
import MeisterIcon from "../MeisterIcon";
import MoneyRingIcon from "../MoneyRingIcon";
import { useApi } from "../useApi";
import { Leaving, useCompleting } from "../completing";
import { celebration, kindIcon, type Person, usePeople } from "./Birthdays";
import { type Reminder, UrgentPill } from "./Reminders";

interface HomeTodo {
  id: number;
  title: string;
  group: string;
  overdue: boolean;
  due_date: string | null;
  done_at: string | null;
  tags: string[];
  mt_task_id: number | null; // su tarea de Meister, si está enlazado
}

interface MonthTotals {
  expense: number;
  income: number;
}

const eur = (cents: number) => formatMoney0(cents / 100);
const todayIso = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const longDay = new Intl.DateTimeFormat("es-ES", { weekday: "long", day: "numeric", month: "long" });

function greeting(): string {
  const h = new Date().getHours();
  return h < 6 ? "Buenas noches" : h < 14 ? "Buenos días" : h < 21 ? "Buenas tardes" : "Buenas noches";
}

export default function HomePage() {
  const todos = useApi<{ todos: HomeTodo[] }>("/api/todos/todos?done_days=1");
  const reminders = useApi<{ reminders: Reminder[] }>("/api/todos/reminders");
  const people = usePeople();
  const tasks = useApi<TasksDashboard>("/api/tasks/dashboard?days=7");
  const finances = useApi<{ current: MonthTotals; budget_total: number }>("/api/finances/dashboard");
  const bot = useApi<BotActivity>("/api/bot/activity?days=7");
  const system = useApi<SystemStatus>("/api/system", 60_000);

  const [doneError, setDoneError] = useState<string | null>(null);
  const { leaving, complete } = useCompleting({
    openIds: todos.data ? todos.data.todos.filter((t) => !t.done_at).map((t) => t.id) : null,
    save: (id) => api.post("/api/todos/todos/done", { id, done: true }).then(() => setDoneError(null)),
    onSettled: () => {
      todos.reload();
      reminders.reload();
    },
    onError: setDoneError,
  });

  const today = todayIso();
  const open = (todos.data?.todos ?? []).filter((t) => !t.done_at);
  // Una tarea enlazada se enseña solo como ToDo; recién hecho, Meister puede tardar unos segundos en enterarse.
  const linkedTasks = useMemo(() => new Set((todos.data?.todos ?? []).filter((t) => t.mt_task_id && (t.done_at || t.group === "today" || t.overdue))
    .map((t) => t.mt_task_id!)), [todos.data]);
  const dueToday = open.filter((t) => t.group === "today").length;
  const overdue = open.filter((t) => t.overdue).length;
  const nextReminder = (reminders.data?.reminders ?? []).find((r) => r.active && r.next_at);
  const down = (system.data?.services ?? []).filter((s) => !s.ok);
  const f = finances.data;
  const t = tasks.data?.totals;
  const today_ = longDay.format(new Date());

  const tiles: Record<LayoutKey, ReactNode> = {
    todos: (
      <Tile to="/todos" label="ToDos" section="todos" icon={<IconListCheck size={34} stroke={1.6} />}
        alert={overdue > 0} loading={todos.loading && !todos.data}>
        {todos.data && (
          <>
            <Text size="sm">{dueToday ? `${dueToday} para hoy` : "Nada para hoy"}</Text>
            {overdue > 0 && <Text size="sm" c="red.7" fw={600}>{overdue} atrasado{overdue > 1 ? "s" : ""}</Text>}
            {nextReminder && (
              <Text size="xs" c="dimmed" lineClamp={1}>🔔 {shortWhen(nextReminder.next_at!)} · {nextReminder.text || nextReminder.todo?.title}</Text>
            )}
          </>
        )}
      </Tile>
    ),
    finanzas: (
      <Tile to="/finanzas" label="Finanzas" section="finanzas" icon={<IconWallet size={34} stroke={1.6} />}
        alert={!!f && f.budget_total > 0 && f.current.expense > f.budget_total} loading={finances.loading && !f}>
        {f && (
          <>
            <Text size="sm">Gastado {eur(f.current.expense)}</Text>
            {f.budget_total > 0 ? (
              <>
                <Text size="xs" c="dimmed">de {eur(f.budget_total)} este mes</Text>
                <Progress mt={4} size="sm" color={f.current.expense > f.budget_total ? "red" : sectionColor("finanzas")}
                  value={Math.min(100, (f.current.expense / f.budget_total) * 100)} />
              </>
            ) : (
              <Text size="xs" c="dimmed">este mes</Text>
            )}
          </>
        )}
      </Tile>
    ),
    gastos: (
      <Tile to="/dinero" label="Gastos" section="gastos" icon={<MoneyRingIcon size={34} />}>
        <Text size="sm">Apuntar un gasto</Text>
        {f && <Text size="xs" c="dimmed">Ingresos {eur(f.current.income)}</Text>}
      </Tile>
    ),
    tareas: (
      <Tile to="/tareas" label="Meister" section="tareas" icon={<MeisterIcon size={34} />}
        alert={!!t && t.overdue > 0} loading={tasks.loading && !t}>
        {t && (
          <>
            <Text size="sm">{t.today ? `${t.today} para hoy` : "Nada para hoy"}</Text>
            {t.overdue > 0 && <Text size="sm" c="red.7" fw={600}>{t.overdue} atrasada{t.overdue > 1 ? "s" : ""}</Text>}
            <Text size="xs" c="dimmed">{t.upcoming} en los próximos días</Text>
          </>
        )}
      </Tile>
    ),
    archivo: null, // no sale en Inicio (NOT_IN_HOME)
    bot: (
      <Tile to="/bot" label="Bot" section="bot" icon={<IconMessageChatbot size={34} stroke={1.6} />}
        alert={!!bot.data && bot.data.totals.errors > 0} loading={bot.loading && !bot.data}>
        {bot.data && (
          <>
            <Text size="sm">{formatNumber(bot.data.totals.messages)} mensajes</Text>
            <Text size="xs" c="dimmed">
              en 7 días · {bot.data.totals.cost_eur.toLocaleString("es-ES", { style: "currency", currency: "EUR" })}
            </Text>
            {bot.data.totals.errors > 0 && <Text size="xs" c="red.7">{bot.data.totals.errors} errores</Text>}
          </>
        )}
      </Tile>
    ),
    sistema: (
      <Tile to="/sistema" label="Sistema" section="sistema" icon={<IconServer size={34} stroke={1.6} />}
        alert={down.length > 0} loading={system.loading && !system.data}>
        {system.data && (
          <>
            <Text size="sm" c={down.length ? "red.7" : undefined} fw={down.length ? 600 : undefined}>
              {down.length ? `${down.length} servicio${down.length > 1 ? "s" : ""} caído${down.length > 1 ? "s" : ""}` : "Todo en marcha"}
            </Text>
            {system.data.pi.temperature_c != null && (
              <Text size="xs" c="dimmed">Pi a {Math.round(system.data.pi.temperature_c)} °C</Text>
            )}
          </>
        )}
      </Tile>
    ),
  };
  const { layout } = useAppearance().appearance;
  const shown = layout.order.filter((k) => !layout.hidden_home.includes(k));

  return (
    <Stack gap="lg">
      <div>
        <Title order={2}>{greeting()}</Title>
        <Text c="dimmed">{today_.charAt(0).toUpperCase() + today_.slice(1)}</Text>
      </div>

      {/* Ajustes va siempre al final. La que quede sola en la última fila ocupa todo el ancho (app.css). */}
      <div className="vbh-tiles">
        {shown.map((k) => <Fragment key={k}>{tiles[k]}</Fragment>)}
        <Tile to="/ajustes" label="Ajustes" icon={<IconSettings size={34} stroke={1.6} />}>
          <Text size="xs" c="dimmed">Apariencia, avisos, copias…</Text>
        </Tile>
      </div>

      {layout.day && <YourDay today={today} people={people.data?.people ?? []} todos={open} reminders={reminders.data?.reminders ?? []}
        tasks={tasks.data} linkedTasks={linkedTasks} leaving={leaving} error={doneError} onTodoDone={complete} />}
    </Stack>
  );
}

function shortWhen(at: string): string {
  const [day, time] = at.split("T");
  const today = todayIso();
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);
  const t = `${tomorrow.getFullYear()}-${String(tomorrow.getMonth() + 1).padStart(2, "0")}-${String(tomorrow.getDate()).padStart(2, "0")}`;
  if (day === today) return time;
  if (day === t) return `mañana ${time}`;
  return `${Number(day.slice(8))}/${Number(day.slice(5, 7))} ${time}`;
}

function Tile({ to, label, section, icon, alert, loading, children }: {
  to: string;
  label: string;
  section?: SectionKey; // sin sección (Ajustes), gris
  icon: ReactNode;
  alert?: boolean;
  loading?: boolean;
  children?: ReactNode;
}) {
  const navigate = useNavigate();
  return (
    <UnstyledButton className="vbh-tile" onClick={() => navigate(to)}>
      <Card withBorder radius="lg" padding="md" h="100%" className="vbh-tile-card"
        style={{ borderColor: alert ? "var(--mantine-color-red-6)" : undefined }}>
        <div className="vbh-tile-icon" style={{ color: section ? sectionVar(section) : "var(--mantine-color-dimmed)" }}>{icon}</div>
        {alert && <IconAlertTriangle className="vbh-tile-alert" size={18} color="var(--mantine-color-red-6)" />}
        <div className="vbh-tile-text">
          <Text fw={700} fz={20} lh={1.2}>{label}</Text>
          <Stack gap={0} mt={4}>
            {loading ? <Text size="xs" c="dimmed">Cargando…</Text> : children}
          </Stack>
        </div>
      </Card>
    </UnstyledButton>
  );
}

// --- Tu día ----------------------------------------------------------------------------------

interface DayItem {
  key: string;
  time: string | null; // "HH:MM" o null (sin hora)
  kind: "reminder" | "todo" | "task" | "person";
  emoji?: string;
  title: string;
  detail?: string;
  overdue?: boolean;
  urgent?: boolean;
  todoId?: number;
  meister?: boolean; // ToDo enlazado con una tarea de Meister
}

function YourDay({ today, people, todos, reminders, tasks, linkedTasks, leaving, error, onTodoDone }: {
  today: string;
  people: Person[];
  todos: HomeTodo[];
  reminders: Reminder[];
  tasks: TasksDashboard | null;
  linkedTasks: ReadonlySet<number>;
  leaving: ReadonlySet<number>;
  error: string | null;
  onTodoDone: (id: number) => void;
}) {
  const navigate = useNavigate();

  const items = useMemo(() => {
    const out: DayItem[] = [];
    const party: DayItem[] = []; // cumpleaños y santos de hoy: siempre los primeros
    for (const p of people) {
      for (const d of p.dates) {
        if (d.next === today) party.push({ key: `p${d.id}`, time: null, kind: "person", title: celebration(p.name, d),
          emoji: kindIcon(d.kind), detail: d.greeted ? "ya felicitado" : undefined });
      }
    }
    for (const r of reminders) {
      if (!r.next_at?.startsWith(today) && !r.waiting) continue;
      out.push({ key: `r${r.id}`, time: r.next_at?.slice(11, 16) ?? null, kind: "reminder",
        title: r.text || r.todo?.title || "Aviso", urgent: r.urgent,
        detail: r.waiting ? "esperando que lo confirmes" : r.snoozed ? "aplazado" : r.repeat !== "none" ? r.repeat_label : undefined });
    }
    for (const t of todos) {
      if (t.group !== "today" && !t.overdue) continue;
      out.push({ key: `t${t.id}`, time: null, kind: "todo", title: t.title, overdue: t.overdue, todoId: t.id, meister: !!t.mt_task_id,
        detail: t.tags.length ? t.tags.map((g) => `#${g}`).join(" ") : undefined });
    }
    for (const task of [...(tasks?.overdue ?? []), ...(tasks?.due_today ?? [])]) {
      if (linkedTasks.has(task.id)) continue;
      out.push({ key: `m${task.id}`, time: task.due_local_time, kind: "task", title: task.name,
        overdue: !!task.due_local_date && task.due_local_date < today,
        detail: task.project_name + (task.section_name ? ` · ${task.section_name}` : "") });
    }
    // Primero lo que tiene hora (por hora); después lo atrasado y el resto.
    return party.concat(out.sort((a, b) => {
      if (a.time && b.time) return a.time.localeCompare(b.time);
      if (a.time || b.time) return a.time ? -1 : 1;
      return Number(!!b.overdue) - Number(!!a.overdue);
    }));
  }, [today, people, todos, reminders, tasks, linkedTasks]);

  return (
    <Card withBorder radius="lg">
      <Group justify="space-between" mb="xs">
        <Text fw={700} fz="lg">Tu día</Text>
        <Badge variant="light" color="gray">{items.filter((it) => !it.todoId || !leaving.has(it.todoId)).length}</Badge>
      </Group>
      {error && <Text c="red" size="sm">{error}</Text>}
      {items.length === 0 ? (
        <Text c="dimmed" ta="center" py="md">Nada pendiente para hoy. 🎉</Text>
      ) : (
        <Stack gap={0}>
          {items.map((it) => (
            <Leaving key={it.key} leaving={!!it.todoId && leaving.has(it.todoId)}>
            <Group gap="sm" wrap="nowrap" align="flex-start" py={8}
              style={{ borderBottom: "1px solid var(--mantine-color-default-border)" }}>
              <Text size="sm" fw={600} w={44} ta="right" c={it.time ? undefined : "dimmed"} style={{ flex: "none" }}>
                {it.time ?? "—"}
              </Text>
              <div style={{ flex: "none", marginTop: 1 }}>
                {it.kind === "todo" ? (
                  <Checkbox radius="xl" color="accent" size="sm" checked={leaving.has(it.todoId!)} aria-label={`Hecho: ${it.title}`}
                    classNames={{ inner: "vbh-check" }} onChange={() => onTodoDone(it.todoId!)} />
                ) : it.kind === "person" ? (
                  <Text size="sm" lh={1.2}>{it.emoji}</Text>
                ) : it.kind === "reminder" ? (
                  <IconBell size={18} color="var(--mantine-color-accent-6)" />
                ) : (
                  <MeisterIcon size={18} />
                )}
              </div>
              <UnstyledButton style={{ flex: 1, minWidth: 0 }}
                onClick={() => navigate(it.kind === "task" ? "/tareas" : "/todos",
                  it.kind === "person" ? { state: { tab: "reminders" } } : undefined)}>
                <Text size="sm" fw={500} style={{ overflowWrap: "anywhere" }}><span className="vbh-strike">{it.title}</span></Text>
                <Group gap={6}>
                  {it.overdue && <Text size="xs" c="red.7" fw={600}>Atrasado</Text>}
                  {it.urgent && <UrgentPill />}
                  {it.meister && <MeisterIcon size={13} />}
                  {it.detail && <Text size="xs" c="dimmed" lineClamp={1}>{it.detail}</Text>}
                </Group>
              </UnstyledButton>
            </Group>
            </Leaving>
          ))}
        </Stack>
      )}
      <Text size="xs" c="dimmed" mt="xs">
        Los ToDos se marcan aquí; las tareas que solo están en MeisterTask, allí o por Telegram.
      </Text>
    </Card>
  );
}
