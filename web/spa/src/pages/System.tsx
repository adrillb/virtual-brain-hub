import { Badge, Card, Group, Progress, SimpleGrid, Stack, Table, Text, Title } from "@mantine/core";
import { IconCircleCheck, IconCircleX } from "@tabler/icons-react";
import type { SystemStatus } from "../api";
import { LoadState, StatCard } from "../components";
import { formatDuration } from "../format";
import { useApi } from "../useApi";
import ConnectionCard from "./Connection";

// Umbrales de aviso para la Pi 4.
const tempColor = (t: number) => (t >= 75 ? "red" : t >= 65 ? "orange" : undefined);
const usageColor = (pct: number) => (pct >= 90 ? "red" : pct >= 75 ? "orange" : "indigo");

export default function SystemPage() {
  const { data, error, loading } = useApi<SystemStatus>("/api/system", 30_000);

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={3}>Sistema</Title>
        <Text size="xs" c="dimmed">
          Se actualiza cada 30 s
        </Text>
      </Group>
      <LoadState loading={loading} error={error} hasData={!!data} />
      {data && <SystemView data={data} />}
      <ConnectionCard />
    </Stack>
  );
}

function SystemView({ data }: { data: SystemStatus }) {
  const { pi, services } = data;
  const mem = pi.memory_mb;
  const memPct = mem ? Math.round((mem.used / mem.total) * 100) : 0;
  const diskPct = Math.round((pi.disk_gb.used / pi.disk_gb.total) * 100);
  const down = services.filter((s) => !s.ok);

  return (
    <>
      <SimpleGrid cols={{ base: 2, sm: 4 }}>
        <StatCard
          label="Servicios"
          value={`${services.length - down.length}/${services.length}`}
          hint={down.length ? `Caídos: ${down.map((s) => s.name).join(", ")}` : "Todos funcionando"}
          color={down.length ? "red" : undefined}
        />
        <StatCard
          label="Temperatura"
          value={pi.temperature_c != null ? `${pi.temperature_c} °C` : "—"}
          color={pi.temperature_c != null ? tempColor(pi.temperature_c) : undefined}
        />
        <StatCard label="Encendida" value={formatDuration(pi.uptime_s)} />
        <StatCard label="Carga (1 min)" value={pi.load_avg ? pi.load_avg[0].toFixed(2) : "—"} hint="4 núcleos" />
      </SimpleGrid>

      <SimpleGrid cols={{ base: 1, sm: 2 }}>
        <Card withBorder>
          <Text fw={600} mb="xs">
            Memoria
          </Text>
          {mem ? (
            <>
              <Progress value={memPct} color={usageColor(memPct)} size="lg" aria-label="Memoria usada" />
              <Text size="sm" mt="xs">
                {mem.used} MB usados de {mem.total} MB ({memPct} %) · {mem.available} MB libres
              </Text>
              {mem.swap_total > 0 && (
                <Text size="xs" c="dimmed">
                  Swap: {mem.swap_used} de {mem.swap_total} MB
                </Text>
              )}
            </>
          ) : (
            <Text c="dimmed">Sin datos</Text>
          )}
        </Card>
        <Card withBorder>
          <Text fw={600} mb="xs">
            Disco
          </Text>
          <Progress value={diskPct} color={usageColor(diskPct)} size="lg" aria-label="Disco usado" />
          <Text size="sm" mt="xs">
            {pi.disk_gb.used} GB usados de {pi.disk_gb.total} GB ({diskPct} %) · {pi.disk_gb.free} GB libres
          </Text>
        </Card>
      </SimpleGrid>

      <Card withBorder>
        <Text fw={600} mb="xs">
          Servicios
        </Text>
        <Table.ScrollContainer minWidth={420}>
          <Table verticalSpacing="xs">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Servicio</Table.Th>
                <Table.Th>Estado</Table.Th>
                <Table.Th ta="right">Memoria</Table.Th>
                <Table.Th ta="right">En marcha</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {services.map((s) => (
                <Table.Tr key={s.name}>
                  <Table.Td>
                    <Text fw={500}>{s.name}</Text>
                    {s.version && (
                      <Text size="xs" c="dimmed">
                        v{s.version}
                      </Text>
                    )}
                  </Table.Td>
                  <Table.Td>
                    {s.ok ? (
                      <Badge color="teal" variant="light" leftSection={<IconCircleCheck size={12} />}>
                        Funciona
                      </Badge>
                    ) : (
                      <Badge color="red" variant="light" leftSection={<IconCircleX size={12} />} title={s.error}>
                        Caído
                      </Badge>
                    )}
                  </Table.Td>
                  <Table.Td ta="right">{s.rss_mb != null ? `${s.rss_mb} MB` : "—"}</Table.Td>
                  <Table.Td ta="right">{s.uptime_s != null ? formatDuration(s.uptime_s) : "—"}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Card>
    </>
  );
}
