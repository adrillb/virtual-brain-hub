// Gráficos de evolución de la pestaña Finanzas. Todos usan el mismo rango de meses.

import { AreaChart, BarChart, LineChart } from "@mantine/charts";
import { Card, Chip, Group, MultiSelect, SegmentedControl, Select, SimpleGrid, Stack, Table, Text } from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import { useMemo, useState } from "react";
import { LoadState } from "../components";
import { formatMoney, formatMoney0 } from "../format";
import { EXPENSE_CATEGORIES, INCOME_CATEGORIES, SET_ASIDE_CATEGORIES, categoryById } from "../money/categories";
import { useApi } from "../useApi";

export interface History {
  months: string[];
  first_month: string;
  group: "type" | "category";
  series: { key: string; name: string; type: string; cents: number[]; total: number; before: number }[];
}

export interface Range {
  from: string; // "" = desde el primer movimiento
  to: string;
}

// Colores fijos por tipo, los mismos en todos los gráficos.
const TYPES = [
  { key: "income", label: "Ingresos", color: "green.6" },
  { key: "expense", label: "Gastos", color: "red.6" },
  { key: "investment", label: "Inversión", color: "blue.8" },
  { key: "savings", label: "Ahorro", color: "cyan.5" },
];

const CATEGORY_OPTIONS = [
  { group: "Gastos", items: EXPENSE_CATEGORIES.map((c) => ({ value: c.id, label: c.name })) },
  { group: "Ingresos", items: INCOME_CATEGORIES.map((c) => ({ value: c.id, label: c.name })) },
  { group: "Apartado", items: SET_ASIDE_CATEGORIES.map((c) => ({ value: c.id, label: c.name })) },
];

const MAX_CATEGORIES = 8;

const monthFmt = new Intl.DateTimeFormat("es-ES", { month: "short", year: "2-digit" });
const longMonthFmt = new Intl.DateTimeFormat("es-ES", { month: "long", year: "numeric" });
const asDate = (m: string) => new Date(Number(m.slice(0, 4)), Number(m.slice(5, 7)) - 1, 1);
export const shortMonth = (m: string) => monthFmt.format(asDate(m)).replace(".", "");
export const longMonth = (m: string) => {
  const t = longMonthFmt.format(asDate(m));
  return t.charAt(0).toUpperCase() + t.slice(1);
};
const eur = (cents: number) => formatMoney(cents / 100);
const eur0 = formatMoney0;

export function shiftMonth(m: string, delta: number) {
  const d = asDate(m);
  d.setMonth(d.getMonth() + delta);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

export const thisMonth = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
};

function monthsBetween(from: string, to: string): string[] {
  const out: string[] = [];
  for (let m = from; m <= to && out.length < 240; m = shiftMonth(m, 1)) out.push(m);
  return out;
}

const cssColor = (c: string) => (c.startsWith("#") ? c : `var(--mantine-color-${c.replace(".", "-")})`);

// --- Filtro de tiempo ---------------------------------------------------------------------------

export function useRange() {
  const [preset, setPreset] = useState("12");
  const [customFrom, setCustomFrom] = useState<string | null>(null);
  const [customTo, setCustomTo] = useState<string | null>(null);
  const now = thisMonth();
  const range: Range =
    preset === "custom" ? { from: customFrom ?? "", to: customTo ?? now }
    : preset === "all" ? { from: "", to: now }
    : { from: shiftMonth(now, -(Number(preset) - 1)), to: now };
  return { range, preset, setPreset, customFrom, setCustomFrom, customTo, setCustomTo };
}

export function RangeFilter({ state, firstMonth }: { state: ReturnType<typeof useRange>; firstMonth?: string }) {
  const now = thisMonth();
  const options = useMemo(
    () => (firstMonth ? monthsBetween(firstMonth, now).reverse().map((m) => ({ value: m, label: longMonth(m) })) : []),
    [firstMonth, now],
  );
  return (
    <Group gap="xs" wrap="wrap" align="center">
      <SegmentedControl size="xs" value={state.preset} onChange={state.setPreset}
        data={[
          { value: "6", label: "6 m" },
          { value: "12", label: "12 m" },
          { value: "24", label: "24 m" },
          { value: "all", label: "Todo" },
          { value: "custom", label: "Elegir" },
        ]} />
      {state.preset === "custom" && (
        <>
          <Select size="xs" w={150} placeholder="Desde el principio" data={options} value={state.customFrom}
            onChange={state.setCustomFrom} clearable searchable aria-label="Desde" />
          <Text size="xs" c="dimmed">a</Text>
          <Select size="xs" w={150} placeholder="Este mes" data={options} value={state.customTo}
            onChange={state.setCustomTo} clearable searchable aria-label="Hasta" />
        </>
      )}
    </Group>
  );
}

// --- Gráficos de evolución -----------------------------------------------------------------------

export function EvolutionCharts({ data }: { data: History }) {
  const get = (key: string) => data.series.find((s) => s.key === key)!;
  const [income, expense, investment, savings] = ["income", "expense", "investment", "savings"].map(get);

  const rows = data.months.map((m, i) => ({
    label: shortMonth(m),
    Ingresos: income.cents[i] / 100,
    Gastos: expense.cents[i] / 100,
    Inversión: investment.cents[i] / 100,
    Ahorro: savings.cents[i] / 100,
    Sobra: (income.cents[i] - expense.cents[i] - investment.cents[i] - savings.cents[i]) / 100,
  }));

  // Patrimonio: lo apartado antes del rango + lo que se va sumando mes a mes.
  let accInv = investment.before;
  let accSav = savings.before;
  const wealth = data.months.map((m, i) => {
    accInv += investment.cents[i];
    accSav += savings.cents[i];
    return { label: shortMonth(m), Inversión: accInv / 100, Ahorro: accSav / 100 };
  });

  return (
    <>
      {/* Mismas unidades (€) pero preguntas distintas: gráficos separados, nunca doble eje. */}
      <SimpleGrid cols={{ base: 1, md: 2 }}>
        <Card withBorder>
          <Text fw={600} mb="sm">Cuánto sobra cada mes</Text>
          <BarChart h={240} data={rows} dataKey="label" valueFormatter={eur0} tickLine="none" gridAxis="y"
            series={[{ name: "Sobra", color: "gray.6" }]}
            getBarColor={(v) => (v < 0 ? "red.6" : "green.6")} barProps={{ radius: 4 }} />
          <Text size="xs" c="dimmed" mt={4}>Ingresos − gastos − lo apartado a ahorro o inversión.</Text>
        </Card>
        <Card withBorder>
          <Text fw={600} mb="sm">Ingresos y gastos por mes</Text>
          <BarChart h={240} data={rows} dataKey="label" valueFormatter={eur0} tickLine="none" gridAxis="y"
            series={[{ name: "Ingresos", color: "green.6" }, { name: "Gastos", color: "red.6" }]}
            withLegend legendProps={{ verticalAlign: "top", height: 36 }} barProps={{ radius: [4, 4, 0, 0] }} />
        </Card>
      </SimpleGrid>

      <SimpleGrid cols={{ base: 1, md: 2 }}>
        <Card withBorder>
          <Text fw={600} mb="sm">Apartado por mes</Text>
          <BarChart h={220} data={rows} dataKey="label" type="stacked" valueFormatter={eur0} tickLine="none" gridAxis="y"
            series={[{ name: "Inversión", color: "blue.8" }, { name: "Ahorro", color: "cyan.5" }]}
            withLegend legendProps={{ verticalAlign: "top", height: 36 }} />
        </Card>
        <Card withBorder>
          <Group justify="space-between" mb="sm">
            <Text fw={600}>Patrimonio</Text>
            <Text fw={700}>{eur(accInv + accSav)}</Text>
          </Group>
          <AreaChart h={220} data={wealth} dataKey="label" type="stacked" withDots={false} curveType="step"
            series={[{ name: "Inversión", color: "blue.8" }, { name: "Ahorro", color: "cyan.5" }]}
            valueFormatter={eur0} tickLine="none" gridAxis="y"
            withLegend legendProps={{ verticalAlign: "top", height: 36 }} />
          <Text size="xs" c="dimmed" mt={4}>
            Suma de todo lo apartado hasta cada mes. No incluye la revalorización de las inversiones.
          </Text>
        </Card>
      </SimpleGrid>
    </>
  );
}

// --- Histórico en líneas -------------------------------------------------------------------------

export function HistoryLines({ range, typeData }: { range: Range; typeData: History | null }) {
  const wide = useMediaQuery("(min-width: 48em)", undefined, { getInitialValueInEffect: false }); // la misma anchura que "sm"
  const [group, setGroup] = useState<"type" | "category">("type");
  const [types, setTypes] = useState<string[]>(TYPES.map((t) => t.key));
  const [cats, setCats] = useState<string[]>(["groceries", "eating_out", "house", "entertainment", "vehicles", "fuel"]);

  // La vista por tipo reutiliza los datos de la página; la vista por categoría pide los suyos.
  const params = new URLSearchParams({ from: range.from, to: range.to, group: "category", categories: cats.join(",") });
  const byCategory = useApi<History>(group === "category" && cats.length ? `/api/finances/history?${params}` : null);
  const data = group === "type" ? typeData : cats.length ? byCategory.data : null;

  const series = useMemo(() => {
    if (!data) return [];
    if (data.group === "type") {
      return TYPES.filter((t) => types.includes(t.key)).map((t) => ({ ...t, data: data.series.find((s) => s.key === t.key)! }));
    }
    return data.series.map((s) => ({ key: s.key, label: s.name, color: categoryById(s.key)?.color ?? "gray.6", data: s }));
  }, [data, types]);

  const rows = useMemo(
    () =>
      (data?.months ?? []).map((m, i) => {
        const row: Record<string, string | number> = { label: shortMonth(m) };
        for (const s of series) row[s.label] = s.data.cents[i] / 100;
        return row;
      }),
    [data, series],
  );
  const nMonths = data?.months.length ?? 0;
  const stats = series.map((s) => {
    const max = Math.max(0, ...s.data.cents);
    return {
      key: s.key, label: s.label, color: s.color, total: s.data.total, max,
      avg: nMonths ? Math.round(s.data.total / nMonths) : 0,
      maxMonth: data ? shortMonth(data.months[s.data.cents.indexOf(max)] ?? data.months[0]) : "",
    };
  });

  return (
    <Card withBorder>
      <Stack gap="sm">
        <Group justify="space-between" wrap="wrap" gap="xs">
          <Text fw={600}>Histórico por mes</Text>
          <SegmentedControl size="xs" value={group} onChange={(v) => setGroup(v as "type" | "category")}
            data={[{ value: "type", label: "Por tipo" }, { value: "category", label: "Por categoría" }]} />
        </Group>

        {group === "type" ? (
          <Chip.Group multiple value={types} onChange={setTypes}>
            <Group gap={6}>
              {TYPES.map((t) => (
                <Chip key={t.key} value={t.key} size="xs" color={t.color} variant="light">{t.label}</Chip>
              ))}
            </Group>
          </Chip.Group>
        ) : (
          <MultiSelect size="xs" data={CATEGORY_OPTIONS} value={cats} onChange={setCats} searchable clearable
            maxValues={MAX_CATEGORIES} placeholder="Elige categorías" aria-label="Categorías"
            description={`Hasta ${MAX_CATEGORIES} a la vez`} />
        )}

        {group === "category" && <LoadState loading={byCategory.loading} error={byCategory.error} hasData={!!byCategory.data} />}
        {group === "category" && !cats.length && <Text size="sm" c="dimmed">Elige al menos una categoría.</Text>}
        {data && series.length === 0 && <Text size="sm" c="dimmed">Activa al menos un tipo.</Text>}

        {data && series.length > 0 && (
          <>
            {/* En el móvil no hay leyenda: los nombres y colores ya están en la lista de debajo. En ancho, sin
                alto fijo, para que con muchas categorías ocupe las líneas que necesite y no pise el gráfico. */}
            <LineChart h={300} data={rows} dataKey="label" curveType="monotone" strokeWidth={2}
              withDots={nMonths <= 18} valueFormatter={eur0} tickLine="none" gridAxis="y"
              series={series.map((s) => ({ name: s.label, color: s.color }))}
              withLegend={wide} legendProps={{ verticalAlign: "top" }} tooltipAnimationDuration={150} />
            {/* Escritorio: tabla. Móvil: una fila por serie, con los datos debajo del nombre. */}
            <Table verticalSpacing={4} fz="sm" striped visibleFrom="sm">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th />
                  <Table.Th ta="right">Total</Table.Th>
                  <Table.Th ta="right">Media al mes</Table.Th>
                  <Table.Th ta="right">Mes más alto</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {stats.map((s) => (
                  <Table.Tr key={s.key}>
                    <Table.Td>
                      <Group gap={6} wrap="nowrap">
                        <span style={{ width: 10, height: 10, borderRadius: 5, flex: "none", background: cssColor(s.color) }} />
                        {s.label}
                      </Group>
                    </Table.Td>
                    <Table.Td ta="right">{eur(s.total)}</Table.Td>
                    <Table.Td ta="right">{eur(s.avg)}</Table.Td>
                    <Table.Td ta="right">{s.max > 0 ? `${eur(s.max)} (${s.maxMonth})` : "—"}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
            <Stack gap={0} hiddenFrom="sm">
              {stats.map((s, i) => (
                <div key={s.key} style={{ padding: "8px 2px", borderTop: i ? "1px solid var(--mantine-color-default-border)" : undefined }}>
                  <Group justify="space-between" wrap="nowrap">
                    <Group gap={8} wrap="nowrap">
                      <span style={{ width: 10, height: 10, borderRadius: 5, flex: "none", background: cssColor(s.color) }} />
                      <Text size="sm" fw={600}>{s.label}</Text>
                    </Group>
                    <Text size="sm" fw={600}>{eur(s.total)}</Text>
                  </Group>
                  <Text size="xs" c="dimmed" pl={18}>
                    Media {eur(s.avg)}/mes{s.max > 0 ? ` · máx. ${eur(s.max)} (${s.maxMonth})` : ""}
                  </Text>
                </div>
              ))}
            </Stack>
          </>
        )}
      </Stack>
    </Card>
  );
}
