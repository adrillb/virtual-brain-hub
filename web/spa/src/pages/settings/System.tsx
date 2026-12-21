// Ajustes > Sistema: vigilancia de la Pi. Avisa por Telegram cuando algo va mal y cuando se arregla.

import { Alert, Badge, Button, Card, Checkbox, Group, NumberInput, Stack, Switch, Text, TextInput } from "@mantine/core";
import { IconDatabaseExport, IconSend } from "@tabler/icons-react";
import { type ReactNode, useEffect, useState } from "react";
import { api } from "../../api";
import { LoadState } from "../../components";
import { useApi } from "../../useApi";

interface WatchdogSettings {
  services: { enabled: boolean; minutes: number };
  temperature: { enabled: boolean; max_c: number };
  disk: { enabled: boolean; max_pct: number };
  memory: { enabled: boolean; min_available_pct: number };
  bot_cost: { enabled: boolean; max_eur: number };
  backups: { enabled: boolean };
}

interface WatchdogStatus {
  settings: WatchdogSettings;
  limits: Record<string, [number, number]>;
  enabled: boolean;
  readings: { temperature_c?: number | null; disk_pct?: number | null; memory_available_pct?: number | null; bot_cost_eur?: number | null };
  active: string[];
  down: string[];
}

type Key = keyof WatchdogSettings;
const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));

export default function SystemSettings() {
  const { data, error, loading, reload } = useApi<WatchdogStatus>("/api/watchdog", 30_000);
  const [form, setForm] = useState<WatchdogSettings | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [touched, setTouched] = useState(false);
  useEffect(() => {
    if (data && !touched) setForm(data.settings);
  }, [data, touched]);

  const set = <K extends Key>(key: K, patch: Partial<WatchdogSettings[K]>) => {
    if (!form) return;
    setForm({ ...form, [key]: { ...form[key], ...patch } });
    setTouched(true);
    setStatus(null);
  };
  const save = async () => {
    if (!form) return;
    setBusy(true);
    try {
      await api.post("/api/watchdog", form);
      setStatus({ ok: true, text: "Guardado ✓" });
      setTouched(false);
      reload();
    } catch (e) {
      setStatus({ ok: false, text: errText(e) });
    }
    setBusy(false);
  };
  const test = async () => {
    try {
      await api.post("/api/watchdog/test");
      setStatus({ ok: true, text: "Aviso de prueba enviado. Míralo en Telegram." });
    } catch (e) {
      setStatus({ ok: false, text: errText(e) });
    }
  };

  const r = data?.readings ?? {};
  const lim = (k: string) => data?.limits[k] ?? [0, 1000];

  return (
    <Stack gap="lg">
      <Text c="dimmed" size="sm">
        La Pi se vigila sola cada 30 segundos y te avisa por Telegram cuando algo va mal y cuando se arregla.
      </Text>
      <LoadState loading={loading} error={error} hasData={!!data} />
      {data && !data.enabled && (
        <Alert color="yellow" variant="light">La vigilancia está apagada en la configuración de la Pi (WEB_WATCHDOG=0).</Alert>
      )}
      {data && (
        <Card withBorder radius="lg">
          <Group justify="space-between">
            <Text fw={700}>Ahora mismo</Text>
            {data.active.length
              ? <Group gap={6}>{data.active.map((a) => <Badge key={a} color="red" variant="light">{a}</Badge>)}</Group>
              : <Badge color="green" variant="light">Todo bien</Badge>}
          </Group>
          <Text size="sm" c="dimmed" mt={6}>
            {[r.temperature_c != null && `${Math.round(r.temperature_c)} °C`, r.disk_pct != null && `disco al ${r.disk_pct} %`,
              r.memory_available_pct != null && `${r.memory_available_pct} % de memoria libre`,
              r.bot_cost_eur != null && `bot: ${r.bot_cost_eur.toFixed(2)} € este mes`].filter(Boolean).join(" · ") || "Aún sin lecturas (la primera, a los 20 s de arrancar)."}
          </Text>
        </Card>
      )}
      <BackupsCard />
      {form && data && (
        <Card withBorder radius="lg">
          <Text fw={700}>Vigilancia</Text>
          <Stack gap="md">
            <Rule label="Servicio caído" enabled={form.services.enabled} onToggle={(v) => set("services", { enabled: v })}
              hint="Aviso si un servicio no responde, y otro cuando vuelve.">
              <NumberInput label="Tras (min)" w={120} value={form.services.minutes} min={lim("services.minutes")[0]}
                max={lim("services.minutes")[1]} disabled={!form.services.enabled}
                onChange={(v) => set("services", { minutes: Number(v) || 1 })} />
            </Rule>
            <Rule label="Temperatura" enabled={form.temperature.enabled} onToggle={(v) => set("temperature", { enabled: v })}
              hint="Aviso al pasar del umbral y cuando baja 5 °C.">
              <NumberInput label="Más de" suffix=" °C" w={120} value={form.temperature.max_c} min={lim("temperature.max_c")[0]}
                max={lim("temperature.max_c")[1]} disabled={!form.temperature.enabled}
                onChange={(v) => set("temperature", { max_c: Number(v) || 75 })} />
            </Rule>
            <Rule label="Disco" enabled={form.disk.enabled} onToggle={(v) => set("disk", { enabled: v })}
              hint="Aviso si el disco se llena.">
              <NumberInput label="Más del" suffix=" %" w={120} value={form.disk.max_pct} min={lim("disk.max_pct")[0]}
                max={lim("disk.max_pct")[1]} disabled={!form.disk.enabled}
                onChange={(v) => set("disk", { max_pct: Number(v) || 90 })} />
            </Rule>
            <Rule label="Memoria" enabled={form.memory.enabled} onToggle={(v) => set("memory", { enabled: v })}
              hint="Aviso si queda poca memoria libre.">
              <NumberInput label="Menos del" suffix=" % libre" w={150} value={form.memory.min_available_pct}
                min={lim("memory.min_available_pct")[0]} max={lim("memory.min_available_pct")[1]} disabled={!form.memory.enabled}
                onChange={(v) => set("memory", { min_available_pct: Number(v) || 10 })} />
            </Rule>
            <Rule label="Gasto del bot" enabled={form.bot_cost.enabled} onToggle={(v) => set("bot_cost", { enabled: v })}
              hint="Coste estimado de OpenAI en el mes. Un aviso al mes como mucho.">
              <NumberInput label="Más de" suffix=" €" w={120} value={form.bot_cost.max_eur} min={lim("bot_cost.max_eur")[0]}
                max={lim("bot_cost.max_eur")[1]} step={1} decimalScale={2} disabled={!form.bot_cost.enabled}
                onChange={(v) => set("bot_cost", { max_eur: Number(v) || 5 })} />
            </Rule>
            <Rule label="Copias de seguridad" enabled={form.backups.enabled} onToggle={(v) => set("backups", { enabled: v })}
              hint="Aviso si una copia falla o si la última buena tiene más de 26 h.">
              <span />
            </Rule>
            <Group>
              <Button onClick={save} loading={busy}>Guardar</Button>
              <Button variant="light" leftSection={<IconSend size={16} />} onClick={test}>Enviar aviso de prueba</Button>
              {status && <Text size="sm" c={status.ok ? "dimmed" : "red"}>{status.text}</Text>}
            </Group>
            <Text size="xs" c="dimmed">Si el que se cae es el propio bot, el aviso no puede llegar hasta que vuelva.</Text>
          </Stack>
        </Card>
      )}
    </Stack>
  );
}

function Rule({ label, hint, enabled, onToggle, children }: {
  label: string; hint: string; enabled: boolean; onToggle: (v: boolean) => void; children: ReactNode;
}) {
  return (
    <Group justify="space-between" align="flex-end" wrap="wrap" gap="sm">
      <div style={{ flex: "1 1 220px" }}>
        <Switch checked={enabled} onChange={(e) => onToggle(e.currentTarget.checked)} label={<Text fw={600}>{label}</Text>} />
        <Text size="xs" c="dimmed" ml={54}>{hint}</Text>
      </div>
      {children}
    </Group>
  );
}

// --- Copias de seguridad (backups-svc) -----------------------------------------------------------

interface BackupRecord {
  ok: boolean;
  at: string;
  reason: string;
  file?: string;
  bytes?: number;
  error?: string;
  counts?: Record<string, number | null>;
  channel?: { ok: boolean; message_id?: number; error?: string };
}

interface BackupStatus {
  settings: { time: string; channel: boolean };
  last: BackupRecord | null;
  last_ok_at: string | null;
  next_run: string;
  files: { file: string; bytes: number; at: string }[];
  total_bytes: number;
  channel_configured: boolean;
  channel_count: number;
  key_configured: boolean;
}

const REASONS: Record<string, string> = { daily: "diaria", manual: "manual", "pre-deploy": "antes de desplegar" };
const kb = (b: number) => (b < 1024 * 1024 ? `${Math.max(1, Math.round(b / 1024))} KB` : `${(b / 1024 / 1024).toFixed(1)} MB`);
const fmtWhen = (iso: string) => {
  const d = new Date(iso);
  return d.toLocaleString("es-ES", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
};

function BackupsCard() {
  const { data, error, loading, reload } = useApi<BackupStatus>("/api/backups/status", 60_000);
  const [time, setTime] = useState("03:30");
  const [running, setRunning] = useState(false);
  const [toChannel, setToChannel] = useState(true);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [showFiles, setShowFiles] = useState(false);
  useEffect(() => {
    if (data) setTime(data.settings.time);
  }, [data]);

  const saveSettings = async (patch: object) => {
    try {
      await api.post("/api/backups/settings", patch);
      setMsg({ ok: true, text: "Guardado ✓" });
    } catch (e) {
      setMsg({ ok: false, text: errText(e) });
    }
    reload();
  };
  const runNow = async () => {
    setRunning(true);
    setMsg(null);
    try {
      const r = await api.post<{ record: BackupRecord }>("/api/backups/run", { channel: toChannel });
      const rec = r.record;
      setMsg(rec.ok
        ? { ok: true, text: `Copia hecha (${kb(rec.bytes ?? 0)})${rec.channel ? (rec.channel.ok ? " y subida al canal" : `; no se pudo subir al canal: ${rec.channel.error}`) : ""}.` }
        : { ok: false, text: `La copia ha fallado: ${rec.error}` });
    } catch (e) {
      setMsg({ ok: false, text: errText(e) });
    }
    setRunning(false);
    reload();
  };

  const last = data?.last;
  return (
    <Card withBorder radius="lg">
      <Group justify="space-between" mb="xs">
        <Text fw={700}>Copias de seguridad</Text>
        {last && (last.ok ? <Badge color="green" variant="light">Al día</Badge> : <Badge color="red" variant="light">Última fallida</Badge>)}
      </Group>
      <LoadState loading={loading} error={error} hasData={!!data} />
      {data && (
        <Stack gap="sm">
          {!data.key_configured && (
            <Alert color="yellow" variant="light">Falta la clave de cifrado (BACKUP_PUBLIC_KEY): sin ella no se hacen copias.</Alert>
          )}
          <Text size="sm">
            {last
              ? last.ok
                ? <>Última: {fmtWhen(last.at)} ({REASONS[last.reason] ?? last.reason}) · {kb(last.bytes ?? 0)}
                  {last.counts?.movimientos != null && ` · ${last.counts.movimientos} movimientos, ${last.counts.todos_total} ToDos`}
                  {last.channel && (last.channel.ok ? " · en el canal ✓" : " · no llegó al canal")}</>
                : <Text span c="red">Última, {fmtWhen(last.at)}: {last.error}</Text>
              : "Aún no hay ninguna copia."}
          </Text>
          {last && !last.ok && data.last_ok_at && <Text size="sm" c="dimmed">Última buena: {fmtWhen(data.last_ok_at)}</Text>}
          <Text size="sm" c="dimmed">
            Próxima: {fmtWhen(data.next_run)} · En la Pi: {data.files.length} copias ({kb(data.total_bytes)})
            {data.channel_configured && data.settings.channel && ` · En el canal: ${data.channel_count}`}
          </Text>
          <Group gap="sm" align="flex-end">
            <TextInput type="time" label="Copia diaria a las" value={time} w={150} onChange={(e) => setTime(e.currentTarget.value)} />
            <Button variant="default" disabled={time === data.settings.time} onClick={() => saveSettings({ time })}>Guardar hora</Button>
          </Group>
          <Switch checked={data.settings.channel} disabled={!data.channel_configured}
            onChange={(e) => saveSettings({ channel: e.currentTarget.checked })}
            label="Subir la copia diaria al canal privado de Telegram" />
          <Group gap="sm">
            <Button leftSection={<IconDatabaseExport size={16} />} loading={running} disabled={!data.key_configured} onClick={runNow}>
              Copia ahora
            </Button>
            <Checkbox label="También al canal" checked={toChannel} disabled={!data.channel_configured || !data.settings.channel}
              onChange={(e) => setToChannel(e.currentTarget.checked)} />
          </Group>
          {msg && <Text size="sm" c={msg.ok ? "dimmed" : "red"}>{msg.text}</Text>}
          {data.files.length > 0 && (
            <>
              <Button variant="subtle" size="compact-sm" w="fit-content" onClick={() => setShowFiles((v) => !v)}>
                {showFiles ? "Ocultar" : "Ver"} copias en la Pi
              </Button>
              {showFiles && (
                <Stack gap={2}>
                  {data.files.map((f) => (
                    <Text key={f.file} size="xs" c="dimmed" ff="monospace">{f.file} · {kb(f.bytes)}</Text>
                  ))}
                </Stack>
              )}
            </>
          )}
          <Text size="xs" c="dimmed">
            Cifradas: solo se abren con tu clave privada. En la Pi se guardan 7 diarias, 4 semanales y 12 mensuales.
          </Text>
        </Stack>
      )}
    </Card>
  );
}
