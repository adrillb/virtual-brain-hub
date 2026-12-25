// Avisos por Telegram a un día y hora (una vez o repetidos), opcionalmente ligados a un ToDo. Datos de todos-svc.

import {
  ActionIcon, Badge, Button, Card, Checkbox, Chip, Collapse, Group, Menu, Modal, Select, Stack, Text, TextInput,
} from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import {
  IconBell, IconChevronDown, IconChevronRight, IconDots, IconPencil, IconPlus, IconRefresh, IconRepeat, IconTrash,
} from "@tabler/icons-react";
import { type FormEvent, type MouseEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { LoadState } from "../components";
import { askDelete } from "../dialogs";
import { useApi } from "../useApi";
import BirthdaysCard from "./Birthdays";

export type Repeat = "none" | "daily" | "weekdays" | "weekly" | "monthly" | "yearly";

export interface Reminder {
  id: number;
  text: string;
  todo_id: number | null;
  todo: { id: number; title: string; done: boolean } | null;
  first_at: string; // 'YYYY-MM-DDTHH:MM' local
  next_at: string | null; // próximo envío, contando el aplazado; null = ya no quedan
  series_at: string | null; // el de la repetición, sin contar el aplazado
  snoozed: boolean;
  last_sent_at: string | null;
  repeat: Repeat;
  repeat_label: string;
  active: boolean;
  urgent: boolean;
  waiting: boolean; // urgente enviado y sin confirmar
}

export const REPEATS: { value: Repeat; label: string }[] = [
  { value: "none", label: "Una vez" },
  { value: "daily", label: "Cada día" },
  { value: "weekdays", label: "Lunes a viernes" },
  { value: "weekly", label: "Cada semana" },
  { value: "monthly", label: "Cada mes" },
  { value: "yearly", label: "Cada año" },
];

const WEEKDAYS = ["dom", "lun", "mar", "mié", "jue", "vie", "sáb"];
const pad = (n: number) => String(n).padStart(2, "0");
const isoDay = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

// "hoy a las 18:00", "mañana a las 9:30", "jue 24/12 a las 18:00"
export function whenText(at: string | null): string {
  if (!at) return "Ya enviado";
  const [day, time] = at.split("T");
  const d = new Date(`${day}T00:00`);
  const today = new Date();
  const tomorrow = new Date();
  tomorrow.setDate(today.getDate() + 1);
  const label = day === isoDay(today) ? "hoy" : day === isoDay(tomorrow) ? "mañana"
    : `${WEEKDAYS[d.getDay()]} ${d.getDate()}/${d.getMonth() + 1}${d.getFullYear() !== today.getFullYear() ? `/${d.getFullYear()}` : ""}`;
  return `${label} a las ${time}`;
}

// Para reactivar un aviso ya enviado: mañana a la misma hora (se puede cambiar antes de guardar).
function reactivateAt(firstAt: string): string {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  return `${isoDay(d)}T${firstAt.slice(11, 16)}`;
}

// "el 21/12 a las 18:00" (last_sent_at viene en UTC).
function sentText(utc: string): string {
  const d = new Date(utc);
  return `el ${d.getDate()}/${d.getMonth() + 1} a las ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function useReminders() {
  return useApi<{ reminders: Reminder[] }>("/api/todos/reminders");
}

// --- Formulario (alta inline y edición en ventana) -------------------------------------------

// Pastilla de urgente; las flechas indican que se repite hasta confirmarlo.
export function UrgentPill({ children = "Urgente", bell = false, onClick }: {
  children?: ReactNode; bell?: boolean; onClick?: (e: MouseEvent) => void;
}) {
  return (
    <span className="vbh-urgent" title="Urgente: se repite hasta que lo confirmes" onClick={onClick} role={onClick ? "button" : undefined}
      style={onClick ? { cursor: "pointer" } : undefined}>
      {bell && <IconBell size={12} />}{children}<IconRefresh size={12} />
    </span>
  );
}

export function UrgentCheckbox({ checked, onChange }: { checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <Checkbox color="accent" label="Urgente" checked={checked} onChange={(e) => onChange(e.currentTarget.checked)}
      description="Se repite hasta que lo confirmes con el botón de Telegram. Cada cuánto y cuánto tiempo, en Ajustes › Telegram." />
  );
}

export interface ReminderBody {
  id?: number;
  text: string;
  at: string;
  repeat: Repeat;
  todo_id: number | null;
  add_todo?: boolean; // crear también un ToDo con fecha concreta (solo al crear)
  urgent?: boolean;
}

export function ReminderForm({ initial, todos, fixedTodo, submitLabel, onSubmit, onCancel, autoFocus }: {
  initial?: Partial<ReminderBody>;
  todos?: { id: number; title: string }[]; // para elegir ToDo (opcional)
  fixedTodo?: { id: number; title: string }; // aviso de un ToDo concreto: no se elige
  submitLabel: string;
  onSubmit: (body: ReminderBody) => Promise<boolean>;
  onCancel: () => void;
  autoFocus?: boolean;
}) {
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);
  const [text, setText] = useState(initial?.text ?? "");
  const [day, setDay] = useState(initial?.at?.slice(0, 10) ?? isoDay(tomorrow));
  const [time, setTime] = useState(initial?.at?.slice(11, 16) ?? "09:00");
  const [repeat, setRepeat] = useState<Repeat>(initial?.repeat ?? "none");
  const [todoId, setTodoId] = useState<number | null>(fixedTodo?.id ?? initial?.todo_id ?? null);
  const [addTodo, setAddTodo] = useState(false);
  const [urgent, setUrgent] = useState(initial?.urgent ?? false);
  // La casilla solo tiene sentido al crear, sin ToDo elegido y sin repetición.
  const canAddTodo = !initial?.id && !fixedTodo && todoId === null && repeat === "none";
  const [busy, setBusy] = useState(false);
  const textRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (autoFocus) textRef.current?.focus();
  }, [autoFocus]);

  const valid = !!day && !!time && (text.trim() !== "" || todoId !== null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!valid) return;
    setBusy(true);
    const ok = await onSubmit({ id: initial?.id, text: text.trim(), at: `${day} ${time}`, repeat, todo_id: todoId, urgent,
      ...(canAddTodo && addTodo ? { add_todo: true } : {}) });
    setBusy(false);
    if (ok && !initial?.id) {
      setText("");
      if (!fixedTodo) setTodoId(null);
      setRepeat("none");
      setAddTodo(false);
      setUrgent(false);
    }
  };

  return (
    <form onSubmit={submit}>
      <Stack gap="sm">
        {fixedTodo && <Text size="sm">ToDo: <b>{fixedTodo.title}</b></Text>}
        <TextInput ref={textRef} label={fixedTodo || todoId ? "Texto (opcional)" : "¿Qué te recuerdo?"}
          placeholder={fixedTodo || todoId ? "Si lo dejas vacío, se usa el título del ToDo" : "Llamar al taller"}
          value={text} onChange={(e) => setText(e.currentTarget.value)} maxLength={300} />
        <Group grow gap="sm">
          <TextInput type="date" label="Día" value={day} min={isoDay(new Date())} onChange={(e) => setDay(e.currentTarget.value)} />
          <TextInput type="time" label="Hora" value={time} onChange={(e) => setTime(e.currentTarget.value)} />
        </Group>
        <div>
          <Text size="sm" fw={500} mb={4}>Repetir</Text>
          <Chip.Group multiple={false} value={repeat} onChange={(v) => setRepeat(v as Repeat)}>
            <Group gap={6}>
              {REPEATS.map((r) => <Chip key={r.value} value={r.value} size="sm" color="accent">{r.label}</Chip>)}
            </Group>
          </Chip.Group>
        </div>
        {!fixedTodo && todos && (
          <Select label="ToDo (opcional)" placeholder="Sin ToDo" clearable searchable
            description="El aviso llevará un botón para marcarlo como hecho desde Telegram."
            data={todos.map((t) => ({ value: String(t.id), label: t.title }))}
            value={todoId !== null ? String(todoId) : null} onChange={(v) => setTodoId(v ? Number(v) : null)} />
        )}
        <UrgentCheckbox checked={urgent} onChange={setUrgent} />
        {canAddTodo && (
          <Checkbox color="accent" label="Añadir también a ToDos" checked={addTodo}
            description="Con fecha concreta el día del aviso, y el aviso llevará el botón ✅ Hecho."
            onChange={(e) => setAddTodo(e.currentTarget.checked)} />
        )}
        <Group justify="flex-end">
          <Button variant="default" onClick={onCancel}>{initial?.id ? "Cancelar" : "Cerrar"}</Button>
          <Button type="submit" color="accent" loading={busy} disabled={!valid}>{submitLabel}</Button>
        </Group>
      </Stack>
    </form>
  );
}

// Ventana para programar o editar un aviso (desde un ToDo o desde la lista).
export function ReminderModal({ opened, title, submitLabel = "Guardar", initial, fixedTodo, todos, onClose, onSaved }: {
  opened: boolean;
  title: string;
  submitLabel?: string;
  initial?: Partial<ReminderBody>;
  fixedTodo?: { id: number; title: string };
  todos?: { id: number; title: string }[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const [error, setError] = useState<string | null>(null);
  return (
    <Modal opened={opened} onClose={onClose} title={title} centered>
      {opened && (
        <Stack gap="xs">
          {error && <Text c="red" size="sm">{error}</Text>}
          <ReminderForm initial={initial} fixedTodo={fixedTodo} todos={todos} submitLabel={submitLabel} onCancel={onClose}
            onSubmit={async (body) => {
              try {
                await api.post("/api/todos/reminders", body);
                setError(null);
                onSaved();
                onClose();
                return true;
              } catch (e) {
                setError(e instanceof Error ? e.message : String(e));
                return false;
              }
            }} />
        </Stack>
      )}
    </Modal>
  );
}

// --- Pestaña Avisos ---------------------------------------------------------------------------

export function RemindersView() {
  const { data, error, loading, reload } = useReminders();
  // ToDos pendientes, para poder ligar el aviso a uno.
  const todosApi = useApi<{ todos: { id: number; title: string; done_at: string | null }[] }>("/api/todos/todos?done_days=0");
  const todos = (todosApi.data?.todos ?? []).filter((t) => !t.done_at);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Reminder | null>(null);
  const [showPast, { toggle: togglePast }] = useDisclosure(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const active = (data?.reminders ?? []).filter((r) => r.active);
  const past = (data?.reminders ?? []).filter((r) => !r.active).slice(0, 20);

  const ack = async (r: Reminder) => {
    try {
      await api.post("/api/todos/reminders/ack", { id: r.id });
      setActionError(null);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
    }
    reload();
  };

  const remove = async (r: Reminder) => {
    if (!(await askDelete("¿Borrar este aviso?", `«${r.text || r.todo?.title}»`))) return;
    try {
      await api.post("/api/todos/reminders/delete", { id: r.id });
      setActionError(null);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
    }
    reload();
  };

  return (
    <>
      <Group justify="space-between">
        <Text c="dimmed" size="sm">Te llegan por Telegram el día y la hora que digas.</Text>
        {!adding && (
          <Button leftSection={<IconPlus size={16} />} color="accent" onClick={() => setAdding(true)}>Nuevo aviso</Button>
        )}
      </Group>
      <Collapse expanded={adding}>
        <Card withBorder>
          {actionError && <Text c="red" size="sm" mb="xs">{actionError}</Text>}
          {adding && (
            <ReminderForm todos={todos} submitLabel="Programar" autoFocus onCancel={() => setAdding(false)}
              onSubmit={async (body) => {
                try {
                  await api.post("/api/todos/reminders", body);
                  setActionError(null);
                  reload();
                  setAdding(false);
                  return true;
                } catch (e) {
                  setActionError(e instanceof Error ? e.message : String(e));
                  return false;
                }
              }} />
          )}
        </Card>
      </Collapse>
      {!adding && actionError && <Text c="red" size="sm">{actionError}</Text>}
      <LoadState loading={loading} error={error} hasData={!!data} />

      {data && active.length === 0 && <Text c="dimmed" ta="center" py="lg">No hay avisos programados.</Text>}
      {active.length > 0 && (
        <Card withBorder padding="sm">
          <Stack gap={2}>
            {active.map((r) => (
              <ReminderRow key={r.id} r={r} onEdit={() => setEditing(r)} onDelete={() => remove(r)} onAck={() => ack(r)} />
            ))}
          </Stack>
        </Card>
      )}

      {past.length > 0 && (
        <div>
          <Button variant="subtle" color="gray" size="compact-sm" onClick={togglePast}
            leftSection={showPast ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}>
            Ya enviados ({past.length})
          </Button>
          <Collapse expanded={showPast}>
            <Stack gap={2} mt={4}>
              {past.map((r) => <ReminderRow key={r.id} r={r} onEdit={() => setEditing(r)} onDelete={() => remove(r)} />)}
            </Stack>
          </Collapse>
        </div>
      )}

      <BirthdaysCard />

      <ReminderModal opened={!!editing} title={editing?.active === false ? "Reactivar aviso" : "Editar aviso"}
        submitLabel={editing?.active === false ? "Reactivar" : "Guardar"}
        todos={todos} onClose={() => setEditing(null)} onSaved={reload}
        initial={editing ? { id: editing.id, text: editing.text, at: (editing.repeat === "none" ? editing.next_at : editing.series_at) ?? reactivateAt(editing.first_at),
          repeat: editing.repeat, todo_id: editing.todo_id, urgent: editing.urgent } : undefined} />
    </>
  );
}

function ReminderRow({ r, onEdit, onDelete, onAck }: {
  r: Reminder;
  onEdit?: () => void;
  onDelete: () => void;
  onAck?: () => void;
}) {
  return (
    <Group gap="sm" wrap="nowrap" align="flex-start" py={6} style={{ borderBottom: "1px solid var(--mantine-color-default-border)" }}>
      <IconBell size={18} style={{ marginTop: 2, flex: "none", opacity: r.active ? 1 : 0.4 }} />
      <div style={{ flex: 1, minWidth: 0, cursor: onEdit ? "pointer" : undefined }} onClick={onEdit}>
        <Text size="sm" fw={500} c={r.active ? undefined : "dimmed"} style={{ overflowWrap: "anywhere" }}>
          {r.text || r.todo?.title}
        </Text>
        <Group gap={6} mt={2}>
          <Text size="xs" c="dimmed">
            {r.snoozed ? `Aplazado: ${whenText(r.next_at)}` : r.active && r.next_at ? whenText(r.next_at) : r.waiting ? "Enviado" : r.last_sent_at ? `Enviado ${sentText(r.last_sent_at)}` : "No se envió"}
          </Text>
          {r.repeat !== "none" && (
            <Group gap={2}><IconRepeat size={12} color="var(--mantine-color-dimmed)" /><Text size="xs" c="dimmed">{r.repeat_label}</Text></Group>
          )}
          {r.urgent && !r.waiting && <UrgentPill />}
          {r.waiting && (
            <UrgentPill onClick={(e) => {
              e.stopPropagation();
              onAck?.();
            }}>Insistiendo · confirmar</UrgentPill>
          )}
          {r.todo && (
            <Badge size="xs" variant="light" color={r.todo.done ? "gray" : "accent"} style={{ textTransform: "none" }}>
              ToDo: {r.todo.title}{r.todo.done ? " (hecho)" : ""}
            </Badge>
          )}
        </Group>
      </div>
      <Menu position="bottom-end" withinPortal shadow="md">
        <Menu.Target>
          <ActionIcon variant="subtle" color="gray" aria-label="Opciones del aviso"><IconDots size={16} /></ActionIcon>
        </Menu.Target>
        <Menu.Dropdown>
          {onEdit && (
            <Menu.Item leftSection={r.active ? <IconPencil size={14} /> : <IconRefresh size={14} />} onClick={onEdit}>
              {r.active ? "Editar" : "Reactivar"}
            </Menu.Item>
          )}
          <Menu.Item leftSection={<IconTrash size={14} />} color="red" onClick={onDelete}>Borrar</Menu.Item>
        </Menu.Dropdown>
      </Menu>
    </Group>
  );
}
