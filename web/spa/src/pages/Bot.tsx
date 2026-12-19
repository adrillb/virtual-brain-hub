import { BarChart } from "@mantine/charts";
import { Badge, Card, Group, SegmentedControl, SimpleGrid, Stack, Table, Text, Title } from "@mantine/core";
import { IconAlertTriangle } from "@tabler/icons-react";
import { useState } from "react";
import type { BotActivity } from "../api";
import { LoadState, StatCard } from "../components";
import { formatDateTime, formatEur, formatNumber, formatShortDay } from "../format";
import { useApi } from "../useApi";

export default function BotPage() {
  const [days, setDays] = useState("30");
  const { data, error, loading } = useApi<BotActivity>(`/api/bot/activity?days=${days}`);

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
      {data && <BotView data={data} />}
    </Stack>
  );
}

function BotView({ data }: { data: BotActivity }) {
  const { totals } = data;
  const chartData = data.days.map((d) => ({ ...d, label: formatShortDay(d.date) }));

  return (
    <>
      <SimpleGrid cols={{ base: 2, sm: 4 }}>
        <StatCard label="Mensajes" value={formatNumber(totals.messages)} hint={`${totals.voice} de voz`} />
        <StatCard
          label="Coste estimado"
          value={formatEur(totals.cost_eur)}
          hint={`${formatEur(data.price_eur_per_1m.input)} / ${formatEur(data.price_eur_per_1m.output)} por millón`}
        />
        <StatCard
          label="Tokens"
          value={formatNumber(totals.prompt_tokens + totals.completion_tokens)}
          hint={`${formatNumber(totals.prompt_tokens)} entrada · ${formatNumber(totals.completion_tokens)} salida`}
        />
        <StatCard label="Errores" value={totals.errors} color={totals.errors ? "red" : undefined} />
      </SimpleGrid>

      {/* Dos gráficas separadas: mensajes y coste tienen escalas distintas (nunca doble eje). */}
      <SimpleGrid cols={{ base: 1, md: 2 }}>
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
        <Card withBorder>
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
        </Card>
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
      <Text size="xs" c="dimmed">
        El coste es una estimación con los tokens registrados y el precio configurado en el bot; no incluye la
        transcripción de audios.
      </Text>
    </>
  );
}
