// Histórico mensual en líneas: por tipo de movimiento o por categoría, con rango de meses a elegir.

import { LineChart } from "@mantine/charts";
import { Card, Chip, Group, MultiSelect, SegmentedControl, Select, Stack, Table, Text } from "@mantine/core";
import { useMemo, useState } from "react";
import { LoadState } from "../components";
import { formatEur } from "../format";
import { EXPENSE_CATEGORIES, INCOME_CATEGORIES, SET_ASIDE_CATEGORIES, categoryById } from "../money/categories";
import { useApi } from "../useApi";

interface History {
  months: string[];
  first_month: string;
  group: "type" | "category";
  series: { key: string; name: string; type: string; cents: number[]; total: number }[];
}

// Colores fijos por tipo (los mismos que en el resto de la pestaña).
const TYPES = [
  { key: "income", label: "Ingresos", color: "teal.6" },
  { key: "expense", label: "Gastos", color: "red.5" },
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
const shortMonth = (m: string) => monthFmt.format(asDate(m)).replace(".", "");
const longMonth = (m: string) => {
  const t = longMonthFmt.format(asDate(m));
  return t.charAt(0).toUpperCase() + t.slice(1);
};
const eur = (cents: number) => formatEur(cents / 100);
const eur0 = (euros: number) =>
  new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR", maximumFractionDigits: 0 }).format(euros);

function shiftMonth(m: string, delta: number) {
  const d = asDate(m);
  d.setMonth(d.getMonth() + delta);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

const thisMonth = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
};

function monthsBetween(from: string, to: string): string[] {
  const out: string[] = [];
  for (let m = from; m <= to && out.length < 240; m = shiftMonth(m, 1)) out.push(m);
  return out;
}

export default function FinanceHistory() {
  const [preset, setPreset] = useState("12");
  const [customFrom, setCustomFrom] = useState<string | null>(null);
  const [customTo, setCustomTo] = useState<string | null>(null);
  const [group, setGroup] = useState<"type" | "category">("type");
  const [types, setTypes] = useState<string[]>(TYPES.map((t) => t.key));
  const [cats, setCats] = useState<string[]>(["groceries", "eating_out", "house", "entertainment", "vehicles"]);

  const now = thisMonth();
  const range =
    preset === "custom" ? { from: customFrom ?? "", to: customTo ?? now }
    : preset === "all" ? { from: "", to: now }
    : { from: shiftMonth(now, -(Number(preset) - 1)), to: now };

  const params = new URLSearchParams({ from: range.from, to: range.to, group });
  if (group === "category") params.set("categories", cats.join(","));
  const ready = group === "type" || cats.length > 0;
  const { data, error, loading } = useApi<History>(ready ? `/api/finances/history?${params}` : null);

  const firstMonth = data?.first_month;
  const monthOptions = useMemo(
    () => (firstMonth ? monthsBetween(firstMonth, now).reverse().map((m) => ({ value: m, label: longMonth(m) })) : []),
    [firstMonth, now],
  );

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

  return (
    <Card withBorder>
      <Stack gap="sm">
        <Group justify="space-between" wrap="wrap" gap="xs">
          <Text fw={600}>Histórico por mes</Text>
          <SegmentedControl size="xs" value={group} onChange={(v) => setGroup(v as "type" | "category")}
            data={[{ value: "type", label: "Por tipo" }, { value: "category", label: "Por categoría" }]} />
        </Group>

        <Group gap="xs" wrap="wrap" align="flex-end">
          <SegmentedControl size="xs" value={preset} onChange={setPreset}
            data={[
              { value: "6", label: "6 m" },
              { value: "12", label: "12 m" },
              { value: "24", label: "24 m" },
              { value: "all", label: "Todo" },
              { value: "custom", label: "Elegir" },
            ]} />
          {preset === "custom" && (
            <>
              <Select size="xs" w={150} placeholder="Desde el principio" data={monthOptions} value={customFrom}
                onChange={setCustomFrom} clearable searchable aria-label="Desde" />
              <Text size="xs" c="dimmed">a</Text>
              <Select size="xs" w={150} placeholder="Este mes" data={monthOptions} value={customTo}
                onChange={setCustomTo} clearable searchable aria-label="Hasta" />
            </>
          )}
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

        <LoadState loading={loading} error={error} hasData={!!data} />
        {!ready && <Text size="sm" c="dimmed">Elige al menos una categoría.</Text>}

        {data && ready && series.length > 0 && (
          <>
            <LineChart h={300} data={rows} dataKey="label" curveType="monotone" strokeWidth={2}
              withDots={nMonths <= 18} valueFormatter={eur0} tickLine="none" gridAxis="y"
              series={series.map((s) => ({ name: s.label, color: s.color }))}
              withLegend legendProps={{ verticalAlign: "top", height: 36 }}
              tooltipAnimationDuration={150} />
            <Table verticalSpacing={4} fz="sm" striped>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th />
                  <Table.Th ta="right">Total</Table.Th>
                  <Table.Th ta="right">Media al mes</Table.Th>
                  <Table.Th ta="right">Mes más alto</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {series.map((s) => {
                  const max = Math.max(...s.data.cents);
                  const maxMonth = data.months[s.data.cents.indexOf(max)];
                  return (
                    <Table.Tr key={s.key}>
                      <Table.Td>
                        <Group gap={6} wrap="nowrap">
                          <span style={{ width: 10, height: 10, borderRadius: 5, flex: "none",
                            background: s.color.startsWith("#") ? s.color : `var(--mantine-color-${s.color.replace(".", "-")})` }} />
                          {s.label}
                        </Group>
                      </Table.Td>
                      <Table.Td ta="right">{eur(s.data.total)}</Table.Td>
                      <Table.Td ta="right">{eur(nMonths ? Math.round(s.data.total / nMonths) : 0)}</Table.Td>
                      <Table.Td ta="right">{max > 0 ? `${eur(max)} (${shortMonth(maxMonth)})` : "—"}</Table.Td>
                    </Table.Tr>
                  );
                })}
              </Table.Tbody>
            </Table>
            <Text size="xs" c="dimmed">
              {longMonth(data.months[0])} – {longMonth(data.months[data.months.length - 1])} · {nMonths} meses
            </Text>
          </>
        )}
        {data && ready && series.length === 0 && <Text size="sm" c="dimmed">Activa al menos un tipo.</Text>}
      </Stack>
    </Card>
  );
}
