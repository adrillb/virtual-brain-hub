// Buscador de ToDos, Objetivos y Avisos: descarga el índice al empezar a escribir y filtra en el navegador.
//
// Cada palabra es un filtro y deben cumplirse todos:
//   texto            en el título, la nota, la lista de control, los hitos o el texto del aviso
//   #etiqueta        ToDos con esa etiqueta
//   dic 2026 / 12/11 / 2026-12 / 2027 ...   fecha (límite del ToDo, objetivo del Objetivo, próximo aviso)
//   hecho / hechos   solo hechos (o cumplidos);  pendiente / pendientes   solo sin hacer

import { Badge, Card, Group, Pagination, SegmentedControl, Stack, Text, TextInput, UnstyledButton } from "@mantine/core";
import { useDebouncedValue } from "@mantine/hooks";
import { IconBell, IconCircleCheck, IconListCheck, IconSearch, IconTarget } from "@tabler/icons-react";
import { useEffect, useMemo, useState } from "react";
import { LoadState } from "../components";
import { formatDay } from "../format";
import { fold, parseDateToken } from "../money/search";
import { useApi } from "../useApi";
import type { Reminder } from "./Reminders";

type Kind = "todo" | "goal" | "reminder";
export type SearchTab = "todos" | "goals" | "reminders";

interface Indexed {
  key: string;
  kind: Kind;
  title: string;
  text: string;         // todo lo buscable, ya sin tildes
  tags: string[];
  date: string | null;  // YYYY-MM-DD
  done: boolean;
  detail: string;
}

interface Index {
  todos: { id: number; title: string; note: string; tags: string[]; due_date: string | null; done_at: string | null;
           group: string; items: { title: string }[] }[];
  goals: { id: number; title: string; note: string; target_date: string | null; done_at: string | null;
           progress_value: number | null; milestones: { title: string }[] }[];
  reminders: Reminder[];
}

const GROUP_LABELS: Record<string, string> = {
  today: "Hoy", tomorrow: "Mañana", next_3_days: "Próximos 3 días", week: "Esta semana", month: "Este mes",
  long_term: "Largo plazo",
};
const PAGE = 30;
const EXAMPLES = ["médico", "#casa", "dic 2026", "hechos nov", "pendientes"];
const DONE_WORDS = new Set(["hecho", "hechos", "hecha", "hechas", "cumplido", "cumplidos"]);
const OPEN_WORDS = new Set(["pendiente", "pendientes", "abierto", "abiertos"]);
const SCOPES: { value: "all" | Kind; label: string }[] = [
  { value: "all", label: "Todo" }, { value: "todo", label: "ToDos" },
  { value: "goal", label: "Objetivos" }, { value: "reminder", label: "Avisos" },
];

function build(data: Index): Indexed[] {
  return [
    ...data.todos.map((t) => ({
      key: `t${t.id}`, kind: "todo" as const, title: t.title, tags: t.tags, date: t.due_date, done: !!t.done_at,
      text: fold(`${t.title} ${t.note} ${t.items.map((i) => i.title).join(" ")}`),
      detail: t.done_at ? `hecho el ${formatDay(t.done_at.slice(0, 10))}`
        : [GROUP_LABELS[t.group] ?? (t.group === "overdue" ? "Atrasado" : ""), t.due_date ? formatDay(t.due_date) : ""]
          .filter(Boolean).join(" · "),
    })),
    ...data.goals.map((g) => ({
      key: `g${g.id}`, kind: "goal" as const, title: g.title, tags: [], date: g.target_date, done: !!g.done_at,
      text: fold(`${g.title} ${g.note} ${g.milestones.map((m) => m.title).join(" ")}`),
      detail: [g.done_at ? "cumplido" : g.progress_value != null ? `${g.progress_value} %` : "",
               g.target_date ? `para el ${formatDay(g.target_date)}` : ""].filter(Boolean).join(" · "),
    })),
    ...data.reminders.map((r) => ({
      key: `r${r.id}`, kind: "reminder" as const, title: r.text || r.todo?.title || "Aviso", tags: [],
      date: (r.next_at ?? r.first_at).slice(0, 10), done: !r.active,
      text: fold(`${r.text} ${r.todo?.title ?? ""}`),
      detail: [r.next_at ? `${formatDay(r.next_at.slice(0, 10))} ${r.next_at.slice(11, 16)}` : "ya enviado",
               r.repeat !== "none" ? r.repeat_label : "", r.urgent ? "urgente" : ""].filter(Boolean).join(" · "),
    })),
  ];
}

function parse(query: string) {
  const tokens = fold(query).trim().split(/\s+/).filter(Boolean);
  const tests: ((x: Indexed) => boolean)[] = [];
  const labels: string[] = [];
  for (let i = 0; i < tokens.length; i++) {
    const tok = tokens[i];
    const date = parseDateToken(tokens, i);
    if (date) {
      tests.push((x) => !!x.date && date.test(x.date));
      labels.push(date.label.replace(/^fecha /, ""));
      i = date.next - 1;
    } else if (tok.startsWith("#") && tok.length > 1) {
      tests.push((x) => x.tags.some((g) => fold(g) === tok.slice(1)));
      labels.push(tok);
    } else if (DONE_WORDS.has(tok)) {
      tests.push((x) => x.done);
      labels.push("hechos");
    } else if (OPEN_WORDS.has(tok)) {
      tests.push((x) => !x.done);
      labels.push("pendientes");
    } else {
      tests.push((x) => x.text.includes(tok) || x.tags.some((g) => fold(g).includes(tok)));
      labels.push(`«${tok}»`);
    }
  }
  return { tests, labels };
}

const ICONS = { todo: IconListCheck, goal: IconTarget, reminder: IconBell };
const TABS: Record<Kind, SearchTab> = { todo: "todos", goal: "goals", reminder: "reminders" };

export default function TodoSearch({ onOpen }: { onOpen: (tab: SearchTab) => void }) {
  const [query, setQuery] = useState("");
  const [debounced] = useDebouncedValue(query, 200);
  const [scope, setScope] = useState<"all" | Kind>("all");
  const [page, setPage] = useState(1);
  const [wanted, setWanted] = useState(false);
  useEffect(() => {
    if (query.trim()) setWanted(true);
  }, [query]);
  const { data, error, loading } = useApi<Index>(wanted ? "/api/todos/search-index" : null);
  const items = useMemo(() => (data ? build(data) : []), [data]);

  const { results, labels } = useMemo(() => {
    const { tests, labels } = parse(debounced);
    if (!tests.length) return { results: [], labels };
    const results = items
      .filter((x) => (scope === "all" || x.kind === scope) && tests.every((t) => t(x)))
      .sort((a, b) => Number(a.done) - Number(b.done) || (a.date ?? "9999").localeCompare(b.date ?? "9999"));
    return { results, labels };
  }, [items, debounced, scope]);
  useEffect(() => setPage(1), [debounced, scope]);
  const pages = Math.ceil(results.length / PAGE);

  return (
    <Card withBorder>
      <Stack gap="sm">
        <SegmentedControl size="xs" value={scope} onChange={(v) => setScope(v as "all" | Kind)} data={SCOPES} />
        <TextInput leftSection={<IconSearch size={16} />} value={query} onChange={(e) => setQuery(e.currentTarget.value)}
          placeholder="Texto, #etiqueta, fecha (dic 2026, 12/11), hechos o pendientes" aria-label="Buscar" autoFocus />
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
              {results.length === 0 ? "Nada encontrado" : `${results.length} ${results.length === 1 ? "resultado" : "resultados"}`}
              {labels.length > 0 && ` · ${labels.join(" · ")}`}
            </Text>
            <Stack gap={6}>
              {results.slice((page - 1) * PAGE, page * PAGE).map((x) => {
                const Icon = x.done ? IconCircleCheck : ICONS[x.kind];
                return (
                  <UnstyledButton key={x.key} onClick={() => onOpen(TABS[x.kind])}>
                    <Group gap={8} wrap="nowrap" align="flex-start">
                      <Icon size={16} style={{ flex: "none", marginTop: 3 }}
                        color={x.done ? "var(--mantine-color-dimmed)" : "var(--mantine-color-accent-6)"} />
                      <div style={{ minWidth: 0, flex: 1 }}>
                        <Text size="sm" c={x.done ? "dimmed" : undefined} td={x.done ? "line-through" : undefined}
                          style={{ overflowWrap: "anywhere" }}>{x.title}</Text>
                        <Text size="xs" c="dimmed">
                          {x.detail}{x.tags.length ? ` · ${x.tags.map((g) => `#${g}`).join(" ")}` : ""}
                        </Text>
                      </div>
                    </Group>
                  </UnstyledButton>
                );
              })}
            </Stack>
            {pages > 1 && <Pagination size="sm" total={pages} value={page} onChange={setPage} />}
          </>
        )}
      </Stack>
    </Card>
  );
}
