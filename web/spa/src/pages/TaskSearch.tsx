// Buscador de tareas de MeisterTask: se descarga el índice (abiertas y completadas) al empezar a escribir
// y se filtra en el navegador. Sin el modelo de IA.
//
// Cada palabra es un filtro y deben cumplirse todos:
//   texto              en el nombre, las notas, el proyecto o la sección (sin tildes ni mayúsculas)
//   nov / nov 2025 / 12/11 / 11/2025 / 2026 / 2025-11-12    fecha de vencimiento
//   hecha / hechas / completada     solo completadas;  abierta / pendiente  solo abiertas
//   sinfecha           sin fecha de vencimiento

import { Anchor, Badge, Card, Group, Pagination, SegmentedControl, Stack, Text, TextInput } from "@mantine/core";
import { useDebouncedValue } from "@mantine/hooks";
import { IconCircleCheck, IconSearch } from "@tabler/icons-react";
import { useEffect, useMemo, useState } from "react";
import { LoadState } from "../components";
import { formatDay } from "../format";
import { fold, parseDateToken } from "../money/search";
import { useApi } from "../useApi";

interface IndexedTask {
  id: number;
  name: string;
  notes: string;
  project_name: string;
  section_name: string;
  due_local_date: string | null;
  due_local_time: string | null;
  done: boolean;
  done_date: string | null;
  token: string | null;
}

const PAGE = 30;
const EXAMPLES = ["comprar", "dic 2026", "hechas nov", "sinfecha", "12/11"];
const DONE_WORDS = new Set(["hecha", "hechas", "completada", "completadas", "terminada", "terminadas"]);
const OPEN_WORDS = new Set(["abierta", "abiertas", "pendiente", "pendientes"]);

type Test = (t: IndexedTask) => boolean;

function parse(query: string): { tests: Test[]; labels: string[] } {
  const tokens = fold(query).trim().split(/\s+/).filter(Boolean);
  const tests: Test[] = [];
  const labels: string[] = [];
  for (let i = 0; i < tokens.length; i++) {
    const tok = tokens[i];
    const date = parseDateToken(tokens, i);
    if (date) {
      tests.push((t) => !!t.due_local_date && date.test(t.due_local_date));
      labels.push(`vence ${date.label.replace(/^fecha /, "")}`);
      i = date.next - 1;
    } else if (DONE_WORDS.has(tok)) {
      tests.push((t) => t.done);
      labels.push("completadas");
    } else if (OPEN_WORDS.has(tok)) {
      tests.push((t) => !t.done);
      labels.push("abiertas");
    } else if (tok === "sinfecha") {
      tests.push((t) => !t.due_local_date);
      labels.push("sin fecha");
    } else {
      tests.push((t) => fold(`${t.name} ${t.notes} ${t.project_name} ${t.section_name}`).includes(tok));
      labels.push(`«${tok}»`);
    }
  }
  return { tests, labels };
}

export default function TaskSearch() {
  const [query, setQuery] = useState("");
  const [debounced] = useDebouncedValue(query, 200);
  const [scope, setScope] = useState<"all" | "open">("all");
  const [page, setPage] = useState(1);
  const [wanted, setWanted] = useState(false);
  useEffect(() => {
    if (query.trim()) setWanted(true);
  }, [query]);
  const { data, error, loading } = useApi<{ tasks: IndexedTask[] }>(
    wanted ? `/api/tasks/search-index?include_done=${scope === "all"}` : null,
  );

  const { results, labels } = useMemo(() => {
    if (!data) return { results: [], labels: [] };
    const { tests, labels } = parse(debounced);
    if (!tests.length) return { results: [], labels };
    // Primero las abiertas (por vencimiento), luego las completadas (las más recientes antes).
    const results = data.tasks.filter((t) => tests.every((test) => test(t))).sort((a, b) => {
      if (a.done !== b.done) return a.done ? 1 : -1;
      if (a.done) return (b.done_date ?? "").localeCompare(a.done_date ?? "");
      return (a.due_local_date ?? "9999").localeCompare(b.due_local_date ?? "9999");
    });
    return { results, labels };
  }, [data, debounced]);
  useEffect(() => setPage(1), [debounced, scope]);
  const pages = Math.ceil(results.length / PAGE);

  return (
    <Card withBorder>
      <Stack gap="sm">
        <Group justify="space-between">
          <Text fw={600}>Buscar tareas</Text>
          <SegmentedControl size="xs" value={scope} onChange={(v) => setScope(v as "all" | "open")}
            data={[{ value: "all", label: "Todas" }, { value: "open", label: "Solo abiertas" }]} />
        </Group>
        <TextInput leftSection={<IconSearch size={16} />} value={query} onChange={(e) => setQuery(e.currentTarget.value)}
          placeholder="Nombre, proyecto o sección; fecha de vencimiento (dic 2026, 12/11); hechas, abiertas, sinfecha"
          aria-label="Buscar tareas" />
        {!query.trim() && (
          <Group gap={6}>
            <Text size="xs" c="dimmed">Ejemplos:</Text>
            {EXAMPLES.map((ex) => (
              <Badge key={ex} variant="light" color="gray" style={{ cursor: "pointer", textTransform: "none" }}
                onClick={() => setQuery(ex)}>{ex}</Badge>
            ))}
          </Group>
        )}
        <LoadState loading={loading} error={error} hasData={!!data} />
        {data && debounced.trim() && (
          <>
            <Text size="xs" c="dimmed">
              {results.length === 0 ? "Nada encontrado" : `${results.length} ${results.length === 1 ? "tarea" : "tareas"}`}
              {labels.length > 0 && ` · ${labels.join(" · ")}`}
            </Text>
            <Stack gap={6}>
              {results.slice((page - 1) * PAGE, page * PAGE).map((t) => (
                <Group key={t.id} justify="space-between" wrap="nowrap" gap="xs" align="flex-start">
                  <Group gap={6} wrap="nowrap" style={{ minWidth: 0 }} align="flex-start">
                    {t.done && <IconCircleCheck size={16} color="var(--mantine-color-teal-6)" style={{ flex: "none", marginTop: 2 }} />}
                    <div style={{ minWidth: 0 }}>
                      {t.token ? (
                        <Anchor href={`https://www.meistertask.com/app/task/${t.token}`} target="_blank" rel="noreferrer"
                          size="sm" c={t.done ? "dimmed" : undefined} td={t.done ? "line-through" : undefined}
                          style={{ display: "block", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                          {t.name}
                        </Anchor>
                      ) : (
                        <Text size="sm" truncate c={t.done ? "dimmed" : undefined} td={t.done ? "line-through" : undefined}>{t.name}</Text>
                      )}
                      <Text size="xs" c="dimmed" truncate>
                        {t.project_name}{t.section_name ? ` · ${t.section_name}` : ""}
                        {t.done && t.done_date ? ` · hecha el ${formatDay(t.done_date)}` : ""}
                      </Text>
                    </div>
                  </Group>
                  <Text size="xs" c="dimmed" style={{ whiteSpace: "nowrap" }}>
                    {t.due_local_date ? formatDay(t.due_local_date) : ""}
                    {t.due_local_time ? ` ${t.due_local_time}` : ""}
                  </Text>
                </Group>
              ))}
            </Stack>
            {pages > 1 && <Pagination size="sm" total={pages} value={page} onChange={setPage} />}
          </>
        )}
      </Stack>
    </Card>
  );
}
