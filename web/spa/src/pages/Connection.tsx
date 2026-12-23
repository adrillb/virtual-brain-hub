// Sistema: historial de la conexión de la Pi. El gateway mide cada minuto cuánto tardan en responder
// internet y el router; aquí se ve la línea en el tiempo, los cortes en rojo y de quién fue la culpa.

import { LineChart } from "@mantine/charts";
import { Badge, Card, Group, SegmentedControl, SimpleGrid, Stack, Text } from "@mantine/core";
import { useMemo, useState } from "react";
import { LoadState } from "../components";
import { useApi } from "../useApi";

interface NetworkHistory {
  hours: number;
  step_minutes: number;
  points: { at: number; net_ms: number | null; router_ms: number | null; loss: number | null; cut: number }[];
  net_ms: number | null;
  router_ms: number | null;
  up_pct: number | null;
  loss_pct: number | null;
  minutes: number;
  cuts: { start: number; minutes: number; cause: "wifi" | "internet" }[];
  cuts_total: number;
}

const RANGES = [
  { value: "1", label: "1 h" },
  { value: "6", label: "6 h" },
  { value: "12", label: "12 h" },
  { value: "24", label: "24 h" },
  { value: "168", label: "7 d" },
  { value: "720", label: "30 d" },
];
const SHOWN_CUTS = 5;
const NET = "Internet";
const ROUTER = "Router";

const num = (n: number, digits = 0) => n.toLocaleString("es-ES", { maximumFractionDigits: digits });
const timeFmt = new Intl.DateTimeFormat("es-ES", { hour: "2-digit", minute: "2-digit" });
const dayTimeFmt = new Intl.DateTimeFormat("es-ES", { weekday: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
const dayFmt = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short" });
const cutFmt = new Intl.DateTimeFormat("es-ES", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

function duration(minutes: number): string {
  if (minutes < 60) return `${minutes} min`;
  const h = Math.floor(minutes / 60);
  return minutes % 60 ? `${h} h ${minutes % 60} min` : `${h} h`;
}

export default function ConnectionCard() {
  const [hours, setHours] = useState("24");
  const { data, error, loading } = useApi<NetworkHistory>(`/api/network?hours=${hours}`, 60_000);
  const [allCuts, setAllCuts] = useState(false);

  const rows = useMemo(() => (data?.points ?? []).map((p) => ({
    at: p.at, [NET]: p.net_ms, [ROUTER]: p.router_ms,
  })), [data]);
  // Un pico aislado no debe aplastar el resto de la línea: el eje llega hasta donde está casi todo.
  const top = useMemo(() => {
    const values = (data?.points ?? []).flatMap((p) => [p.net_ms, p.router_ms]).filter((v): v is number => v !== null)
      .sort((a, b) => a - b);
    if (!values.length) return 50;
    return Math.max(50, Math.ceil(Math.min(values[values.length - 1], values[Math.floor(values.length * 0.98)] * 2) / 25) * 25);
  }, [data]);
  const cuts = (data?.points ?? []).filter((p) => p.cut > 0);
  const tick = (at: number) => (data && data.hours > 168 ? dayFmt : data && data.hours > 24 ? dayTimeFmt : timeFmt).format(at * 1000);

  return (
    <Card withBorder>
      <Group justify="space-between" mb="xs">
        <Text fw={600}>Conexión a internet</Text>
        <SegmentedControl size="xs" data={RANGES} value={hours} onChange={setHours} />
      </Group>
      <LoadState loading={loading} error={error} hasData={!!data} />
      {data && data.minutes === 0 && (
        <Text size="sm" c="dimmed">Aún no hay medidas: la Pi toma una cada minuto.</Text>
      )}
      {data && data.minutes > 0 && (
        <Stack gap="sm">
          <SimpleGrid cols={3} spacing="xs">
            <Fact label="Con conexión" value={`${num(data.up_pct!, 1)} %`} />
            <Fact label="Respuesta" value={data.net_ms === null ? "—" : `${num(data.net_ms)} ms`} />
            <Fact label="Cortes" value={num(data.cuts_total)} bad={data.cuts_total > 0} />
          </SimpleGrid>
          <div data-no-swipe>
            <LineChart h={240} data={rows} dataKey="at" curveType="linear" strokeWidth={2} withDots={false}
              connectNulls={false} tickLine="none" gridAxis="y" tooltipAnimationDuration={150}
              series={[{ name: NET, color: "indigo.6" }, { name: ROUTER, color: "cyan.5" }]}
              referenceLines={cuts.map((c) => ({ x: c.at, color: "red.6" }))}
              xAxisProps={{ tickFormatter: tick, minTickGap: 40 }}
              yAxisProps={{ domain: [0, top], allowDataOverflow: true, width: 44 }} unit=" ms"
              tooltipProps={{ labelFormatter: (at) => (Number(at) ? cutFmt.format(Number(at) * 1000) : "") /* sin punto señalado llega vacío */ }}
              withLegend legendProps={{ verticalAlign: "top", height: 32 }} />
          </div>
          <Text size="xs" c="dimmed">
            Milisegundos que tardan en responder internet y tu router: cuanto más bajo, mejor.
            {cuts.length > 0 && " Las rayas rojas son cortes."} Un hueco sin línea es que la Pi estaba apagada o sin medir.
          </Text>
          {data.cuts.length > 0 && (
            <Stack gap={4}>
              <Text size="sm" fw={600}>Cortes</Text>
              {data.cuts.slice(0, allCuts ? undefined : SHOWN_CUTS).map((c) => (
                <Group key={c.start} justify="space-between" gap="xs" wrap="nowrap">
                  <Text size="sm">{cutFmt.format(c.start * 1000)} · {duration(c.minutes)}</Text>
                  <Badge variant="light" color={c.cause === "wifi" ? "orange" : "red"} style={{ textTransform: "none", flex: "none" }}>
                    {c.cause === "wifi" ? "Wifi de la Pi" : "Internet de casa"}
                  </Badge>
                </Group>
              ))}
              {data.cuts.length > SHOWN_CUTS && (
                <Text size="xs" c="accent" style={{ cursor: "pointer" }} role="button" onClick={() => setAllCuts((v) => !v)}>
                  {allCuts ? "Ver menos" : `Ver ${data.cuts.length} cortes`}
                </Text>
              )}
            </Stack>
          )}
        </Stack>
      )}
    </Card>
  );
}

function Fact({ label, value, bad }: { label: string; value: string; bad?: boolean }) {
  return (
    <div>
      <Text size="xs" c="dimmed">{label}</Text>
      <Text fw={700} fz="lg" c={bad ? "red.7" : undefined}>{value}</Text>
    </div>
  );
}
