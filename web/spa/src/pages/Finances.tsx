import { ActionIcon, Card, Collapse, Divider, Group, Progress, SegmentedControl, SimpleGrid, Stack, Text, Title, Tooltip, UnstyledButton } from "@mantine/core";
import { IconChevronDown, IconChevronLeft, IconChevronRight } from "@tabler/icons-react";
import { useState } from "react";
import { useLocation } from "react-router-dom";
import { LoadState, StatCard } from "../components";
import { formatMoney, formatShortDay } from "../format";
import { useApi } from "../useApi";
import {
  EvolutionCharts, type History, HistoryLines, longMonth, RangeFilter, shiftMonth, thisMonth, useRange,
} from "./FinanceHistory";
import FinanceSearch from "./FinanceSearch";
import Payroll from "./Payroll";

interface MonthTotals {
  month: string;
  income: number;
  expense: number;
  savings: number;
  investment: number;
  free: number;
}

interface FinanceDashboard {
  month: string;
  day: number;
  days_in_month: number;
  current: MonthTotals;
  budget_total: number;
  targets: { savings: { target: number; actual: number }; investment: { target: number; actual: number } };
  by_category: { category: string; name: string; spent: number; budget: number; avg_6m: number }[];
  wealth_total: { savings: number; investment: number };
  debts: { id: string; creditor: string; initial_cents: number; paid_cents: number; remaining_cents: number; progress: number }[];
}

const eur = (cents: number) => formatMoney(cents / 100);

export default function FinancesPage() {
  // Desde la app de gastos, al añadir un ingreso de Nómina, se llega con sus detalles por rellenar.
  const [view, setView] = useState(useLocation().state?.payslip ? "payroll" : "txns");
  return (
    <Stack>
      <SegmentedControl fullWidth value={view} onChange={setView} aria-label="Vista de Finanzas"
        data={[{ value: "txns", label: "Movimientos" }, { value: "payroll", label: "Nóminas y renta" }]} />
      {view === "txns" ? <Movements /> : <Payroll />}
    </Stack>
  );
}

function Movements() {
  // Arriba: evolución, con un único filtro de tiempo. Abajo: el detalle de un mes.
  const rangeState = useRange();
  const { range } = rangeState;
  const history = useApi<History>(`/api/finances/history?${new URLSearchParams({ from: range.from, to: range.to, group: "type" })}`);

  return (
    <Stack>
      <Group justify="space-between" wrap="wrap">
        <Title order={3}>Evolución</Title>
        <RangeFilter state={rangeState} firstMonth={history.data?.first_month} />
      </Group>
      <LoadState loading={history.loading} error={history.error} hasData={!!history.data} />
      {history.data && (
        <>
          <Text size="xs" c="dimmed" mt={-8}>
            {longMonth(history.data.months[0])} – {longMonth(history.data.months[history.data.months.length - 1])} ·{" "}
            {history.data.months.length} meses
          </Text>
          <HistoryLines range={range} typeData={history.data} />
          <EvolutionCharts data={history.data} />
        </>
      )}

      <Divider my="md" />
      <MonthSection />

      <Divider my="md" />
      <FinanceSearch />
    </Stack>
  );
}

function MonthSection() {
  const [month, setMonth] = useState(thisMonth());
  const { data, error, loading } = useApi<FinanceDashboard>(`/api/finances/dashboard?month=${month}`);
  return (
    <Stack>
      <Group gap={4}>
        <ActionIcon variant="subtle" onClick={() => setMonth(shiftMonth(month, -1))} aria-label="Mes anterior">
          <IconChevronLeft size={18} />
        </ActionIcon>
        <Title order={3} miw={170} ta="center">{longMonth(month)}</Title>
        <ActionIcon variant="subtle" onClick={() => setMonth(shiftMonth(month, 1))} disabled={month >= thisMonth()}
          aria-label="Mes siguiente">
          <IconChevronRight size={18} />
        </ActionIcon>
      </Group>
      <LoadState loading={loading} error={error} hasData={!!data} />
      {data && <MonthView data={data} />}
    </Stack>
  );
}

function MonthView({ data }: { data: FinanceDashboard }) {
  const { current: c, targets } = data;
  const setAside = c.savings + c.investment;
  const targetTotal = targets.savings.target + targets.investment.target;
  // Ritmo: qué parte del mes ha pasado, para saber si el gasto va adelantado.
  const pace = data.days_in_month ? data.day / data.days_in_month : 0;

  return (
    <>
      <SimpleGrid cols={{ base: 2, sm: 4 }}>
        <StatCard label="Ingresos" value={eur(c.income)} color="green.7" />
        <StatCard label="Gastos" value={eur(c.expense)}
          hint={data.budget_total ? `de ${eur(data.budget_total)} presupuestados` : "sin presupuesto"}
          color={data.budget_total && c.expense > data.budget_total ? "red.7" : undefined} />
        <StatCard label="Apartado" value={eur(setAside)}
          hint={targetTotal ? `objetivo ${eur(targetTotal)}` : `inversión ${eur(c.investment)} · ahorro ${eur(c.savings)}`}
          color="blue.7" />
        <StatCard label="Sobra" value={eur(c.free)} hint="ingresos − gastos − apartado"
          color={c.free < 0 ? "red.7" : undefined} />
      </SimpleGrid>

      <SimpleGrid cols={{ base: 1, md: 2 }}>
        <Card withBorder>
          <Group justify="space-between" mb="xs">
            <Text fw={600}>¿Voy bien este mes?</Text>
            {data.day > 0 && data.day < data.days_in_month && (
              <Text size="xs" c="dimmed">Día {data.day} de {data.days_in_month}</Text>
            )}
          </Group>
          <BudgetBar name="Total" spent={c.expense} budget={data.budget_total} pace={pace} strong />
          <Stack gap={10} mt="sm">
            {data.by_category.map((r) => (
              <BudgetBar key={r.category} name={r.name} spent={r.spent} budget={r.budget} pace={pace} avg={r.avg_6m} />
            ))}
            {data.by_category.length === 0 && <Text size="sm" c="dimmed">No hay gastos este mes.</Text>}
          </Stack>
          <Text size="xs" c="dimmed" mt="md">
            La raya marca lo que tocaría llevar gastado a estas alturas del mes. «Media» = media de los 6 meses anteriores.
          </Text>
        </Card>

        <Stack>
          <Card withBorder>
            <Text fw={600} mb="xs">Apartado este mes</Text>
            <TargetBar name="Inversión" {...targets.investment} />
            <TargetBar name="Ahorro" {...targets.savings} />
            <Group justify="space-between" mt="xs">
              <Text size="sm" c="dimmed">Patrimonio a final de mes</Text>
              <Text size="sm" fw={600}>{eur(data.wealth_total.investment + data.wealth_total.savings)}</Text>
            </Group>
          </Card>
          {data.debts.length > 0 && (
            <Card withBorder>
              <Text fw={600} mb="xs">Deudas</Text>
              <Stack gap="sm">
                {data.debts.map((d) => <DebtRow key={d.id} debt={d} />)}
              </Stack>
            </Card>
          )}
        </Stack>
      </SimpleGrid>
    </>
  );
}

interface DebtPayment {
  id: string;
  date: string;
  cents: number;
  note: string;
  txn_id: string | null; // gasto enlazado; null = apuntado a mano
}

// Una deuda y, al tocarla, sus pagos (se piden al desplegar).
function DebtRow({ debt: d }: { debt: FinanceDashboard["debts"][number] }) {
  const [opened, setOpened] = useState(false);
  const { data, error } = useApi<{ debts: { id: string; payments: DebtPayment[] }[] }>(opened ? "/api/finances/debts" : null);
  const payments = data?.debts.find((x) => x.id === d.id)?.payments;
  return (
    <div>
      <UnstyledButton w="100%" onClick={() => setOpened((v) => !v)} aria-expanded={opened} aria-label={`Pagos de ${d.creditor}`}>
        <Group justify="space-between" gap={4} wrap="nowrap">
          <Text size="sm" truncate>{d.creditor}</Text>
          <Group gap={4} wrap="nowrap" style={{ flex: "none" }}>
            <Text size="sm" c="dimmed">quedan {eur(d.remaining_cents)} de {eur(d.initial_cents)}</Text>
            <IconChevronDown size={16} color="var(--mantine-color-dimmed)"
              style={{ transform: opened ? "rotate(180deg)" : undefined, transition: "transform 0.2s" }} />
          </Group>
        </Group>
        <Group gap="xs" wrap="nowrap" mt={4}>
          <Progress value={d.progress * 100} color="green" size="md" style={{ flex: 1 }} />
          <Text size="xs" fw={600} w={36} ta="right">{Math.round(d.progress * 100)}%</Text>
        </Group>
      </UnstyledButton>
      <Collapse expanded={opened}>
        <Stack gap={4} pt="xs">
          {error && !data && <Text size="xs" c="red">{error}</Text>}
          {!payments && !error && <Text size="xs" c="dimmed">Cargando…</Text>}
          {payments?.length === 0 && <Text size="xs" c="dimmed">Aún no hay pagos.</Text>}
          {payments?.map((p) => (
            <Group key={p.id} gap="xs" wrap="nowrap">
              <Text size="xs" c="dimmed" w={78} style={{ flex: "none" }}>{formatShortDay(p.date)}/{p.date.slice(0, 4)}</Text>
              <Text size="xs" truncate style={{ flex: 1 }}>
                {p.note}{!p.txn_id && <Text span size="xs" c="dimmed">{p.note ? " · " : ""}a mano</Text>}
              </Text>
              <Text size="xs" fw={600}>{eur(p.cents)}</Text>
            </Group>
          ))}
        </Stack>
      </Collapse>
    </div>
  );
}

function BudgetBar({ name, spent, budget, pace, avg, strong }: {
  name: string;
  spent: number;
  budget: number;
  pace: number;
  avg?: number;
  strong?: boolean;
}) {
  const ratio = budget ? spent / budget : 0;
  const over = budget > 0 && spent > budget;
  const ahead = budget > 0 && !over && ratio > pace + 0.1;
  return (
    <div>
      <Group justify="space-between" gap={4} wrap="nowrap">
        <Text size="sm" fw={strong ? 700 : 500}>{name}</Text>
        <Text size="sm" c={over ? "red.7" : undefined} fw={strong ? 700 : undefined} style={{ whiteSpace: "nowrap" }}>
          {eur(spent)}
          {budget > 0 && <Text span c="dimmed" size="sm"> / {eur(budget)}</Text>}
        </Text>
      </Group>
      {budget > 0 ? (
        <Tooltip label={over ? `Te has pasado ${eur(spent - budget)}` : `Quedan ${eur(budget - spent)}`} withArrow>
          <div style={{ position: "relative" }}>
            <Progress value={Math.min(ratio, 1) * 100} size={strong ? "lg" : "sm"} mt={4}
              color={over ? "red.6" : ahead ? "orange.5" : "green.6"} />
            {pace > 0 && pace < 1 && (
              <span aria-hidden style={{ position: "absolute", left: `${pace * 100}%`, top: 0, bottom: -2, width: 2,
                background: "var(--mantine-color-dark-3)", borderRadius: 1 }} />
            )}
          </div>
        </Tooltip>
      ) : (
        <Text size="xs" c="dimmed">Sin presupuesto</Text>
      )}
      {avg !== undefined && avg > 0 && <Text size="xs" c="dimmed">Media: {eur(avg)}</Text>}
    </div>
  );
}

function TargetBar({ name, target, actual }: { name: string; target: number; actual: number }) {
  const done = target > 0 && actual >= target;
  return (
    <div style={{ marginBottom: 10 }}>
      <Group justify="space-between" gap={4}>
        <Text size="sm">{name}</Text>
        <Text size="sm" c={done ? "green.7" : undefined}>
          {eur(actual)}
          {target > 0 && <Text span c="dimmed" size="sm"> / {eur(target)}</Text>}
        </Text>
      </Group>
      {target > 0 && <Progress value={Math.min(actual / target, 1) * 100} color="blue.7" size="sm" mt={4} />}
    </div>
  );
}
