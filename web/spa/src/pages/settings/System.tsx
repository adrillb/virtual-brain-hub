// Ajustes > Sistema: vigilancia de la Pi. Avisa por Telegram cuando algo va mal y cuando se arregla.

import { Alert, Badge, Button, Card, Group, NumberInput, Stack, Switch, Text } from "@mantine/core";
import { IconSend } from "@tabler/icons-react";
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
  reboots: { enabled: boolean };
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
            <Rule label="Reinicios de la Pi" enabled={form.reboots.enabled} onToggle={(v) => set("reboots", { enabled: v })}
              hint="Un aviso cuando vuelve a encenderse. Dice si se apagó de golpe, por ejemplo por un corte de luz, y cuánto estuvo apagada.">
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
