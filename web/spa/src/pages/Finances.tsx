import { AreaChart, BarChart } from "@mantine/charts";
import { ActionIcon, Badge, Card, Group, Progress, SegmentedControl, SimpleGrid, Stack, Text, Title, Tooltip } from "@mantine/core";
import { IconChevronLeft, IconChevronRight } from "@tabler/icons-react";
import { useState } from "react";
import { LoadState, StatCard } from "../components";
import { formatEur } from "../format";
import { useApi } from "../useApi";
import FinanceHistory from "./FinanceHistory";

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
  series: MonthTotals[];
  wealth: { month: string; savings: number; investment: number }[];
  wealth_total: { savings: number; investment: number };
  debts: { id: string; creditor: string; initial_cents: number; paid_cents: number; remaining_cents: number; progress: number }[];
}

const eur = (cents: number) => formatEur(cents / 100);
const eur0 = (euros: number) =>
  new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR", maximumFractionDigits: 0 }).format(euros);

const monthFmt = new Intl.DateTimeFormat("es-ES", { month: "long", year: "numeric" });
const shortMonthFmt = new Intl.DateTimeFormat("es-ES", { month: "short", year: "2-digit" });
const asDate = (m: string) => new Date(Number(m.slice(0, 4)), Number(m.slice(5, 7)) - 1, 1);
const monthLabel = (m: string) => {
  const t = monthFmt.format(asDate(m));
  return t.charAt(0).toUpperCase() + t.slice(1);
};
const shortMonth = (m: string) => shortMonthFmt.format(asDate(m)).replace(".", "");

function shiftMonth(m: string, delta: number) {
  const d = asDate(m);
  d.setMonth(d.getMonth() + delta);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

const thisMonth = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
};

export default function FinancesPage() {
  const [month, setMonth] = useState(thisMonth());
  const [range, setRange] = useState("12");
  const { data, error, loading } = useApi<FinanceDashboard>(`/api/finances/dashboard?month=${month}&months=${range}`);

  return (
    <Stack>
      <Group justify="space-between" wrap="wrap">
        <Group gap={4}>
          <ActionIcon variant="subtle" onClick={() => setMonth(shiftMonth(month, -1))} aria-label="Mes anterior">
            <IconChevronLeft size={18} />
          </ActionIcon>
          <Title order={3} miw={170} ta="center">{monthLabel(month)}</Title>
          <ActionIcon variant="subtle" onClick={() => setMonth(shiftMonth(month, 1))} disabled={month >= thisMonth()}
            aria-label="Mes siguiente">
            <IconChevronRight size={18} />
          </ActionIcon>
        </Group>
        <SegmentedControl size="xs" value={range} onChange={setRange}
          data={[{ value: "12", label: "12 meses" }, { value: "24", label: "24 meses" }, { value: "36", label: "36 meses" }]} />
      </Group>
      <LoadState loading={loading} error={error} hasData={!!data} />
      {data && <FinanceView data={data} />}
    </Stack>
  );
}

function FinanceView({ data }: { data: FinanceDashboard }) {
  const { current: c, targets } = data;
  const setAside = c.savings + c.investment;
  const targetTotal = targets.savings.target + targets.investment.target;
  // Ritmo: qué parte del mes ha pasado, para saber si el gasto va adelantado.
  const pace = data.days_in_month ? data.day / data.days_in_month : 0;

  const series = data.series.map((s) => ({
    label: shortMonth(s.month),
    Ingresos: s.income / 100,
    Gastos: s.expense / 100,
    Inversión: s.investment / 100,
    Ahorro: s.savings / 100,
    Sobra: s.free / 100,
  }));
  const wealth = data.wealth.map((w) => ({ label: shortMonth(w.month), Inversión: w.investment / 100, Ahorro: w.savings / 100 }));

  return (
    <>
      <SimpleGrid cols={{ base: 2, sm: 4 }}>
        <StatCard label="Ingresos" value={eur(c.income)} color="teal.7" />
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
          </Card>
          <Card withBorder>
            <Group justify="space-between" mb="xs">
              <Text fw={600}>Patrimonio</Text>
              <Text fw={700}>{eur(data.wealth_total.investment + data.wealth_total.savings)}</Text>
            </Group>
            <Group gap="lg" mb="sm">
              <Text size="sm"><Badge color="blue.8" size="xs" circle mr={6} /> Inversión {eur(data.wealth_total.investment)}</Text>
              <Text size="sm"><Badge color="cyan.5" size="xs" circle mr={6} /> Ahorro {eur(data.wealth_total.savings)}</Text>
            </Group>
            <AreaChart h={170} data={wealth} dataKey="label" type="stacked" withDots={false} curveType="step"
              series={[{ name: "Inversión", color: "blue.8" }, { name: "Ahorro", color: "cyan.5" }]}
              valueFormatter={eur0} tickLine="none" gridAxis="y" withLegend={false} />
            <Text size="xs" c="dimmed" mt={4}>Suma de lo apartado. No incluye la revalorización de las inversiones.</Text>
          </Card>
          {data.debts.length > 0 && (
            <Card withBorder>
              <Text fw={600} mb="xs">Deudas</Text>
              <Stack gap="sm">
                {data.debts.map((d) => (
                  <div key={d.id}>
                    <Group justify="space-between" gap={4}>
                      <Text size="sm">{d.creditor}</Text>
                      <Text size="sm" c="dimmed">quedan {eur(d.remaining_cents)} de {eur(d.initial_cents)}</Text>
                    </Group>
                    <Progress value={d.progress * 100} color="teal" size="md" mt={4} />
                  </div>
                ))}
              </Stack>
            </Card>
          )}
        </Stack>
      </SimpleGrid>

      {/* Mismas unidades (€) en las dos, pero preguntas distintas: dos gráficas, nunca doble eje. */}
      <SimpleGrid cols={{ base: 1, md: 2 }}>
        <Card withBorder>
          <Text fw={600} mb="sm">Ingresos y gastos por mes</Text>
          <BarChart h={240} data={series} dataKey="label" valueFormatter={eur0} tickLine="none" gridAxis="y"
            series={[{ name: "Ingresos", color: "teal.6" }, { name: "Gastos", color: "red.5" }]}
            withLegend legendProps={{ verticalAlign: "top", height: 36 }} barProps={{ radius: [4, 4, 0, 0] }} />
        </Card>
        <Card withBorder>
          <Text fw={600} mb="sm">Cuánto sobra cada mes</Text>
          <BarChart h={240} data={series} dataKey="label" valueFormatter={eur0} tickLine="none" gridAxis="y"
            series={[{ name: "Sobra", color: "gray.6" }]}
            getBarColor={(v) => (v < 0 ? "red.5" : "teal.6")} barProps={{ radius: 4 }} />
          <Text size="xs" c="dimmed" mt={4}>Ingresos − gastos − lo apartado a ahorro o inversión.</Text>
        </Card>
      </SimpleGrid>

      <FinanceHistory />

      <Card withBorder>
        <Text fw={600} mb="sm">Apartado por mes</Text>
        <BarChart h={200} data={series} dataKey="label" type="stacked" valueFormatter={eur0} tickLine="none" gridAxis="y"
          series={[{ name: "Inversión", color: "blue.8" }, { name: "Ahorro", color: "cyan.5" }]}
          withLegend legendProps={{ verticalAlign: "top", height: 36 }} />
      </Card>
    </>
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
              color={over ? "red.6" : ahead ? "orange.5" : "teal.6"} />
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
        <Text size="sm" c={done ? "teal.7" : undefined}>
          {eur(actual)}
          {target > 0 && <Text span c="dimmed" size="sm"> / {eur(target)}</Text>}
        </Text>
      </Group>
      {target > 0 && <Progress value={Math.min(actual / target, 1) * 100} color="blue.7" size="sm" mt={4} />}
    </div>
  );
}
