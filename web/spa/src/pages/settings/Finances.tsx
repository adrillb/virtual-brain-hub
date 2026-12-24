// Ajustes > Finanzas: alertas de presupuesto, recordatorio de apuntar, categorías (casillas del
// anillo y nombres) y exportar los movimientos en CSV con el formato de Monefy.

import {
  ActionIcon, Button, Card, Checkbox, Group, NumberInput, Select, SimpleGrid, Stack, Switch, Text, TextInput,
} from "@mantine/core";
import { IconDownload, IconPlus, IconX } from "@tabler/icons-react";
import { useEffect, useState } from "react";
import { api } from "../../api";
import { LoadState } from "../../components";
import {
  cacheCategorySettings, type CategorySettings, categoryById, defaultCategoryName, EXPENSE_CATEGORIES,
  INCOME_CATEGORIES, SET_ASIDE_CATEGORIES,
} from "../../money/categories";
import { useApi } from "../../useApi";

interface FinanceSettings {
  settings: {
    budget_alerts: { enabled: boolean; thresholds: number[]; categories: boolean; total: boolean };
    log_reminder: { enabled: boolean; days: number; time: string };
    split_reminder: { enabled: boolean; weekday: number; time: string };
    categories: CategorySettings;
  };
}

// Casillas en el orden del anillo de la app: arriba (4), izquierda (3), derecha (3), abajo (4).
const SLOT_LABELS = [
  ...[1, 2, 3, 4].map((n) => `Arriba ${n}`), ...[1, 2, 3].map((n) => `Izquierda ${n}`),
  ...[1, 2, 3].map((n) => `Derecha ${n}`), ...[1, 2, 3, 4].map((n) => `Abajo ${n}`),
];

const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));

function useSave(reload: () => void) {
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const save = async (patch: object, after?: (r: FinanceSettings) => void) => {
    setBusy(true);
    try {
      const r = await api.post<FinanceSettings>("/api/finances/settings", patch);
      after?.(r);
      setError(null);
      setSaved(true);
    } catch (e) {
      setError(errText(e));
      setSaved(false);
    }
    setBusy(false);
    reload();
  };
  const status = error ? <Text size="sm" c="red">{error}</Text> : saved ? <Text size="sm" c="dimmed">Guardado ✓</Text> : null;
  return { save, busy, status, dirty: () => setSaved(false) };
}

export default function FinanceSettings() {
  const { data, error, loading, reload } = useApi<FinanceSettings>("/api/finances/settings");
  return (
    <Stack gap="lg">
      <Text c="dimmed" size="sm">Avisos de finanzas por Telegram, categorías de la app y copia de tus movimientos.</Text>
      <LoadState loading={loading} error={error} hasData={!!data} />
      {data && (
        <>
          <AlertsCard data={data} reload={reload} />
          <ReminderCard data={data} reload={reload} />
          {data.settings.split_reminder && <SplitCard data={data} reload={reload} />}
          <CategoriesCard data={data} reload={reload} />
        </>
      )}
      <ExportCard />
    </Stack>
  );
}

function AlertsCard({ data, reload }: { data: FinanceSettings; reload: () => void }) {
  const [form, setForm] = useState(data.settings.budget_alerts);
  const { save, busy, status, dirty } = useSave(reload);
  useEffect(() => setForm(data.settings.budget_alerts), [data]);
  const set = (patch: Partial<typeof form>) => {
    setForm({ ...form, ...patch });
    dirty();
  };
  return (
    <Card withBorder radius="lg">
      <Group justify="space-between" mb="xs">
        <Text fw={700}>Alertas de presupuesto</Text>
        <Switch checked={form.enabled} label={form.enabled ? "Activadas" : "Desactivadas"}
          onChange={(e) => set({ enabled: e.currentTarget.checked })} />
      </Group>
      <Stack gap="sm">
        <Text size="sm" c="dimmed">Te aviso por Telegram al llegar a cada porcentaje del presupuesto. Cada aviso llega una vez al mes.</Text>
        <Group gap="xs" align="flex-end">
          {form.thresholds.map((t, i) => (
            <NumberInput key={i} value={t} min={10} max={200} suffix=" %" w={100} disabled={!form.enabled}
              label={i === 0 ? "Avisar al llegar al" : undefined}
              rightSection={form.thresholds.length > 1 ? (
                <ActionIcon size="sm" variant="subtle" color="gray" aria-label="Quitar umbral"
                  onClick={() => set({ thresholds: form.thresholds.filter((_, j) => j !== i) })}><IconX size={14} /></ActionIcon>
              ) : undefined}
              onChange={(v) => set({ thresholds: form.thresholds.map((x, j) => (j === i ? Number(v) || 0 : x)) })} />
          ))}
          {form.thresholds.length < 4 && (
            <ActionIcon variant="light" size="lg" mb={2} disabled={!form.enabled} aria-label="Añadir umbral"
              onClick={() => set({ thresholds: [...form.thresholds, 90] })}><IconPlus size={16} /></ActionIcon>
          )}
        </Group>
        <Group gap="lg">
          <Checkbox label="De cada categoría con presupuesto" checked={form.categories} disabled={!form.enabled}
            onChange={(e) => set({ categories: e.currentTarget.checked })} />
          <Checkbox label="Del total del mes" checked={form.total} disabled={!form.enabled}
            onChange={(e) => set({ total: e.currentTarget.checked })} />
        </Group>
        <Group>
          <Button loading={busy} onClick={() => save({ budget_alerts: form })}>Guardar</Button>
          {status}
        </Group>
      </Stack>
    </Card>
  );
}

function ReminderCard({ data, reload }: { data: FinanceSettings; reload: () => void }) {
  const [form, setForm] = useState(data.settings.log_reminder);
  const { save, busy, status, dirty } = useSave(reload);
  useEffect(() => setForm(data.settings.log_reminder), [data]);
  const set = (patch: Partial<typeof form>) => {
    setForm({ ...form, ...patch });
    dirty();
  };
  return (
    <Card withBorder radius="lg">
      <Group justify="space-between" mb="xs">
        <Text fw={700}>Recordatorio de apuntar</Text>
        <Switch checked={form.enabled} label={form.enabled ? "Activado" : "Desactivado"}
          onChange={(e) => set({ enabled: e.currentTarget.checked })} />
      </Group>
      <Stack gap="sm">
        <Group gap="sm" align="flex-end">
          <NumberInput label="Si llevo sin apuntar (días)" value={form.days} min={1} max={30} w={200} disabled={!form.enabled}
            onChange={(v) => set({ days: Number(v) || 1 })} />
          <TextInput type="time" label="Avisarme a las" value={form.time} w={140} disabled={!form.enabled}
            onChange={(e) => set({ time: e.currentTarget.value })} />
        </Group>
        <Group>
          <Button loading={busy} onClick={() => save({ log_reminder: form })}>Guardar</Button>
          {status}
        </Group>
      </Stack>
    </Card>
  );
}

const WEEKDAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
  .map((label, i) => ({ value: String(i), label }));

function SplitCard({ data, reload }: { data: FinanceSettings; reload: () => void }) {
  const [form, setForm] = useState(data.settings.split_reminder);
  const { save, busy, status, dirty } = useSave(reload);
  useEffect(() => setForm(data.settings.split_reminder), [data]);
  const set = (patch: Partial<typeof form>) => {
    setForm({ ...form, ...patch });
    dirty();
  };
  return (
    <Card withBorder radius="lg">
      <Group justify="space-between" mb="xs">
        <Text fw={700}>Gastos por repartir</Text>
        <Switch checked={form.enabled} label={form.enabled ? "Activado" : "Desactivado"}
          onChange={(e) => set({ enabled: e.currentTarget.checked })} />
      </Group>
      <Stack gap="sm">
        <Text size="sm" c="dimmed">Un mensaje a la semana mientras quede algún gasto sin su cifra final.</Text>
        <Group gap="sm" align="flex-end">
          <Select label="Avisarme el" data={WEEKDAYS} value={String(form.weekday)} allowDeselect={false} w={160}
            disabled={!form.enabled} onChange={(v) => v && set({ weekday: Number(v) })} />
          <TextInput type="time" label="A las" value={form.time} w={140} disabled={!form.enabled}
            onChange={(e) => set({ time: e.currentTarget.value })} />
        </Group>
        <Group>
          <Button loading={busy} onClick={() => save({ split_reminder: form })}>Guardar</Button>
          {status}
        </Group>
      </Stack>
    </Card>
  );
}

function CategoriesCard({ data, reload }: { data: FinanceSettings; reload: () => void }) {
  const [slots, setSlots] = useState(data.settings.categories.slots);
  const [names, setNames] = useState(data.settings.categories.names);
  const { save, busy, status, dirty } = useSave(reload);
  useEffect(() => {
    setSlots(data.settings.categories.slots);
    setNames(data.settings.categories.names);
  }, [data]);

  const label = (id: string) => names[id] || defaultCategoryName(id);
  const options = [{ value: "", label: "— Vacía —" }, ...EXPENSE_CATEGORIES.map((c) => ({ value: c.id, label: label(c.id) }))];
  const hidden = EXPENSE_CATEGORIES.filter((c) => !slots.includes(c.id));

  // Elegir una categoría que ya está en otra casilla las intercambia.
  const choose = (i: number, id: string | null) => {
    const next = [...slots];
    const from = id ? next.indexOf(id) : -1;
    if (from >= 0) next[from] = next[i];
    next[i] = id || null;
    setSlots(next);
    dirty();
  };

  return (
    <Card withBorder radius="lg">
      <Text fw={700}>Categorías</Text>
      <Text size="sm" c="dimmed" mb="sm">
        Qué categoría va en cada casilla alrededor del anillo de la app. Elegir una que ya está en otra casilla las
        intercambia; las que no están en ninguna quedan ocultas al apuntar (sus movimientos se siguen viendo).
      </Text>
      <SimpleGrid cols={{ base: 2, sm: 4 }} spacing="xs" verticalSpacing="xs">
        {slots.map((id, i) => {
          const cat = id ? categoryById(id) : undefined;
          return (
            <Select key={i} size="xs" label={SLOT_LABELS[i]} data={options} value={id ?? ""} allowDeselect={false}
              leftSection={cat ? <cat.icon size={16} color={cat.color} /> : undefined}
              onChange={(v) => choose(i, v || null)} />
          );
        })}
      </SimpleGrid>
      <Text size="sm" c="dimmed" mt="xs">
        {hidden.length ? `Ocultas: ${hidden.map((c) => label(c.id)).join(", ")}.` : "Todas las categorías de gasto están visibles."}
      </Text>

      <Text fw={600} mt="lg" mb={4}>Nombres</Text>
      <Text size="sm" c="dimmed" mb="xs">Vacío = el nombre de siempre. El bot entiende los dos.</Text>
      <SimpleGrid cols={{ base: 1, xs: 2, sm: 3 }} spacing="xs" verticalSpacing="xs">
        {[...EXPENSE_CATEGORIES, ...INCOME_CATEGORIES, ...SET_ASIDE_CATEGORIES].map((c) => (
          <TextInput key={c.id} size="xs" value={names[c.id] ?? ""} placeholder={defaultCategoryName(c.id)} maxLength={30}
            leftSection={<c.icon size={16} color={c.color} />} aria-label={`Nombre de ${defaultCategoryName(c.id)}`}
            onChange={(e) => {
              setNames({ ...names, [c.id]: e.currentTarget.value });
              dirty();
            }} />
        ))}
      </SimpleGrid>
      <Group mt="md">
        <Button loading={busy}
          onClick={() => save({ categories: { slots, names } }, (r) => cacheCategorySettings(r.settings.categories))}>
          Guardar
        </Button>
        {status}
      </Group>
    </Card>
  );
}

function ExportCard() {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const download = async () => {
    setBusy(true);
    try {
      const r = await api.get<{ csv: string; filename: string; count: number }>("/api/finances/export/monefy");
      const url = URL.createObjectURL(new Blob([r.csv], { type: "text/csv;charset=utf-8" }));
      const a = Object.assign(document.createElement("a"), { href: url, download: r.filename });
      a.click();
      URL.revokeObjectURL(url);
      setMsg(`${r.count} movimientos exportados.`);
    } catch (e) {
      setMsg(errText(e));
    }
    setBusy(false);
  };
  return (
    <Card withBorder radius="lg">
      <Text fw={700} mb={4}>Exportar movimientos</Text>
      <Text size="sm" c="dimmed" mb="sm">Todos tus movimientos en un CSV con el mismo formato que exporta Monefy.</Text>
      <Group>
        <Button variant="light" leftSection={<IconDownload size={16} />} loading={busy} onClick={download}>Descargar CSV</Button>
        {msg && <Text size="sm" c="dimmed">{msg}</Text>}
      </Group>
    </Card>
  );
}
