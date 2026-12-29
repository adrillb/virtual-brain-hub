// Archivo: lo que se quiere guardar o recordar, en colecciones. Portada -> lista de una colección -> ficha.
// Se descarga todo de una vez (son pocas fichas), así que navegar, filtrar y buscar es inmediato.

import {
  ActionIcon, Anchor, Badge, Button, Card, Checkbox, Collapse, Group, Menu, SegmentedControl, Select, Stack, TagsInput, Text, TextInput, Title,
  UnstyledButton,
} from "@mantine/core";
import {
  IconArrowBackUp, IconArrowLeft, IconCheck, IconChevronDown, IconChevronRight, IconCopy, IconDots, IconFilter, IconLink, IconPencil, IconPlane, IconPlus,
  IconSearch, IconSettings, IconTrash, IconX,
} from "@tabler/icons-react";
import { type FormEvent, type ReactNode, useMemo, useRef, useState } from "react";
import { Navigate, Route, Routes, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import {
  type Collection, dayText, type Entry, errText, type Field, iconOf, type Item, listOf, matches, type Overview, searchText, shortValue,
  type Sort, sorter, summary, type Visit,
} from "../archive/data";
import { badLink, NO_VISIT, readyValues, ValueFields, type Values, VisitFields } from "../archive/forms";
import { LoadState } from "../components";
import { askDelete, choose } from "../dialogs";
import NoteInput, { LinkedText, type NoteHandle } from "../NoteInput";
import { useApi } from "../useApi";

interface Ctx {
  data: Overview;
  /** Guarda y deja la ficha devuelta ya puesta. Devuelve null si falla (y enseña el error). */
  save: (path: string, body: object) => Promise<Entry | null>;
  remove: (entry: Entry) => Promise<boolean>;
}

export default function ArchivePage() {
  const { data, error, loading, reload } = useApi<Overview>("/api/archive/overview");
  // Lo guardado desde aquí se ve al momento; la recarga trae después el resto (p. ej. una ciudad nueva en las opciones).
  const [recent, setRecent] = useState<{ base: Overview | null; changed: Record<number, Entry | null> }>({ base: null, changed: {} });
  const [problem, setProblem] = useState<string | null>(null);
  const merged = useMemo<Overview | null>(() => {
    if (!data || recent.base !== data) return data;
    const known = new Set(data.entries.map((e) => e.id));
    return { ...data, entries: [
      ...data.entries.map((e) => (e.id in recent.changed ? recent.changed[e.id] : e)).filter((e): e is Entry => !!e),
      ...Object.values(recent.changed).filter((e): e is Entry => !!e && !known.has(e.id))] };
  }, [data, recent]);
  const latest = useRef(data);
  latest.current = data;
  const note = (id: number, entry: Entry | null) => {
    setProblem(null);
    setRecent((r) => ({ base: latest.current, changed: { ...(r.base === latest.current ? r.changed : {}), [id]: entry } }));
    reload();
  };
  const save: Ctx["save"] = async (path, body) => {
    try {
      const { entry } = await api.post<{ entry: Entry }>(`/api/archive/${path}`, body);
      note(entry.id, entry);
      return entry;
    } catch (e) {
      setProblem(errText(e));
      return null;
    }
  };
  const remove: Ctx["remove"] = async (entry) => {
    try {
      await api.post("/api/archive/entries/delete", { id: entry.id });
      note(entry.id, null);
      return true;
    } catch (e) {
      setProblem(errText(e));
      return false;
    }
  };

  const ctx = merged && { data: merged, save, remove };
  return (
    <Stack gap="md" maw={760} mx="auto">
      <LoadState loading={loading} error={merged ? null : error} hasData={!!merged} />
      {ctx && (
        <Routes>
          <Route index element={<Cover ctx={ctx} />} />
          <Route path="c/:id" element={<CollectionView ctx={ctx} />} />
          <Route path="f/:id" element={<EntryView ctx={ctx} />} />
          <Route path="*" element={<Navigate to="/archivo" replace />} />
        </Routes>
      )}
      {problem && <Text size="sm" c="red" role="alert">{problem}</Text>}
    </Stack>
  );
}

function Header({ back, title, children }: { back?: string; title: string; children?: ReactNode }) {
  const navigate = useNavigate();
  return (
    <Group gap="xs" wrap="nowrap">
      {back && (
        <ActionIcon variant="subtle" color="gray" size="lg" onClick={() => navigate(back)} aria-label="Volver"><IconArrowLeft size={22} /></ActionIcon>
      )}
      <Title order={2} style={{ flex: 1, minWidth: 0, overflowWrap: "anywhere" }}>{title}</Title>
      {children}
    </Group>
  );
}

function Row({ entry, collection, showCollection }: { entry: Entry; collection: Collection; showCollection?: boolean }) {
  const navigate = useNavigate();
  const Icon = iconOf(collection.icon);
  const text = [showCollection && collection.name, summary(entry, collection)].filter(Boolean).join(" · ");
  return (
    <UnstyledButton onClick={() => navigate(`/archivo/f/${entry.id}`)} py={10}
      style={{ borderBottom: "1px solid var(--mantine-color-default-border)" }}>
      <Group gap="sm" wrap="nowrap">
        {showCollection && <Icon size={18} color="var(--mantine-color-dimmed)" style={{ flex: "none" }} />}
        <div style={{ flex: 1, minWidth: 0 }}>
          <Text fw={500} style={{ overflowWrap: "anywhere" }}>{entry.title}</Text>
          {text && <Text size="sm" c="dimmed" lineClamp={1}>{text}</Text>}
        </div>
        <IconChevronRight size={18} color="var(--mantine-color-dimmed)" style={{ flex: "none" }} />
      </Group>
    </UnstyledButton>
  );
}

// ---------------------------------------------------------------------------------------
// Portada
// ---------------------------------------------------------------------------------------

function Cover({ ctx: { data } }: { ctx: Ctx }) {
  const navigate = useNavigate();
  const [query, setQuery] = useState<string | null>(null); // null = buscador cerrado
  const byId = new Map(data.collections.map((c) => [c.id, c]));
  const found = query?.trim() ? data.entries.filter((e) => matches(searchText(e, byId.get(e.collection_id)!), query)) : null;
  return (
    <>
      <Header title="Archivo">
        <ActionIcon variant="light" color="gray" size="lg" aria-label={query === null ? "Buscar" : "Cerrar el buscador"}
          onClick={() => setQuery(query === null ? "" : null)}>{query === null ? <IconSearch size={18} /> : <IconX size={18} />}</ActionIcon>
        <ActionIcon variant="light" color="gray" size="lg" aria-label="Ajustes del Archivo" onClick={() => navigate("/ajustes/archivo")}>
          <IconSettings size={18} />
        </ActionIcon>
      </Header>
      {query !== null && (
        <TextInput autoFocus value={query} onChange={(e) => setQuery(e.currentTarget.value)} leftSection={<IconSearch size={16} />}
          placeholder="Nombre, ciudad, #etiqueta, con quién…" aria-label="Buscar en el Archivo" />
      )}
      {found ? (
        <Card withBorder padding="sm">
          <Text size="xs" c="dimmed">{found.length === 0 ? "Nada encontrado" : `${found.length} ${found.length === 1 ? "ficha" : "fichas"}`}</Text>
          <Stack gap={0}>{found.slice(0, 60).map((e) => <Row key={e.id} entry={e} collection={byId.get(e.collection_id)!} showCollection />)}</Stack>
        </Card>
      ) : (
        <Card withBorder padding="sm">
          <Stack gap={0}>
            {data.collections.map((c) => {
              const Icon = iconOf(c.icon);
              const mine = data.entries.filter((e) => e.collection_id === c.id);
              const done = mine.filter((e) => e.done).length;
              return (
                <UnstyledButton key={c.id} onClick={() => navigate(`/archivo/c/${c.id}`)} py={12}
                  style={{ borderBottom: "1px solid var(--mantine-color-default-border)" }}>
                  <Group gap="md" wrap="nowrap">
                    <Icon size={26} stroke={1.6} color="var(--mantine-color-vb-archivo-text)" style={{ flex: "none" }} />
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <Text fw={600} fz="lg" lh={1.3}>{c.name}</Text>
                      <Text size="sm" c="dimmed">
                        {mine.length ? `${c.todo_label}: ${mine.length - done} · ${c.done_label}: ${done}` : "Vacía"}
                      </Text>
                    </div>
                    <IconChevronRight size={20} color="var(--mantine-color-dimmed)" style={{ flex: "none" }} />
                  </Group>
                </UnstyledButton>
              );
            })}
            {data.collections.length === 0 && <Text c="dimmed" py="md" ta="center">No hay colecciones. Créalas en Ajustes › Archivo.</Text>}
          </Stack>
        </Card>
      )}
    </>
  );
}

// ---------------------------------------------------------------------------------------
// Lista de una colección
// ---------------------------------------------------------------------------------------

// Lo elegido en cada lista se recuerda al volver de una ficha (hasta cerrar la web).
interface ListState {
  done: boolean;
  text: string;
  tag: string | null;
  values: Record<string, string>;
  sort: Sort;
  open: boolean;
}
const FRESH: ListState = { done: false, text: "", tag: null, values: {}, sort: "recent", open: false };
const remembered = new Map<number, ListState>();

function CollectionView({ ctx }: { ctx: Ctx }) {
  const id = Number(useParams().id);
  const collection = ctx.data.collections.find((c) => c.id === id);
  if (!collection) return <Navigate to="/archivo" replace />;
  return <EntryList key={id} ctx={ctx} collection={collection} />;
}

function EntryList({ ctx, collection }: { ctx: Ctx; collection: Collection }) {
  const [state, setState] = useState<ListState>(() => remembered.get(collection.id) ?? FRESH);
  const [adding, setAdding] = useState(false);
  const set = (patch: Partial<ListState>) => {
    const next = { ...state, ...patch };
    remembered.set(collection.id, next);
    setState(next);
  };
  const all = ctx.data.entries.filter((e) => e.collection_id === collection.id);
  const tags = [...new Set(all.flatMap((e) => e.tags))].sort((a, b) => a.localeCompare(b, "es"));
  // Solo se ofrece filtrar por lo que alguna ficha tiene puesto.
  const choices = collection.fields.filter((f) => f.kind === "choice").map((f) => ({
    field: f, used: [...new Set(all.map((e) => e.values[f.id]).filter((v): v is string => typeof v === "string"))].sort((a, b) => a.localeCompare(b, "es")),
  })).filter((c) => c.used.length > 0);
  const active = [state.text.trim(), state.tag, ...Object.values(state.values)].filter(Boolean).length;
  const filtered = all.filter((e) => (!state.tag || e.tags.includes(state.tag))
    && Object.entries(state.values).every(([f, v]) => !v || e.values[f] === v)
    && (!state.text.trim() || matches(searchText(e, collection), state.text)));
  const shown = filtered.filter((e) => e.done === state.done).sort(sorter(collection, state.done, state.sort));
  const count = (done: boolean) => filtered.filter((e) => e.done === done).length;

  return (
    <>
      <Header back="/archivo" title={collection.name}>
        {!adding && <Button color="accent" leftSection={<IconPlus size={16} />} onClick={() => setAdding(true)} style={{ flex: "none" }}>Nuevo</Button>}
      </Header>
      <Collapse expanded={adding}>
        {adding && <NewEntry ctx={ctx} collection={collection} startDone={state.done} onClose={() => setAdding(false)}
          onAdded={(e) => {
            setAdding(false);
            set({ ...FRESH, done: e.done, sort: state.sort });
          }} />}
      </Collapse>
      <Group gap="xs">
        <SegmentedControl value={state.done ? "done" : "todo"} onChange={(v) => set({ done: v === "done" })} style={{ flex: 1 }}
          data={[{ value: "todo", label: `${collection.todo_label} (${count(false)})` }, { value: "done", label: `${collection.done_label} (${count(true)})` }]} />
        <ActionIcon size="lg" variant={active || state.open ? "light" : "default"} color={active ? "accent" : "gray"}
          aria-label={state.open ? "Cerrar los filtros" : "Filtrar y ordenar"} aria-expanded={state.open} onClick={() => set({ open: !state.open })}>
          <IconFilter size={18} />
        </ActionIcon>
      </Group>
      <Collapse expanded={state.open}>
        <Card withBorder padding="sm">
          <Stack gap="xs">
            <TextInput size="sm" placeholder="Buscar" aria-label="Buscar en esta colección" value={state.text} leftSection={<IconSearch size={14} />}
              onChange={(e) => set({ text: e.currentTarget.value })} />
            <Group grow gap="xs">
              {choices.map(({ field, used }) => (
                <Select key={field.id} size="sm" label={field.name} placeholder="Todo" clearable data={used} miw={130}
                  value={state.values[field.id] ?? null} onChange={(v) => set({ values: { ...state.values, [field.id]: v ?? "" } })} />
              ))}
              {tags.length > 0 && <Select size="sm" label="Etiqueta" placeholder="Todas" clearable data={tags} value={state.tag} miw={130} onChange={(tag) => set({ tag })} />}
              <Select size="sm" label="Orden" allowDeselect={false} value={state.sort} miw={130} onChange={(v) => v && set({ sort: v as Sort })}
                data={[{ value: "recent", label: collection.holds ? "Por fecha" : "Más recientes" }, { value: "name", label: "Por nombre" }, { value: "rating", label: "Mejor nota" }]} />
            </Group>
            {active > 0 && <Button size="compact-sm" variant="subtle" color="gray" style={{ alignSelf: "flex-start" }}
              onClick={() => set({ text: "", tag: null, values: {} })}>Quitar los filtros</Button>}
          </Stack>
        </Card>
      </Collapse>
      <Stack gap={0}>
        {shown.map((e) => <Row key={e.id} entry={e} collection={collection} />)}
        {shown.length === 0 && <Text c="dimmed" ta="center" py="lg">{active ? "Nada con esos filtros." : "Aún no hay nada aquí."}</Text>}
      </Stack>
    </>
  );
}

function NewEntry({ ctx, collection, startDone, onClose, onAdded }: {
  ctx: Ctx; collection: Collection; startDone: boolean; onClose: () => void; onAdded: (entry: Entry) => void;
}) {
  const [title, setTitle] = useState("");
  const [done, setDone] = useState(startDone);
  const [visit, setVisit] = useState(NO_VISIT);
  const [more, setMore] = useState(false);
  const [values, setValues] = useState<Values>({});
  const [tags, setTags] = useState<string[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const noteRef = useRef<NoteHandle>(null);
  const allTags = [...new Set(ctx.data.entries.flatMap((e) => e.tags))];
  const ready = !!title.trim() && !badLink(collection.fields, values);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!ready || busy) return;
    setBusy(true);
    let entry = await ctx.save("entries", { collection_id: collection.id, title, done, tags, note: noteRef.current?.final() ?? text,
      values: readyValues(collection.fields, values) });
    // La ficha ya está: si fallara esto, se queda hecha y la vez se añade desde ella.
    if (entry && done && (visit.day || visit.rating || visit.who.length || visit.comment.trim()))
      entry = (await ctx.save("visits", { entry_id: entry.id, ...visit })) ?? entry;
    setBusy(false);
    if (entry) onAdded(entry);
  };
  return (
    <Card withBorder padding="md">
      <form onSubmit={submit}>
        <Stack gap="sm">
          <TextInput label="Nombre" value={title} autoFocus maxLength={200} onChange={(e) => setTitle(e.currentTarget.value)} />
          <SegmentedControl value={done ? "done" : "todo"} onChange={(v) => setDone(v === "done")}
            data={[{ value: "todo", label: collection.todo_label }, { value: "done", label: collection.done_label }]} />
          {done && <VisitFields value={visit} today={ctx.data.today} onChange={setVisit} />}
          <Button variant="subtle" color="gray" size="compact-sm" style={{ alignSelf: "flex-start" }} aria-expanded={more} onClick={() => setMore(!more)}
            rightSection={<IconChevronDown size={14} style={{ transform: more ? "rotate(180deg)" : undefined }} />}>Más datos</Button>
          <Collapse expanded={more}>
            <Stack gap="sm">
              <ValueFields fields={collection.fields} values={values} onChange={setValues} />
              <TagsInput label="Etiquetas" data={allTags} value={tags} onChange={setTags} acceptValueOnBlur splitChars={[","]} enterKeyHint="enter" />
              <NoteInput ref={noteRef} label="Notas" minRows={2} value={text} onChange={setText} />
            </Stack>
          </Collapse>
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>Cancelar</Button>
            <Button type="submit" color="accent" loading={busy} disabled={!ready}>Añadir</Button>
          </Group>
        </Stack>
      </form>
    </Card>
  );
}

// ---------------------------------------------------------------------------------------
// Ficha
// ---------------------------------------------------------------------------------------

function EntryView({ ctx }: { ctx: Ctx }) {
  const id = Number(useParams().id);
  const entry = ctx.data.entries.find((e) => e.id === id);
  const collection = entry && ctx.data.collections.find((c) => c.id === entry.collection_id);
  const list = useRef("/archivo"); // al borrarla se vuelve a su lista
  if (collection) list.current = `/archivo/c/${collection.id}`;
  if (!entry || !collection) return <Navigate to={list.current} replace />;
  return <EntryCard key={id} ctx={ctx} entry={entry} collection={collection} />;
}

function Block({ title, action, children }: { title: string; action?: ReactNode; children?: ReactNode }) {
  return (
    <Card withBorder padding="md">
      <Group justify="space-between" wrap="nowrap" mb={children ? 6 : 0}><Text fw={600}>{title}</Text>{action}</Group>
      {children}
    </Card>
  );
}

function EntryCard({ ctx, entry, collection }: { ctx: Ctx; entry: Entry; collection: Collection }) {
  const navigate = useNavigate();
  const [editing, setEditing] = useState(false);
  const { entries, collections } = ctx.data;
  const back = `/archivo/c/${collection.id}`;
  const parent = entries.find((e) => e.id === entry.parent_id);
  const trips = entries.filter((e) => collections.find((c) => c.id === e.collection_id)?.holds);
  const short = collection.fields.filter((f) => f.kind !== "text").map((f) => shortValue(f, entry.values[f.id])).filter(Boolean);
  const texts = collection.fields.filter((f) => f.kind === "text" && entry.values[f.id]);
  const links = collection.fields.filter((f) => f.kind === "link" && entry.values[f.id]);
  const longs = collection.fields.filter((f) => f.kind === "long" && entry.values[f.id]);
  const lists = collection.fields.filter((f) => f.kind === "list");
  const holder = collections.find((c) => c.holds);

  const place = async () => {
    const picked = await choose({ title: "¿Dentro de cuál?", options: trips.map((t) => ({ value: String(t.id), label: t.title })) });
    if (picked) await ctx.save("entries", { id: entry.id, parent_id: Number(picked) });
  };

  if (editing) return <EditEntry ctx={ctx} entry={entry} collection={collection} onClose={() => setEditing(false)} />;
  return (
    <>
      <Header back={back} title={entry.title}>
        <Menu position="bottom-end" withinPortal>
          <Menu.Target><ActionIcon variant="subtle" color="gray" size="lg" aria-label="Opciones"><IconDots size={20} /></ActionIcon></Menu.Target>
          <Menu.Dropdown>
            <Menu.Item leftSection={<IconPencil size={14} />} onClick={() => setEditing(true)}>Editar</Menu.Item>
            <Menu.Item leftSection={entry.done ? <IconArrowBackUp size={14} /> : <IconCheck size={14} />}
              onClick={() => ctx.save("entries", { id: entry.id, done: !entry.done })}>
              Pasar a «{entry.done ? collection.todo_label : collection.done_label}»
            </Menu.Item>
            {!collection.holds && !parent && trips.length > 0 && (
              <Menu.Item leftSection={<IconPlane size={14} />} onClick={place}>Meter en {holder?.name ?? "un grupo"}</Menu.Item>
            )}
            {parent && (
              <Menu.Item leftSection={<IconX size={14} />} onClick={() => ctx.save("entries", { id: entry.id, parent_id: null })}>
                Sacar de «{parent.title}»
              </Menu.Item>
            )}
            <Menu.Item color="red" leftSection={<IconTrash size={14} />} onClick={async () => {
              if (await askDelete("¿Borrar esta ficha?", `«${entry.title}»`) && await ctx.remove(entry)) navigate(back, { replace: true });
            }}>Borrar</Menu.Item>
          </Menu.Dropdown>
        </Menu>
      </Header>

      <Stack gap={6}>
        <Group gap={6}>
          <Badge variant="light" color={entry.done ? "teal" : "gray"} style={{ textTransform: "none" }}>
            {entry.done ? collection.done_label : collection.todo_label}
          </Badge>
          {entry.tags.map((t) => <Badge key={t} variant="light" color="accent" style={{ textTransform: "none" }}>#{t}</Badge>)}
          {parent && <Anchor size="sm" component="button" onClick={() => navigate(`/archivo/f/${parent.id}`)}>En «{parent.title}»</Anchor>}
        </Group>
        {short.length > 0 && <Text c="dimmed">{short.join(" · ")}</Text>}
        {texts.map((f) => <Text key={f.id} size="sm"><Text span c="dimmed" inherit>{f.name}: </Text><LinkedText>{String(entry.values[f.id])}</LinkedText></Text>)}
        {links.length > 0 && (
          <Group gap="xs">
            {links.map((f) => (
              <Button key={f.id} component="a" href={String(entry.values[f.id])} target="_blank" rel="noopener noreferrer" size="xs" variant="default"
                leftSection={<IconLink size={14} />}>{f.name}</Button>
            ))}
          </Group>
        )}
      </Stack>

      {entry.note && <Block title="Notas"><LongText>{entry.note}</LongText></Block>}
      {lists.map((f) => <ListBlock key={f.id} ctx={ctx} entry={entry} field={f} />)}
      {longs.map((f) => <Block key={f.id} title={f.name}><LongText>{String(entry.values[f.id])}</LongText></Block>)}
      {collection.holds && <Inside ctx={ctx} entry={entry} />}
      <Visits ctx={ctx} entry={entry} collection={collection} />
    </>
  );
}

const LongText = ({ children }: { children: string }) => (
  <Text size="sm" style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}><LinkedText>{children}</LinkedText></Text>
);

// Ingredientes, equipaje…: se marca aquí mismo, sin entrar a editar. Vacía solo se enseña si se puede copiar de otra ficha.
function ListBlock({ ctx, entry, field }: { ctx: Ctx; entry: Entry; field: Field }) {
  const saved = listOf(entry, field);
  const [draft, setDraft] = useState<Item[] | null>(null); // lo marcado mientras se guarda
  const sending = useRef<Promise<unknown>>(Promise.resolve());
  const turn = useRef(0);
  const items = draft ?? saved;
  const others = ctx.data.entries.filter((e) => e.id !== entry.id && listOf(e, field).length > 0);
  // En fila, y cada envío con la lista completa: marcar varios seguidos no pierde ninguno.
  const send = (next: Item[]) => {
    const mine = ++turn.current;
    setDraft(next);
    sending.current = sending.current.then(() => ctx.save("entries", { id: entry.id, values: { [field.id]: next } }))
      .then(() => mine === turn.current && setDraft(null));
  };
  const copy = async () => {
    const picked = await choose({ title: `¿De cuál copio «${field.name}»?`,
      options: others.map((e) => ({ value: String(e.id), label: e.title, hint: String(listOf(e, field).length) })) });
    const source = others.find((e) => String(e.id) === picked);
    if (!source) return;
    const have = new Set(items.map((i) => i.title.toLowerCase()));
    send([...items, ...listOf(source, field).filter((i) => !have.has(i.title.toLowerCase())).map((i) => ({ title: i.title, done: false }))]);
  };
  if (!items.length && !others.length) return null;
  const done = items.filter((i) => i.done).length;
  return (
    <Block title={field.name} action={items.length > 0 && <Text size="sm" c="dimmed">{done}/{items.length}</Text>}>
      <Stack gap={8}>
        {items.map((it, i) => (
          <Checkbox key={i} color="accent" checked={it.done} label={it.title} styles={it.done ? { label: { color: "var(--mantine-color-dimmed)" } } : undefined}
            onChange={(e) => {
              const checked = e.currentTarget.checked;
              send(items.map((x, j) => (j === i ? { ...x, done: checked } : x)));
            }} />
        ))}
        {(others.length > 0 || done > 0) && (
          <Group gap="xs">
            {others.length > 0 && <Button size="compact-sm" variant="subtle" color="gray" leftSection={<IconCopy size={14} />} onClick={copy}>Copiar de otra ficha</Button>}
            {done > 0 && <Button size="compact-sm" variant="subtle" color="gray" onClick={() => send(items.map((i) => ({ ...i, done: false })))}>Desmarcar todo</Button>}
          </Group>
        )}
      </Stack>
    </Block>
  );
}

// Lo que hay dentro de un viaje: restaurantes, planes… que ya tienen su ficha.
function Inside({ ctx, entry }: { ctx: Ctx; entry: Entry }) {
  const { entries, collections } = ctx.data;
  const byId = new Map(collections.map((c) => [c.id, c]));
  const inside = entries.filter((e) => e.parent_id === entry.id);
  const free = entries.filter((e) => e.parent_id === null && !byId.get(e.collection_id)!.holds);
  return (
    <Block title="Sitios y planes">
      <Stack gap={0}>
        {inside.map((e) => <Row key={e.id} entry={e} collection={byId.get(e.collection_id)!} showCollection />)}
        {free.length > 0 ? (
          <Select mt={inside.length ? "sm" : 0} size="sm" searchable placeholder="Añadir una ficha que ya tengas" aria-label="Añadir una ficha"
            nothingFoundMessage="Ninguna" value={null}
            data={collections.filter((c) => !c.holds).map((c) => ({ group: c.name,
              items: free.filter((e) => e.collection_id === c.id).map((e) => ({ value: String(e.id), label: e.title })) })).filter((g) => g.items.length)}
            onChange={(v) => v && ctx.save("entries", { id: Number(v), parent_id: entry.id })} />
        ) : inside.length === 0 && <Text size="sm" c="dimmed">Aquí saldrán los restaurantes y planes que metas en él.</Text>}
      </Stack>
    </Block>
  );
}

function Visits({ ctx, entry, collection }: { ctx: Ctx; entry: Entry; collection: Collection }) {
  const [editing, setEditing] = useState<number | "new" | null>(null);
  const [draft, setDraft] = useState(NO_VISIT);
  const [busy, setBusy] = useState(false);
  const start = (v: Visit | null) => {
    setDraft(v ? { day: v.day, rating: v.rating, who: v.who, comment: v.comment } : { ...NO_VISIT, day: ctx.data.today });
    setEditing(v ? v.id : "new");
  };
  const submit = async () => {
    setBusy(true);
    const ok = await ctx.save("visits", { entry_id: entry.id, ...(editing === "new" ? {} : { id: editing }), ...draft });
    setBusy(false);
    if (ok) setEditing(null);
  };
  const form = (
    <Stack gap="sm" py="xs">
      <VisitFields value={draft} today={ctx.data.today} onChange={setDraft} />
      <Group justify="flex-end" gap="xs">
        <Button size="sm" variant="default" onClick={() => setEditing(null)}>Cancelar</Button>
        <Button size="sm" color="accent" loading={busy} onClick={submit}>Guardar</Button>
      </Group>
    </Stack>
  );
  return (
    <Block title={collection.done_label} action={editing === null && (
      <Button size="compact-sm" variant="light" color="accent" leftSection={<IconPlus size={14} />} onClick={() => start(null)}>
        {entry.visits.length ? "Otra vez" : "Apuntar"}
      </Button>
    )}>
      {(entry.visits.length > 0 || editing !== null) && (
        <Stack gap="xs">
          {editing === "new" && form}
          {entry.visits.map((v) => editing === v.id ? <div key={v.id}>{form}</div> : (
            <Group key={v.id} gap="xs" wrap="nowrap" align="flex-start">
              <div style={{ flex: 1, minWidth: 0 }}>
                <Text size="sm" fw={500}>
                  {[v.day ? dayText(v.day) : "Sin fecha", v.rating && `${v.rating}/10`, v.who.length && `con ${v.who.join(", ")}`].filter(Boolean).join(" · ")}
                </Text>
                {v.comment && <LongText>{v.comment}</LongText>}
              </div>
              <ActionIcon variant="subtle" color="gray" aria-label="Cambiar" onClick={() => start(v)}><IconPencil size={15} /></ActionIcon>
              <ActionIcon variant="subtle" color="gray" aria-label="Quitar" onClick={async () =>
                await askDelete("¿Quitar esta vez?", v.day ? dayText(v.day) : undefined, "Quitar") && ctx.save("visits/delete", { entry_id: entry.id, id: v.id })}>
                <IconTrash size={15} />
              </ActionIcon>
            </Group>
          ))}
        </Stack>
      )}
    </Block>
  );
}

function EditEntry({ ctx, entry, collection, onClose }: { ctx: Ctx; entry: Entry; collection: Collection; onClose: () => void }) {
  const [title, setTitle] = useState(entry.title);
  const [values, setValues] = useState<Values>(entry.values);
  const [tags, setTags] = useState(entry.tags);
  const [text, setText] = useState(entry.note);
  const [busy, setBusy] = useState(false);
  const noteRef = useRef<NoteHandle>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    // Solo los campos tocados: lo demás puede haber cambiado en otro dispositivo.
    const changed = Object.fromEntries(Object.entries(values).filter(([k, v]) => v !== entry.values[k]));
    const ok = await ctx.save("entries", { id: entry.id, title, tags, note: noteRef.current?.final() ?? text, values: readyValues(collection.fields, changed) });
    setBusy(false);
    if (ok) onClose();
  };
  return (
    <>
      <Header title="Editar ficha" />
      <Card withBorder padding="md">
        <form onSubmit={submit}>
          <Stack gap="sm">
            <TextInput label="Nombre" value={title} maxLength={200} onChange={(e) => setTitle(e.currentTarget.value)} />
            <ValueFields fields={collection.fields} values={values} onChange={setValues} />
            <TagsInput label="Etiquetas" data={[...new Set(ctx.data.entries.flatMap((e) => e.tags))]} value={tags} onChange={setTags}
              acceptValueOnBlur splitChars={[","]} enterKeyHint="enter" />
            <NoteInput ref={noteRef} label="Notas" minRows={2} value={text} onChange={setText} />
            <Group justify="flex-end">
              <Button variant="default" onClick={onClose}>Cancelar</Button>
              <Button type="submit" color="accent" loading={busy} disabled={!title.trim() || !!badLink(collection.fields, values)}>Guardar</Button>
            </Group>
          </Stack>
        </form>
      </Card>
    </>
  );
}
