// La tarea de Meister de un ToDo: crearla (eligiendo proyecto y sección) o, si ya la tiene, abrirla y separarla.
// MeisterLink va en la ficha del ToDo; el menú de los tres puntos y el formulario de ToDo nuevo usan las mismas piezas.

import { Anchor, Button, Group, NativeSelect, Stack, Text, TextInput } from "@mantine/core";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "../api";
import { ask } from "../dialogs";
import MeisterIcon from "../MeisterIcon";
import { useApi } from "../useApi";

interface Destinations {
  projects: { id: number; name: string; sections: { id: number; name: string }[] }[];
  last_section_id: number | null; // la última que se usó
}

interface Link {
  mt_task_id: number | null;
  mt_token: string | null;
}

export interface When {
  day: string; // '' = sin fecha
  time: string; // '' = todo el día
}

/** La fecha y la hora que se proponen para la tarea: la del ToDo con la hora de su aviso o, sin fecha, las del aviso. */
export function taskWhen(due: string | null, remindDay: string | null, remindTime: string): When {
  if (due) return { day: due, time: remindDay === due ? remindTime : "" };
  return remindDay ? { day: remindDay, time: remindTime } : { day: "", time: "" };
}

/** Dónde y para cuándo se crea la tarea. */
export interface Target {
  section_id: number;
  due: string | null;
}

export const createTask = (id: number, target: Target) => api.post<{ todo: Link }>("/api/todos/todos/meister", { id, ...target });

export const taskUrl = (token: string) => `https://www.meistertask.com/app/task/${token}`;
export const confirmUnlink = () => ask({ title: "¿Separar de Meister?", confirm: "Separar",
  text: "El ToDo y la tarea se quedan, pero lo que cambies en uno ya no pasará al otro." });
export const unlinkTask = (id: number) => api.post<{ todo: Link }>("/api/todos/todos/meister/unlink", { id });

export default function MeisterLink({ todo, when, onChange }: {
  todo: Link & { id: number };
  when: When;
  onChange: (link: Link) => void;
}) {
  const [opened, setOpened] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const unlink = async () => {
    if (!(await confirmUnlink())) return;
    try {
      onChange((await unlinkTask(todo.id)).todo);
      setProblem(null);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : String(e));
    }
  };

  if (todo.mt_task_id) {
    return (
      <div>
        <Group gap="xs" wrap="nowrap">
          <MeisterIcon size={18} />
          <Text size="sm" style={{ flex: 1 }}>También en Meister</Text>
          {todo.mt_token && (
            <Anchor size="sm" href={taskUrl(todo.mt_token)} target="_blank" rel="noreferrer">Abrir</Anchor>
          )}
          <Button size="compact-sm" variant="subtle" color="gray" onClick={unlink}>Separar</Button>
        </Group>
        {problem && <Text size="sm" c="red">{problem}</Text>}
      </div>
    );
  }
  if (!opened) {
    return <Button variant="default" leftSection={<MeisterIcon size={18} />} onClick={() => setOpened(true)}>Crear en Meister</Button>;
  }
  return (
    <MeisterForm todoId={todo.id} when={when} onClose={() => setOpened(false)}
      onCreated={(link) => {
        setOpened(false);
        onChange(link);
      }} />
  );
}

export function MeisterForm({ todoId, when: proposed, onClose, onCreated }: {
  todoId: number;
  when: When; // lo que se propone; se puede cambiar
  onClose: () => void;
  onCreated: (link: Link) => void;
}) {
  const [target, setTarget] = useState<Target | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const create = async () => {
    if (!target) return;
    setBusy(true);
    try {
      onCreated((await createTask(todoId, target)).todo);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  };

  return (
    <MeisterFields when={proposed} onTarget={setTarget}>
      {problem && <Text size="sm" c="red">{problem}</Text>}
      <Group justify="flex-end" gap="xs">
        <Button size="xs" variant="default" onClick={onClose}>Cancelar</Button>
        <Button size="xs" color="accent" loading={busy} disabled={!target} onClick={create}>Crear tarea</Button>
      </Group>
    </MeisterFields>
  );
}

/** Proyecto, sección, día y hora. onTarget recibe lo elegido, o null mientras falte la sección. */
export function MeisterFields({ when: proposed, onTarget, children }: {
  when: When;
  onTarget: (target: Target | null) => void;
  children: ReactNode; // los botones
}) {
  const { data, error, reload } = useApi<Destinations>("/api/todos/meister");
  const [chosen, setChosen] = useState<{ project: string; section: string } | null>(null);
  const [picked, setPicked] = useState<When | null>(null);

  const last = data?.projects.find((p) => p.sections.some((s) => s.id === data.last_section_id));
  const value = chosen ?? { project: last ? String(last.id) : "", section: last ? String(data!.last_section_id) : "" };
  const project = data?.projects.find((p) => String(p.id) === value.project);

  const when = picked ?? proposed;

  const due = when.day ? when.day + (when.time && `T${when.time}`) : null;
  useEffect(() => {
    onTarget(value.section ? { section_id: Number(value.section), due } : null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value.section, due]);

  return (
    <Stack gap="xs" p="sm"
      style={{ border: "1px solid var(--mantine-color-default-border)", borderRadius: "var(--mantine-radius-md)" }}>
      <Text size="sm" fw={600}>Crear en Meister</Text>
      {error && !data ? (
        <Group gap="xs">
          <Text size="sm" c="red">{error}</Text>
          <Button size="compact-xs" variant="light" onClick={reload}>Reintentar</Button>
        </Group>
      ) : (
        <Group grow gap="xs" align="flex-start">
          <NativeSelect label="Proyecto" disabled={!data} value={value.project}
            onChange={(e) => {
              const next = data?.projects.find((p) => String(p.id) === e.currentTarget.value);
              setChosen({ project: e.currentTarget.value, section: next?.sections.length === 1 ? String(next.sections[0].id) : "" });
            }}
            data={[{ value: "", label: data ? "Elige" : "Cargando…" }, ...(data?.projects ?? []).map((p) => ({ value: String(p.id), label: p.name }))]} />
          <NativeSelect label="Sección" disabled={!project} value={value.section}
            onChange={(e) => setChosen({ ...value, section: e.currentTarget.value })}
            data={[{ value: "", label: "Elige" }, ...(project?.sections ?? []).map((s) => ({ value: String(s.id), label: s.name }))]} />
        </Group>
      )}
      <Group grow gap="xs" align="flex-start">
        <TextInput type="date" label="Día" value={when.day}
          onChange={(e) => setPicked({ day: e.currentTarget.value, time: e.currentTarget.value ? when.time : "" })} />
        <TextInput type="time" label="Hora (opcional)" disabled={!when.day} value={when.time}
          onChange={(e) => setPicked({ ...when, time: e.currentTarget.value })} />
      </Group>
      <Text size="xs" c="dimmed">
        El ToDo se queda aquí. Si lo completas en un sitio, se completa en el otro.
        {!when.day && " Sin día, no saldrá en el calendario."}
      </Text>
      {children}
    </Stack>
  );
}
