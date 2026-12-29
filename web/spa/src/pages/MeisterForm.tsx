// «Crear en Meister»: elegir proyecto y sección para la tarea de un ToDo. Se despliega debajo de él.

import { Button, Group, NativeSelect, Stack, Text } from "@mantine/core";
import { useState } from "react";
import { api } from "../api";
import { useApi } from "../useApi";

interface Destinations {
  projects: { id: number; name: string; sections: { id: number; name: string }[] }[];
  last_section_id: number | null; // la última que se usó
}

export const taskUrl = (token: string) => `https://www.meistertask.com/app/task/${token}`;

export default function MeisterForm({ todoId, noDate, onClose, onCreated }: {
  todoId: number;
  noDate: boolean;
  onClose: () => void;
  onCreated: () => void;
}) {
  const { data, error, reload } = useApi<Destinations>("/api/todos/meister");
  const [chosen, setChosen] = useState<{ project: string; section: string } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const last = data?.projects.find((p) => p.sections.some((s) => s.id === data.last_section_id));
  const value = chosen ?? { project: last ? String(last.id) : "", section: last ? String(data!.last_section_id) : "" };
  const project = data?.projects.find((p) => String(p.id) === value.project);

  const create = async () => {
    setBusy(true);
    try {
      await api.post("/api/todos/todos/meister", { id: todoId, section_id: Number(value.section) });
      onCreated();
    } catch (e) {
      setProblem(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  };

  return (
    <Stack gap="xs" p="sm" my={6} data-no-swipe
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
      <Text size="xs" c="dimmed">
        El ToDo se queda aquí. Si lo completas en un sitio, se completa en el otro.
        {noDate && " No tiene fecha, así que no saldrá en el calendario."}
      </Text>
      {problem && <Text size="sm" c="red">{problem}</Text>}
      <Group justify="flex-end" gap="xs">
        <Button size="xs" variant="default" onClick={onClose}>Cancelar</Button>
        <Button size="xs" color="accent" loading={busy} disabled={!value.section} onClick={create}>Crear tarea</Button>
      </Group>
    </Stack>
  );
}
