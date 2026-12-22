// Ajustes > ToDos: plazo por defecto, aviso al crear para hoy y gestión de etiquetas.

import {
  ActionIcon, Badge, Card, ColorInput, Group, Select, Stack, Switch, Table, Text, TextInput, Tooltip,
} from "@mantine/core";
import { IconCheck, IconPencil, IconTrash, IconX } from "@tabler/icons-react";
import { useEffect, useState } from "react";
import { api } from "../../api";
import { PANTONE } from "../../appearance";
import { LoadState } from "../../components";
import { ask, askDelete } from "../../dialogs";
import { useApi } from "../../useApi";
import type { TagInfo } from "../Todos";
import { saveTodoSettings, useTodoSettings } from "./Telegram";

const TAG_SWATCHES = [
  "#868e96", "#fa5252", "#fd7e14", "#fab005", "#40c057", "#12b886", "#15aabf", "#4c6ef5", "#7950f2", "#be4bdb",
  PANTONE.principal, PANTONE.acento,
];

const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));

export default function TodosSettings() {
  return (
    <Stack gap="lg">
      <Text c="dimmed" size="sm">Cómo se crean los ToDos y sus etiquetas.</Text>
      <BehaviourCard />
      <TagsCard />
    </Stack>
  );
}

function BehaviourCard() {
  const { data, error, loading, reload } = useTodoSettings();
  const [saveError, setSaveError] = useState<string | null>(null);
  const save = async (patch: Parameters<typeof saveTodoSettings>[0]) => {
    setSaveError(await saveTodoSettings(patch));
    reload();
  };
  return (
    <Card withBorder radius="lg">
      <Text fw={700} mb="xs">Al crear un ToDo</Text>
      <LoadState loading={loading} error={error} hasData={!!data} />
      {data && (
        <Stack gap="md">
          <Select label="Plazo por defecto" w={240} allowDeselect={false} value={data.settings.default_horizon}
            data={Object.entries(data.horizons).map(([value, label]) => ({ value, label }))}
            description="Con el que empieza un ToDo nuevo en la web; el bot lo usa si no dices cuándo."
            onChange={(v) => v && save({ default_horizon: v })} />
          <Switch checked={data.settings.notify_today} label="Avisarme por Telegram al crear un ToDo para hoy desde la web"
            onChange={(e) => save({ notify_today: e.currentTarget.checked })} />
          {saveError && <Text size="sm" c="red">{saveError}</Text>}
        </Stack>
      )}
    </Card>
  );
}

function TagsCard() {
  const { data, error, loading, reload } = useApi<{ tags: TagInfo[] }>("/api/todos/tags");
  const [tags, setTags] = useState<TagInfo[]>([]);
  const [editing, setEditing] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  useEffect(() => {
    if (data) setTags(data.tags);
  }, [data]);

  const run = async (path: string, body: object) => {
    try {
      const r = await api.post<{ tags: TagInfo[] }>(path, body);
      setTags(r.tags);
      setActionError(null);
    } catch (e) {
      setActionError(errText(e));
      reload();
    }
  };
  const rename = async (tag: TagInfo) => {
    const target = name.trim().replace(/^#/, "");
    setEditing(null);
    if (!target || target === tag.name) return;
    const existing = tags.find((t) => t.name.toLowerCase() === target.toLowerCase() && t.name !== tag.name);
    if (existing && !(await ask({ title: `¿Fusionar #${tag.name} en #${existing.name}?`, confirm: "Fusionar",
      text: `Ya existe #${existing.name}: los ToDos de #${tag.name} pasarán a ella.` }))) return;
    await run("/api/todos/tags", { name: tag.name, new_name: target });
  };

  return (
    <Card withBorder radius="lg">
      <Text fw={700}>Etiquetas</Text>
      <Text size="sm" c="dimmed" mb="sm">
        Renombra una con el nombre de otra para fusionarlas. Borrar una la quita de sus ToDos (los ToDos se quedan).
      </Text>
      <LoadState loading={loading} error={error} hasData={!!data} />
      {actionError && <Text size="sm" c="red" mb="xs">{actionError}</Text>}
      {data && tags.length === 0 && <Text size="sm" c="dimmed">Aún no usas etiquetas.</Text>}
      {tags.length > 0 && (
        <Table verticalSpacing={6} highlightOnHover>
          <Table.Tbody>
            {tags.map((t) => (
              <Table.Tr key={t.name}>
                <Table.Td>
                  {editing === t.name ? (
                    <TextInput size="xs" value={name} autoFocus onChange={(e) => setName(e.currentTarget.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") rename(t);
                        if (e.key === "Escape") setEditing(null);
                      }}
                      rightSectionWidth={56}
                      rightSection={
                        <Group gap={0} wrap="nowrap">
                          <ActionIcon size="sm" variant="subtle" onClick={() => rename(t)} aria-label="Guardar nombre"><IconCheck size={14} /></ActionIcon>
                          <ActionIcon size="sm" variant="subtle" color="gray" onClick={() => setEditing(null)} aria-label="Cancelar"><IconX size={14} /></ActionIcon>
                        </Group>
                      } />
                  ) : (
                    <Badge variant="light" color={t.color ?? "gray"} style={{ textTransform: "none" }}>#{t.name}</Badge>
                  )}
                </Table.Td>
                <Table.Td>
                  <Text size="xs" c="dimmed" style={{ whiteSpace: "nowrap" }}>
                    {t.open} pendiente{t.open === 1 ? "" : "s"} · {t.total} en total
                  </Text>
                </Table.Td>
                <Table.Td w={150}>
                  <ColorInput size="xs" value={t.color ?? ""} placeholder="Sin color" format="hex" swatches={TAG_SWATCHES}
                    swatchesPerRow={6} withEyeDropper={false} aria-label={`Color de #${t.name}`}
                    onChangeEnd={(v) => (v === "" || /^#[0-9a-f]{6}$/i.test(v)) && v !== (t.color ?? "")
                      && run("/api/todos/tags", { name: t.name, color: v || null })} />
                </Table.Td>
                <Table.Td w={70}>
                  <Group gap={2} wrap="nowrap">
                    <Tooltip label="Renombrar o fusionar">
                      <ActionIcon variant="subtle" color="gray" onClick={() => { setEditing(t.name); setName(t.name); }}
                        aria-label={`Renombrar #${t.name}`}><IconPencil size={16} /></ActionIcon>
                    </Tooltip>
                    <Tooltip label="Borrar">
                      <ActionIcon variant="subtle" color="red"
                        onClick={async () => await askDelete(`¿Borrar #${t.name}?`,
                          `Se quitará de ${t.total} ToDo${t.total === 1 ? "" : "s"}; los ToDos se quedan.`)
                          && run("/api/todos/tags/delete", { name: t.name })}
                        aria-label={`Borrar #${t.name}`}><IconTrash size={16} /></ActionIcon>
                    </Tooltip>
                  </Group>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
    </Card>
  );
}
