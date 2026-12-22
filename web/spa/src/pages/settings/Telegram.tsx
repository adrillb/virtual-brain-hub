// Ajustes > Telegram: resumen diario (tasks-svc), repaso de Objetivos y avisos urgentes (todos-svc).
// Cada servicio guarda los suyos; los cambios valen al momento, sin reiniciar nada.

import {
  Alert, Button, Card, Checkbox, Group, NumberInput, SegmentedControl, Stack, Switch, Text, TextInput,
} from "@mantine/core";
import { IconSend } from "@tabler/icons-react";
import { useEffect, useState } from "react";
import { api } from "../../api";
import { LoadState } from "../../components";
import { useApi } from "../../useApi";

type Blocks = Record<"todos_today" | "todos_tomorrow" | "todos_overdue" | "meistertask" | "finances", boolean>;

interface SummarySettings {
  settings: { enabled: boolean; time: string; blocks: Blocks };
  blocks: Record<keyof Blocks, string>;
  next_run: string | null;
}

export interface TodoSettings {
  settings: {
    review_enabled: boolean;
    review_frequency: "weekly" | "biweekly" | "monthly" | "quarterly";
    review_next_at: string | null;
    nag_minutes: number;
    nag_max_hours: number;
    notify_today: boolean;
    default_horizon: string;
  };
  review_frequencies: Record<string, string>;
  horizons: Record<string, string>;
}

const FREQ_TEXT: Record<string, string> = {
  weekly: "cada semana", biweekly: "cada dos semanas", monthly: "cada mes", quarterly: "cada tres meses",
};
const LONG_DAY = new Intl.DateTimeFormat("es-ES", { weekday: "long", day: "numeric", month: "long", year: "numeric" });

export function whenLong(at: string | null): string {
  if (!at) return "—";
  const [d, t] = at.split("T");
  const [y, m, day] = d.split("-").map(Number);
  return `${LONG_DAY.format(new Date(y, m - 1, day))} a las ${t}`;
}

const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));

export default function TelegramSettings() {
  return (
    <Stack gap="lg">
      <Text c="dimmed" size="sm">Qué te manda el bot y cuándo. Los cambios valen al momento.</Text>
      <SummaryCard />
      <ReviewCard />
      <UrgentCard />
    </Stack>
  );
}

function Saved({ error, saved }: { error: string | null; saved: boolean }) {
  if (error) return <Text size="sm" c="red">{error}</Text>;
  return saved ? <Text size="sm" c="dimmed">Guardado ✓</Text> : null;
}

function SummaryCard() {
  const { data, error, loading, reload } = useApi<SummarySettings>("/api/tasks/settings");
  const [form, setForm] = useState<SummarySettings["settings"] | null>(null);
  const [busy, setBusy] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [sent, setSent] = useState<string | null>(null);
  useEffect(() => {
    if (data) setForm(data.settings);
  }, [data]);

  const save = async () => {
    if (!form) return;
    setBusy(true);
    try {
      await api.post("/api/tasks/settings", form);
      setSaveError(null);
      setSaved(true);
      reload();
    } catch (e) {
      setSaveError(errText(e));
    }
    setBusy(false);
  };
  const sendNow = async () => {
    try {
      await api.post("/api/tasks/daily-summary/send");
      setSent("Enviado. Míralo en Telegram.");
    } catch (e) {
      setSent(errText(e));
    }
  };

  return (
    <Card withBorder radius="lg">
      <Group justify="space-between" mb="xs">
        <Text fw={700}>Resumen diario</Text>
        {form && <Switch checked={form.enabled} onChange={(e) => { setForm({ ...form, enabled: e.currentTarget.checked }); setSaved(false); }}
          label={form.enabled ? "Activado" : "Desactivado"} />}
      </Group>
      <LoadState loading={loading} error={error} hasData={!!data} />
      {form && data && (
        <Stack gap="sm">
          <TextInput type="time" label="Hora" value={form.time} w={140} disabled={!form.enabled}
            onChange={(e) => { setForm({ ...form, time: e.currentTarget.value }); setSaved(false); }} />
          <div>
            <Text size="sm" fw={500} mb={4}>Qué incluye</Text>
            <Stack gap={6}>
              {(Object.keys(data.blocks) as (keyof Blocks)[]).map((k) => (
                <Checkbox key={k} label={data.blocks[k]} checked={form.blocks[k]} disabled={!form.enabled}
                  onChange={(e) => { setForm({ ...form, blocks: { ...form.blocks, [k]: e.currentTarget.checked } }); setSaved(false); }} />
              ))}
            </Stack>
          </div>
          <Text size="sm" c="dimmed">
            {data.settings.enabled && data.next_run ? `Próximo: ${whenLong(data.next_run)}.` : "No se enviará hasta que lo actives."}
          </Text>
          <Group>
            <Button onClick={save} loading={busy}>Guardar</Button>
            <Button variant="light" leftSection={<IconSend size={16} />} onClick={sendNow}>Enviar ahora</Button>
            <Saved error={saveError} saved={saved} />
          </Group>
          {sent && <Alert variant="light" withCloseButton onClose={() => setSent(null)}>{sent}</Alert>}
        </Stack>
      )}
    </Card>
  );
}

export function useTodoSettings() {
  return useApi<TodoSettings>("/api/todos/settings");
}

// Guarda solo los campos dados en todos-svc; devuelve un mensaje de error o null.
export async function saveTodoSettings(patch: Partial<TodoSettings["settings"]>): Promise<string | null> {
  try {
    await api.post("/api/todos/settings", patch);
    return null;
  } catch (e) {
    return errText(e);
  }
}

function ReviewCard() {
  const { data, error, loading, reload } = useTodoSettings();
  const [enabled, setEnabled] = useState(false);
  const [freq, setFreq] = useState("monthly");
  const [day, setDay] = useState("");
  const [time, setTime] = useState("10:00");
  const [busy, setBusy] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    if (!data) return;
    const s = data.settings;
    setEnabled(s.review_enabled);
    setFreq(s.review_frequency);
    if (s.review_next_at) {
      setDay(s.review_next_at.slice(0, 10));
      setTime(s.review_next_at.slice(11, 16));
    }
  }, [data]);
  const dirty = () => setSaved(false);

  const save = async () => {
    if (!data) return;
    setBusy(true);
    const s = data.settings;
    const next = day && time ? `${day} ${time}` : null;
    const patch: Partial<TodoSettings["settings"]> = { review_enabled: enabled, review_frequency: freq as TodoSettings["settings"]["review_frequency"] };
    // La fecha solo se envía si cambia (si no, una ya pasada daría error).
    if (next && next.replace(" ", "T") !== s.review_next_at) patch.review_next_at = next;
    const err = await saveTodoSettings(patch);
    setSaveError(err);
    setSaved(!err);
    setBusy(false);
    reload();
  };

  return (
    <Card withBorder radius="lg">
      <Group justify="space-between" mb="xs">
        <Text fw={700}>Repaso de Objetivos y ToDos a largo plazo</Text>
        <Switch checked={enabled} onChange={(e) => { setEnabled(e.currentTarget.checked); dirty(); }}
          label={enabled ? "Activado" : "Desactivado"} />
      </Group>
      <LoadState loading={loading} error={error} hasData={!!data} />
      {data && (
        <Stack gap="sm">
          <SegmentedControl value={freq} disabled={!enabled} onChange={(v) => { setFreq(v); dirty(); }}
            data={Object.entries(data.review_frequencies).map(([value, label]) => ({ value, label }))} />
          <Group gap="sm" align="flex-end">
            <TextInput type="date" label="Próximo envío" value={day} disabled={!enabled}
              onChange={(e) => { setDay(e.currentTarget.value); dirty(); }} />
            <TextInput type="time" label="Hora" value={time} w={120} disabled={!enabled}
              onChange={(e) => { setTime(e.currentTarget.value); dirty(); }} />
          </Group>
          <Text size="sm" c="dimmed">
            {data.settings.review_enabled && data.settings.review_next_at
              ? `Próximo: ${whenLong(data.settings.review_next_at)}; después, ${FREQ_TEXT[data.settings.review_frequency]}.`
              : "Desactivado: no se enviará."}
          </Text>
          <Group>
            <Button onClick={save} loading={busy}>Guardar</Button>
            <Saved error={saveError} saved={saved} />
          </Group>
        </Stack>
      )}
    </Card>
  );
}

function UrgentCard() {
  const { data, error, loading, reload } = useTodoSettings();
  const [minutes, setMinutes] = useState<number | string>(10);
  const [hours, setHours] = useState<number | string>(12);
  const [busy, setBusy] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    if (!data) return;
    setMinutes(data.settings.nag_minutes);
    setHours(data.settings.nag_max_hours);
  }, [data]);

  const save = async () => {
    setBusy(true);
    const err = await saveTodoSettings({ nag_minutes: Number(minutes), nag_max_hours: Number(hours) });
    setSaveError(err);
    setSaved(!err);
    setBusy(false);
    reload();
  };

  return (
    <Card withBorder radius="lg">
      <Text fw={700} mb="xs">Avisos urgentes</Text>
      <LoadState loading={loading} error={error} hasData={!!data} />
      {data && (
        <Stack gap="sm">
          <Text size="sm" c="dimmed">Un aviso urgente se repite hasta que lo confirmas en Telegram.</Text>
          <Group gap="sm">
            <NumberInput label="Repetir cada (min)" value={minutes} min={1} max={240} w={170}
              onChange={(v) => { setMinutes(v); setSaved(false); }} />
            <NumberInput label="Durante como mucho (h)" value={hours} min={0.5} max={48} step={0.5} decimalScale={1} w={190}
              onChange={(v) => { setHours(v); setSaved(false); }} />
          </Group>
          <Group>
            <Button onClick={save} loading={busy}>Guardar</Button>
            <Saved error={saveError} saved={saved} />
          </Group>
        </Stack>
      )}
    </Card>
  );
}
