// Ajustes > Copias de seguridad (backups-svc): estado, hora de la diaria, canal de Telegram y copia manual.
// Los avisos de copia fallida o retrasada se activan en Ajustes > Sistema.

import { Alert, Badge, Button, Card, Checkbox, Group, Stack, Switch, Text, TextInput } from "@mantine/core";
import { IconDatabaseExport } from "@tabler/icons-react";
import { useEffect, useState } from "react";
import { api } from "../../api";
import { LoadState } from "../../components";
import { useApi } from "../../useApi";
import SdImage from "./SdImage";

const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));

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

export default function BackupsSettings() {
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
    <Stack>
      <Card withBorder radius="lg">
        <Group justify="space-between" mb="xs">
          <Text fw={700}>Estado</Text>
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
              Cifradas: solo se abren con tu clave privada. En la Pi se guardan todas las de las últimas 48 horas y, de antes, 7 diarias, 4 semanales y 12 mensuales.
            </Text>
          </Stack>
        )}
      </Card>
      <SdImage />
    </Stack>
  );
}
