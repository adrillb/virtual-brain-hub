import { Alert, Badge, Button, Card, Code, Group, Modal, SimpleGrid, Stack, Table, Text, Title } from "@mantine/core";
import { IconAlertTriangle, IconRefresh, IconSend } from "@tabler/icons-react";
import { useState } from "react";
import { api, type DailySummary, type Task, type TasksDashboard } from "../api";
import { LoadState, StatCard } from "../components";
import { formatDay } from "../format";
import { useApi } from "../useApi";
import TaskSearch from "./TaskSearch";

export default function TasksPage() {
  const dash = useApi<TasksDashboard>("/api/tasks/dashboard?days=7");
  const summary = useApi<DailySummary>("/api/tasks/daily-summary");

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={3}>Meister</Title>
        <Button
          variant="subtle"
          size="xs"
          leftSection={<IconRefresh size={14} />}
          loading={dash.loading}
          onClick={() => {
            dash.reload();
            summary.reload();
          }}
        >
          Actualizar
        </Button>
      </Group>
      <LoadState loading={dash.loading} error={dash.error} hasData={!!dash.data} />
      {dash.data && <TasksView data={dash.data} />}
      <SummaryCard summary={summary.data} error={summary.error} />
      <TaskSearch />
    </Stack>
  );
}

function TasksView({ data }: { data: TasksDashboard }) {
  const { totals } = data;
  return (
    <>
      <SimpleGrid cols={{ base: 2, sm: 4 }}>
        <StatCard label="Atrasadas" value={totals.overdue} color={totals.overdue ? "red" : undefined} />
        <StatCard label="Hoy" value={totals.today} />
        <StatCard label="Próximos 6 días" value={totals.upcoming} />
        <StatCard label="Abiertas" value={totals.open} hint="En todos tus proyectos" />
      </SimpleGrid>

      <SimpleGrid cols={{ base: 1, md: 2 }}>
        {data.overdue.length > 0 && (
          <TaskList
            title="Atrasadas"
            tasks={data.overdue}
            showDate
            badge={<Badge color="red" variant="light" leftSection={<IconAlertTriangle size={12} />}>{data.overdue.length}</Badge>}
          />
        )}
        <TaskList title="Hoy" tasks={data.due_today} empty="Nada para hoy" />
        <TaskList title="Próximos días" tasks={data.upcoming} showDate empty="Nada en los próximos días" />
      </SimpleGrid>

      <Card withBorder>
        <Text fw={600} mb="xs">
          Por proyecto
        </Text>
        <Table.ScrollContainer minWidth={480}>
          <Table verticalSpacing="xs" striped>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Proyecto</Table.Th>
                <Table.Th ta="right">Abiertas</Table.Th>
                <Table.Th ta="right">Atrasadas</Table.Th>
                <Table.Th ta="right">Hoy</Table.Th>
                <Table.Th ta="right">Próximas</Table.Th>
                <Table.Th ta="right">Sin fecha</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {data.by_project.map((p) => (
                <Table.Tr key={p.project_id}>
                  <Table.Td>{p.project_name}</Table.Td>
                  <Table.Td ta="right">{p.open}</Table.Td>
                  <Table.Td ta="right" c={p.overdue ? "red" : undefined} fw={p.overdue ? 600 : undefined}>
                    {p.overdue}
                  </Table.Td>
                  <Table.Td ta="right">{p.today}</Table.Td>
                  <Table.Td ta="right">{p.upcoming}</Table.Td>
                  <Table.Td ta="right">{p.no_due}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Card>
    </>
  );
}

function TaskList({ title, tasks, showDate, empty, badge }: {
  title: string;
  tasks: Task[];
  showDate?: boolean;
  empty?: string;
  badge?: React.ReactNode;
}) {
  return (
    <Card withBorder>
      <Group justify="space-between" mb="xs">
        <Text fw={600}>{title}</Text>
        {badge}
      </Group>
      {tasks.length === 0 ? (
        <Text size="sm" c="dimmed">
          {empty}
        </Text>
      ) : (
        <Stack gap={6}>
          {tasks.map((t) => (
            <Group key={t.id} justify="space-between" wrap="nowrap" gap="xs">
              <div style={{ minWidth: 0 }}>
                <Text size="sm" truncate>
                  {t.name}
                </Text>
                <Text size="xs" c="dimmed" truncate>
                  {t.project_name}
                  {t.section_name ? ` · ${t.section_name}` : ""}
                </Text>
              </div>
              <Text size="xs" c="dimmed" style={{ whiteSpace: "nowrap" }}>
                {showDate && t.due_local_date ? formatDay(t.due_local_date) : ""}
                {t.due_local_time ? ` ${t.due_local_time}` : ""}
              </Text>
            </Group>
          ))}
        </Stack>
      )}
    </Card>
  );
}

function SummaryCard({ summary, error }: { summary: DailySummary | null; error: string | null }) {
  const [confirm, setConfirm] = useState(false);
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null);

  const send = async () => {
    setSending(true);
    try {
      await api.post("/api/tasks/daily-summary/send");
      setResult({ ok: true, message: "Resumen enviado por Telegram." });
    } catch (e) {
      setResult({ ok: false, message: e instanceof Error ? e.message : String(e) });
    } finally {
      setSending(false);
      setConfirm(false);
    }
  };

  return (
    <Card withBorder>
      <Group justify="space-between" mb="xs">
        <Text fw={600}>Resumen diario (vista previa)</Text>
        <Button size="xs" variant="light" leftSection={<IconSend size={14} />} onClick={() => setConfirm(true)}>
          Enviar ahora
        </Button>
      </Group>
      {error && <Text size="sm" c="red">{error}</Text>}
      {summary && (
        <Code block style={{ whiteSpace: "pre-wrap" }}>
          {summary.text}
        </Code>
      )}
      {result && (
        <Alert mt="sm" color={result.ok ? "teal" : "red"} variant="light" withCloseButton onClose={() => setResult(null)}>
          {result.message}
        </Alert>
      )}
      <Modal opened={confirm} onClose={() => setConfirm(false)} title="Enviar el resumen" centered>
        <Text size="sm">Se enviará el resumen de hoy a tu Telegram. ¿Continuar?</Text>
        <Group justify="flex-end" mt="md">
          <Button variant="default" onClick={() => setConfirm(false)}>
            Cancelar
          </Button>
          <Button loading={sending} onClick={send}>
            Enviar
          </Button>
        </Group>
      </Modal>
    </Card>
  );
}
