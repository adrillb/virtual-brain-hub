// Buscador de movimientos de la web: misma sintaxis que en la app (texto, fechas, >50, <20…).

import { Badge, Card, Group, Pagination, Stack, Table, Text, TextInput } from "@mantine/core";
import { useDebouncedValue } from "@mantine/hooks";
import { IconSearch } from "@tabler/icons-react";
import { useEffect, useMemo, useState } from "react";
import { LoadState } from "../components";
import { formatMoney } from "../format";
import { categoryById } from "../money/categories";
import { SEARCH_EXAMPLES, searchTxns } from "../money/search";
import type { Txn } from "../money/store";
import { useApi } from "../useApi";

const PAGE = 50;
const dayFmt = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short", year: "numeric" });
const asDate = (iso: string) => new Date(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10)));
const eur = (cents: number) => formatMoney(cents / 100);
const TYPE_COLOR = { expense: "red.7", income: "green.7", set_aside: "blue.7" } as const;

export default function FinanceSearch() {
  const [query, setQuery] = useState("");
  const [debounced] = useDebouncedValue(query, 200);
  const [page, setPage] = useState(1);
  // Se descargan los movimientos al empezar a escribir (y se busca en el navegador).
  const [wanted, setWanted] = useState(false);
  useEffect(() => {
    if (query.trim()) setWanted(true);
  }, [query]);
  const { data, error, loading } = useApi<{ transactions: Txn[] }>(wanted ? "/api/finances/transactions" : null);

  const { results, labels } = useMemo(
    () => (data ? searchTxns(data.transactions, debounced) : { results: [], labels: [] }),
    [data, debounced],
  );
  useEffect(() => setPage(1), [debounced]);

  const totals = useMemo(() => {
    const sum = { expense: 0, income: 0, set_aside: 0 };
    for (const t of results) sum[t.type] += t.cents;
    return sum;
  }, [results]);
  const pages = Math.ceil(results.length / PAGE);

  return (
    <Card withBorder>
      <Stack gap="sm">
        <Text fw={600}>Buscar movimientos</Text>
        <TextInput leftSection={<IconSearch size={16} />} value={query} onChange={(e) => setQuery(e.currentTarget.value)}
          placeholder="Texto de la nota o categoría, fecha (nov 2025, 12/11, 2026) o importe (>50, <20, 12,50)"
          aria-label="Buscar movimientos" />
        {!query.trim() && (
          <Group gap={6}>
            <Text size="xs" c="dimmed">Ejemplos:</Text>
            {SEARCH_EXAMPLES.map((ex) => (
              <Badge key={ex} variant="light" color="gray" style={{ cursor: "pointer", textTransform: "none" }}
                onClick={() => setQuery(ex)}>{ex}</Badge>
            ))}
          </Group>
        )}
        <LoadState loading={loading} error={error} hasData={!!data} />

        {data && debounced.trim() && (
          <>
            <Group gap="md" wrap="wrap">
              <Text size="sm" c="dimmed">{labels.join(" · ")} — <b>{results.length}</b> movimientos</Text>
              {totals.expense > 0 && <Text size="sm" c="red.7" fw={600}>Gastos {eur(totals.expense)}</Text>}
              {totals.income > 0 && <Text size="sm" c="green.7" fw={600}>Ingresos {eur(totals.income)}</Text>}
              {totals.set_aside > 0 && <Text size="sm" c="blue.7" fw={600}>Apartado {eur(totals.set_aside)}</Text>}
            </Group>
            {results.length > 0 && (
              <Table.ScrollContainer minWidth={520}>
                <Table verticalSpacing={4} fz="sm" striped highlightOnHover>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Fecha</Table.Th>
                      <Table.Th>Categoría</Table.Th>
                      <Table.Th>Nota</Table.Th>
                      <Table.Th ta="right">Importe</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {results.slice((page - 1) * PAGE, page * PAGE).map((t) => {
                      const c = categoryById(t.category);
                      return (
                        <Table.Tr key={t.id}>
                          <Table.Td style={{ whiteSpace: "nowrap" }}>{dayFmt.format(asDate(t.date))}</Table.Td>
                          <Table.Td>
                            <Group gap={6} wrap="nowrap">
                              {c && <c.icon size={16} color={c.color} />}
                              {c?.name ?? t.category}
                            </Group>
                          </Table.Td>
                          <Table.Td c={t.note ? undefined : "dimmed"}>{t.note || "—"}</Table.Td>
                          <Table.Td ta="right" c={TYPE_COLOR[t.type]} style={{ whiteSpace: "nowrap" }}>
                            {t.type === "income" ? "" : "−"}{eur(t.cents)}
                          </Table.Td>
                        </Table.Tr>
                      );
                    })}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>
            )}
            {pages > 1 && <Pagination size="sm" total={pages} value={page} onChange={setPage} />}
            {results.length === 0 && <Text size="sm" c="dimmed">No hay movimientos que cumplan todo eso.</Text>}
          </>
        )}
      </Stack>
    </Card>
  );
}
