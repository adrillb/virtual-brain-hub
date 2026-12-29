// Ajustes > Archivo: las colecciones, cómo se llaman sus dos listas y qué campos tiene cada una.

import { ActionIcon, Button, Card, Collapse, Group, Select, Stack, Switch, TagsInput, Text, TextInput, UnstyledButton } from "@mantine/core";
import { IconArrowDown, IconArrowUp, IconChevronDown, IconGripVertical, IconPlus, IconTrash } from "@tabler/icons-react";
import { useState } from "react";
import { api } from "../../api";
import { type Collection, errText, ICONS, iconOf, type Kind, type Overview } from "../../archive/data";
import { LoadState } from "../../components";
import { askDelete } from "../../dialogs";
import { useApi } from "../../useApi";
import { useSortable } from "../../useSortable";

interface FieldDraft {
  id?: number;
  name: string;
  kind: Kind;
  options: string[];
}
type Draft = Omit<Collection, "id" | "fields"> & { fields: FieldDraft[] };
const BLANK: Draft = { name: "", icon: "star", todo_label: "Pendientes", done_label: "Hechos", holds: false, fields: [] };

export default function ArchiveSettings() {
  const { data, error, loading, reload } = useApi<Overview>("/api/archive/overview");
  const [open, setOpen] = useState<number | "new" | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const run = async (path: string, body: object) => {
    try {
      await api.post(`/api/archive/${path}`, body);
      setProblem(null);
      await reload();
      return true;
    } catch (e) {
      setProblem(errText(e));
      return false;
    }
  };
  const collections = data?.collections ?? [];
  const move = (i: number, by: number) => {
    const ids = collections.map((c) => c.id);
    [ids[i], ids[i + by]] = [ids[i + by], ids[i]];
    run("collections/order", { ids });
  };

  return (
    <Stack gap="md">
      <Text c="dimmed" size="sm">Las colecciones y los datos que guarda cada una. En las fichas, solo el nombre es obligatorio.</Text>
      <LoadState loading={loading} error={error} hasData={!!data} />
      {problem && <Text size="sm" c="red" role="alert">{problem}</Text>}
      {data && collections.map((c, i) => {
        const Icon = iconOf(c.icon);
        const count = data.entries.filter((e) => e.collection_id === c.id).length;
        return (
          <Card key={c.id} withBorder radius="lg" padding="sm">
            <Group gap={4} wrap="nowrap">
              <UnstyledButton style={{ flex: 1, minWidth: 0 }} aria-expanded={open === c.id} onClick={() => setOpen(open === c.id ? null : c.id)}>
                <Group gap="sm" wrap="nowrap">
                  <Icon size={22} stroke={1.6} style={{ flex: "none" }} />
                  <div style={{ minWidth: 0 }}>
                    <Text fw={600}>{c.name}</Text>
                    <Text size="xs" c="dimmed">{count} {count === 1 ? "ficha" : "fichas"} · {c.fields.length} campos</Text>
                  </div>
                  <IconChevronDown size={16} style={{ flex: "none", transform: open === c.id ? "rotate(180deg)" : undefined }} />
                </Group>
              </UnstyledButton>
              <ActionIcon variant="subtle" color="gray" disabled={i === 0} aria-label={`Subir ${c.name}`} onClick={() => move(i, -1)}><IconArrowUp size={16} /></ActionIcon>
              <ActionIcon variant="subtle" color="gray" disabled={i === collections.length - 1} aria-label={`Bajar ${c.name}`} onClick={() => move(i, 1)}><IconArrowDown size={16} /></ActionIcon>
            </Group>
            <Collapse expanded={open === c.id}>
              {open === c.id && (
                <CollectionForm kinds={data.kinds} initial={c} onCancel={() => setOpen(null)}
                  onSave={async (d) => await run("collections", { id: c.id, ...d }) && setOpen(null)}
                  onDelete={async () => await askDelete(`¿Borrar «${c.name}»?`, count ? `También se borran sus ${count} fichas.` : undefined)
                    && await run("collections/delete", { id: c.id }) && setOpen(null)} />
              )}
            </Collapse>
          </Card>
        );
      })}
      {data && (open === "new" ? (
        <Card withBorder radius="lg" padding="sm">
          <Text fw={600}>Nueva colección</Text>
          <CollectionForm kinds={data.kinds} initial={BLANK} onCancel={() => setOpen(null)}
            onSave={async (d) => await run("collections", d) && setOpen(null)} />
        </Card>
      ) : (
        <Button variant="default" leftSection={<IconPlus size={16} />} w="fit-content" onClick={() => setOpen("new")}>Nueva colección</Button>
      ))}
    </Stack>
  );
}

function CollectionForm({ kinds, initial, onSave, onCancel, onDelete }: {
  kinds: Record<Kind, string>; initial: Draft; onSave: (d: Draft) => Promise<unknown>; onCancel: () => void; onDelete?: () => void;
}) {
  const [draft, setDraft] = useState<Draft>({ name: initial.name, icon: initial.icon, todo_label: initial.todo_label, done_label: initial.done_label,
    holds: initial.holds, fields: initial.fields });
  const [busy, setBusy] = useState(false);
  const set = (patch: Partial<Draft>) => setDraft((d) => ({ ...d, ...patch }));
  const setField = (i: number, patch: Partial<FieldDraft>) => set({ fields: draft.fields.map((f, j) => (j === i ? { ...f, ...patch } : f)) });
  const sortable = useSortable(draft.fields, (fields) => set({ fields }));
  const removed = initial.fields.filter((f) => !draft.fields.some((x) => x.id === f.id));
  const submit = async () => {
    if (removed.length && !await askDelete(removed.length === 1 ? `¿Quitar el campo «${removed[0].name}»?` : `¿Quitar ${removed.length} campos?`,
      "Lo escrito en él dejará de verse en las fichas.", "Quitar")) return;
    setBusy(true);
    await onSave(draft);
    setBusy(false);
  };
  return (
    <Stack gap="sm" pt="sm" data-no-swipe>
      <TextInput label="Nombre" maxLength={40} value={draft.name} onChange={(e) => set({ name: e.currentTarget.value })} />
      <div>
        <Text size="sm" fw={500} mb={4}>Icono</Text>
        <Group gap={6}>
          {Object.entries(ICONS).map(([key, Icon]) => (
            <ActionIcon key={key} size="lg" variant={draft.icon === key ? "filled" : "default"} color="accent" aria-label={`Icono ${key}`}
              aria-pressed={draft.icon === key} onClick={() => set({ icon: key })}><Icon size={18} /></ActionIcon>
          ))}
        </Group>
      </div>
      <Group grow gap="sm">
        <TextInput label="Lo pendiente" maxLength={24} value={draft.todo_label} onChange={(e) => set({ todo_label: e.currentTarget.value })} />
        <TextInput label="Lo hecho" maxLength={24} value={draft.done_label} onChange={(e) => set({ done_label: e.currentTarget.value })} />
      </Group>
      <Switch color="accent" label="Agrupa fichas de otras colecciones, como un viaje" checked={draft.holds} onChange={(e) => set({ holds: e.currentTarget.checked })} />
      <Text size="sm" fw={500}>Campos</Text>
      <Stack gap="sm">
        {draft.fields.map((f, i) => {
          const row = sortable.row(i);
          return (
            <Card key={f.id ?? `n${i}`} withBorder padding="xs" ref={row.ref} style={row.style}>
              <Group gap={6} wrap="nowrap">
                {draft.fields.length > 1 && (
                  <ActionIcon variant="subtle" color="gray" {...sortable.handle(i)} aria-label={`Mover ${f.name} (flechas arriba y abajo)`}><IconGripVertical size={16} /></ActionIcon>
                )}
                <TextInput size="sm" style={{ flex: 1, minWidth: 0 }} placeholder="Nombre del campo" aria-label="Nombre del campo" maxLength={40}
                  value={f.name} onChange={(e) => setField(i, { name: e.currentTarget.value })} />
                {f.id ? <Text size="xs" c="dimmed" w={96}>{kinds[f.kind]}</Text> : (
                  <Select size="sm" w={128} allowDeselect={false} aria-label="Tipo de campo" value={f.kind} onChange={(v) => v && setField(i, { kind: v as Kind })}
                    data={Object.entries(kinds).map(([value, label]) => ({ value, label }))} />
                )}
                <ActionIcon variant="subtle" color="gray" aria-label={`Quitar ${f.name}`} onClick={() => set({ fields: draft.fields.filter((_, j) => j !== i) })}>
                  <IconTrash size={16} />
                </ActionIcon>
              </Group>
              {f.kind === "choice" && (
                <TagsInput mt={6} size="sm" aria-label={`Opciones de ${f.name}`} placeholder="Añadir opción" value={f.options} acceptValueOnBlur
                  splitChars={[","]} enterKeyHint="enter" onChange={(options) => setField(i, { options })} />
              )}
            </Card>
          );
        })}
        <Button size="compact-sm" variant="subtle" color="gray" leftSection={<IconPlus size={14} />} style={{ alignSelf: "flex-start" }}
          onClick={() => set({ fields: [...draft.fields, { name: "", kind: "text", options: [] }] })}>Añadir campo</Button>
      </Stack>
      <Group justify="flex-end">
        {onDelete && <Button variant="subtle" color="red" mr="auto" px="xs" onClick={onDelete}>Borrar</Button>}
        <Button variant="default" onClick={onCancel}>Cancelar</Button>
        <Button color="accent" loading={busy} onClick={submit}
          disabled={!draft.name.trim() || !draft.todo_label.trim() || !draft.done_label.trim() || draft.fields.some((f) => !f.name.trim())}>Guardar</Button>
      </Group>
    </Stack>
  );
}
