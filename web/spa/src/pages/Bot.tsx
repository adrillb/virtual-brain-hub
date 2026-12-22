import { BarChart } from "@mantine/charts";
import { Alert, Badge, Card, Group, SegmentedControl, SimpleGrid, Stack, Table, Text, Title } from "@mantine/core";
import { IconAlertTriangle } from "@tabler/icons-react";
import { type ReactNode, useState } from "react";
import type { BotActivity, OpenAIUsage } from "../api";
import { LoadState, StatCard } from "../components";
import { formatCost, formatDateTime, formatEur, formatNumber, formatShortDay } from "../format";
import { useApi } from "../useApi";

export default function BotPage() {
  const [days, setDays] = useState("30");
  const { data, error, loading } = useApi<BotActivity>(`/api/bot/activity?days=${days}`);
  const openai = useApi<OpenAIUsage>(`/api/bot/openai-usage?days=${days}`);
  // Mientras carga no se enseña la estimación, para que no parpadee; si falla o no hay clave, sí.
  const estimate = openai.data ? !openai.data.configured : !!openai.error;

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={3}>Actividad del bot</Title>
        <SegmentedControl
          size="xs"
          value={days}
          onChange={setDays}
          data={[
            { value: "7", label: "7 días" },
            { value: "30", label: "30 días" },
            { value: "90", label: "90 días" },
          ]}
        />
      </Group>
      <LoadState loading={loading} error={error} hasData={!!data} />
      {data && <BotView data={data} estimate={estimate}>
        {openai.error && (
          <Alert color="yellow" variant="light" icon={<IconAlertTriangle size={18} />} title="Sin datos de consumo de OpenAI">
            {openai.error}. Mientras tanto se muestra la estimación del bot.
          </Alert>
        )}
        {openai.data?.configured && <OpenAIView data={openai.data} />}
      </BotView>}
    </Stack>
  );
}

function BotView({ data, estimate, children }: { data: BotActivity; estimate: boolean; children: ReactNode }) {
  const { totals } = data;
  const chartData = data.days.map((d) => ({ ...d, label: formatShortDay(d.date) }));

  return (
    <>
      <SimpleGrid cols={{ base: 2, sm: estimate ? 4 : 2 }}>
        <StatCard label="Mensajes" value={formatNumber(totals.messages)} hint={`${totals.voice} de voz`} />
        {estimate && <StatCard
          label="Coste estimado"
          value={formatEur(totals.cost_eur)}
          hint={`${formatEur(data.price_eur_per_1m.input)} / ${formatEur(data.price_eur_per_1m.output)} por millón`}
        />}
        {estimate && <StatCard
          label="Tokens"
          value={formatNumber(totals.prompt_tokens + totals.completion_tokens)}
          hint={`${formatNumber(totals.prompt_tokens)} entrada · ${formatNumber(totals.completion_tokens)} salida`}
        />}
        <StatCard label="Errores" value={totals.errors} color={totals.errors ? "red" : undefined} />
      </SimpleGrid>

      {children}

      {/* Dos gráficas separadas: mensajes y coste tienen escalas distintas (nunca doble eje). */}
      <SimpleGrid cols={{ base: 1, md: estimate ? 2 : 1 }}>
        <Card withBorder>
          <Text fw={600} mb="sm">
            Mensajes por día
          </Text>
          <BarChart
            h={220}
            data={chartData}
            dataKey="label"
            series={[{ name: "messages", label: "Mensajes", color: "indigo.6" }]}
            tickLine="none"
            gridAxis="y"
            barProps={{ radius: [4, 4, 0, 0] }}
            minBarSize={0}
          />
        </Card>
        {estimate && <Card withBorder>
          <Text fw={600} mb="sm">
            Coste estimado por día
          </Text>
          <BarChart
            h={220}
            data={chartData}
            dataKey="label"
            series={[{ name: "cost_eur", label: "Coste", color: "indigo.6" }]}
            valueFormatter={formatEur}
            tickLine="none"
            gridAxis="y"
            barProps={{ radius: [4, 4, 0, 0] }}
          />
        </Card>}
      </SimpleGrid>

      <SimpleGrid cols={{ base: 1, md: 2 }}>
        <Card withBorder>
          <Text fw={600} mb="xs">
            Herramientas más usadas
          </Text>
          {data.top_tools.length === 0 ? (
            <Text size="sm" c="dimmed">
              Ninguna en este periodo
            </Text>
          ) : (
            <Table verticalSpacing={4}>
              <Table.Tbody>
                {data.top_tools.map((t) => (
                  <Table.Tr key={t.name}>
                    <Table.Td>
                      <Text size="sm" ff="monospace">
                        {t.name.replace(/^[a-z]+__/, "")}
                      </Text>
                    </Table.Td>
                    <Table.Td ta="right">{t.count}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          )}
        </Card>
        <Card withBorder>
          <Text fw={600} mb="xs">
            Por usuario
          </Text>
          {data.by_user.length === 0 ? (
            <Text size="sm" c="dimmed">
              Sin mensajes en este periodo
            </Text>
          ) : (
            <Table verticalSpacing={4}>
              <Table.Tbody>
                {data.by_user.map((u) => (
                  <Table.Tr key={u.user}>
                    <Table.Td>{u.user}</Table.Td>
                    <Table.Td ta="right">{u.messages}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          )}
        </Card>
      </SimpleGrid>

      {data.recent_errors.length > 0 && (
        <Card withBorder>
          <Group gap="xs" mb="xs">
            <Text fw={600}>Errores recientes</Text>
            <Badge color="red" variant="light" leftSection={<IconAlertTriangle size={12} />}>
              {data.recent_errors.length}
            </Badge>
          </Group>
          <Stack gap="sm">
            {data.recent_errors.map((e) => (
              <div key={e.ts + e.text}>
                <Text size="xs" c="dimmed">
                  {formatDateTime(e.ts)} · {e.user}
                </Text>
                <Text size="sm">«{e.text}»</Text>
                <Text size="xs" c="red" ff="monospace">
                  {e.error}
                </Text>
              </div>
            ))}
          </Stack>
        </Card>
      )}
      {estimate && <Text size="xs" c="dimmed">
        El coste es una estimación con los tokens registrados y el precio configurado en el bot; no incluye la
        transcripción de audios.
      </Text>}
    </>
  );
}

// Consumo real, según la API de OpenAI: de toda la cuenta, no solo de este bot.
function OpenAIView({ data }: { data: Extract<OpenAIUsage, { configured: true }> }) {
  const { totals } = data;
  const money = (v: number) => formatCost(v, data.currency);
  const cached = totals.input_tokens ? Math.round((100 * totals.cached_tokens) / totals.input_tokens) : 0;
  const audio = (s: number) => (s < 60 ? `${s} s` : `${Math.round(s / 60)} min`);
  const month = new Intl.DateTimeFormat("es-ES", { month: "long" }).format(new Date());

  return (
    <Card withBorder>
      <Group justify="space-between" mb="sm" gap="xs">
        <Text fw={700} fz="lg">Consumo de OpenAI</Text>
        <Badge variant="light" color={data.stale ? "yellow" : "green"}>{data.stale ? "Sin actualizar" : "Dato real"}</Badge>
      </Group>
      <SimpleGrid cols={{ base: 2, sm: 4 }} mb="md">
        <StatCard label="Gasto" value={money(totals.cost)} hint={`${data.days.length} días`} />
        <StatCard label={`En ${month}`} value={money(data.month_cost)} hint="desde el día 1" />
        <StatCard label="Peticiones" value={formatNumber(totals.requests)}
          hint={totals.audio_seconds ? `${audio(totals.audio_seconds)} de audio` : undefined} />
        <StatCard label="Tokens" value={formatNumber(totals.input_tokens + totals.output_tokens)}
          hint={`${cached} % de la entrada, en caché`} />
      </SimpleGrid>

      <Text fw={600} mb="sm">Gasto por día</Text>
      {totals.cost > 0 ? (
        <BarChart h={220} data={data.days.map((d) => ({ ...d, label: formatShortDay(d.date) }))} dataKey="label"
          series={[{ name: "cost", label: "Gasto", color: "indigo.6" }]} valueFormatter={money}
          tickLine="none" gridAxis="y" barProps={{ radius: [4, 4, 0, 0] }} yAxisProps={{ width: 72 }} />
      ) : (
        <Text size="sm" c="dimmed">Sin gasto en este periodo.</Text>
      )}

      {data.models.length > 0 && (
        <>
          <Text fw={600} mt="md" mb="xs">Por modelo</Text>
          <Stack gap={0}>
            {data.models.map((m) => (
              <Group key={m.model} justify="space-between" wrap="nowrap" align="flex-start" py={6}
                style={{ borderTop: "1px solid var(--mantine-color-default-border)" }}>
                <div style={{ minWidth: 0 }}>
                  <Text size="sm" fw={600} style={{ overflowWrap: "anywhere" }}>{m.model}</Text>
                  <Text size="xs" c="dimmed">
                    {[`${formatNumber(m.requests)} ${m.requests === 1 ? "petición" : "peticiones"}`,
                      m.input_tokens > 0 && `${formatNumber(m.input_tokens)} tokens de entrada`,
                      m.output_tokens > 0 && `${formatNumber(m.output_tokens)} de salida`,
                      m.audio_seconds > 0 && `${audio(m.audio_seconds)} de audio`].filter(Boolean).join(" · ")}
                  </Text>
                </div>
                <Text size="sm" fw={600} style={{ flex: "none" }}>{money(m.cost)}</Text>
              </Group>
            ))}
          </Stack>
        </>
      )}
      <Text size="xs" c="dimmed" mt="sm">
        Datos de OpenAI de toda tu cuenta, con días en hora UTC. Actualizado: {formatDateTime(data.fetched_at)}.
      </Text>
    </Card>
  );
}
