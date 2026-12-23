// Finanzas > Nóminas y renta: cómo va el IRPF, las nóminas del año (cobradas y previstas) y la renta estimada.

import { BarChart } from "@mantine/charts";
import {
  ActionIcon, Alert, Autocomplete, Badge, Button, Card, Checkbox, Collapse, Group, NumberInput, Radio, Select, SimpleGrid, Stack, Table,
  Text, TextInput, Title, UnstyledButton,
} from "@mantine/core";
import { IconAlertTriangle, IconChevronDown, IconChevronLeft, IconChevronRight, IconCreditCard, IconInfoCircle, IconLink, IconPlus,
  IconTrash } from "@tabler/icons-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../api";
import { LoadState, StatCard } from "../components";
import { askDelete } from "../dialogs";
import { formatMoney, formatMoney0, formatShortDay } from "../format";
import { newId } from "../money/store";
import { useApi } from "../useApi";
import { longMonth, shortMonth } from "./FinanceHistory";

type Kind = "month" | "extra" | "month_extra" | "settlement" | "other";

interface Payslip {
  id: string;
  date: string;
  kind: Kind;
  payer: string;
  gross_cents: number;
  ss_cents: number;
  irpf_cents: number;
  net_cents: number;
  received_cents: number;
  card: boolean; // la empresa da tarjeta de empleado
  transaction_id: string | null;
  income_cents: number | null;
  note: string;
}

interface Expected {
  gross_cents: number;
  ss_cents: number;
  irpf_cents: number;
  net_cents: number;
  payer: string;
  extra: boolean;
  late: boolean; // el mes ya pasó y falta apuntarla
}

interface MonthRow {
  month: string;
  gross_cents: number;
  net_cents: number;
  irpf_cents: number;
  expected: Expected | null;
}

type StepKey = "gross" | "ss" | "net" | "reduction" | "expenses" | "other" | "pension" | "base" | "min_state" | "min_region"
  | "state" | "region" | "low_wage" | "donations" | "deductions" | "savings_tax" | "tax";

interface Salary {
  id: string;
  valid_from: string;
  payer: string;
  annual_cents: number;
  payments: number;
  card: number;
}

interface Personal {
  region: string;
  irpf_pct: number | null;
  children: number;
  pension_cents: number;
  donations_cents: number;
  deductions_cents: number;
  other_income_cents: number;
  other_withheld_cents: number;
  savings_cents: number;
  savings_withheld_cents: number;
}

interface PayrollData {
  today: string;
  current: {
    year: number;
    rules_year: number;
    notes: string[];
    estimated: boolean; // false: año sin cifras fiscales, solo se enseñan las nóminas
    past: boolean;
    region_name: string;
    status: "below" | "even" | "above";
    result_cents: number;
    rate: number;
    keep_rate: number | null;
    gross_cents: number;
    ss_cents: number;
    net_cents: number;
    tax_cents: number;
    withheld_cents: number;
    marginal: number;
    steps: Record<`${StepKey}_cents`, number>;
    months: MonthRow[];
    missing: string[];
    must_declare: boolean;
    payers: number;
  };
  payslips: Payslip[];
  payers: string[];
  mismatches: { date: string; income_cents: number; received_cents: number }[];
  unlinked: { date: string; cents: number }[]; // ingresos de Nómina sin su nómina
  card_payers: string[];
  salaries: Salary[];
  personal: Personal;
  years: { year: number; estimated: boolean; result_cents: number; gross_cents: number; net_cents: number; tax_cents: number; withheld_cents: number }[];
}

const KINDS: { value: Kind; label: string }[] = [
  { value: "month", label: "Mensual" },
  { value: "month_extra", label: "Mensual y paga extra" },
  { value: "extra", label: "Paga extra" },
  { value: "settlement", label: "Finiquito" },
  { value: "other", label: "Otra" },
];
const kindLabel = (k: Kind) => KINDS.find((x) => x.value === k)!.label;

const eur = (cents: number) => formatMoney(cents / 100);
const eur0 = (cents: number) => formatMoney0(cents / 100);
const pct = (n: number) => `${new Intl.NumberFormat("es-ES", { maximumFractionDigits: 2 }).format(n)} %`;
const cents = (v: number | string) => (v === "" ? 0 : Math.round(Number(v) * 100));
const monthName = (date: string) => longMonth(date.slice(0, 7)).split(" ")[0].toLowerCase();
const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));

export default function Payroll() {
  // Ingreso de Nómina recién añadido en la app de gastos: se abre su formulario, ya enlazado.
  const navigate = useNavigate();
  const incoming = useLocation().state?.payslip as { date: string; transaction_id: string } | undefined;
  const [year, setYear] = useState(incoming ? Number(incoming.date.slice(0, 4)) : new Date().getFullYear());
  const { data, error, loading, reload } = useApi<PayrollData>(`/api/finances/payroll?year=${year}`);
  // null = cerrado; {} = nómina nueva; con datos = editar o completar una prevista.
  const [form, setForm] = useState<Partial<Payslip> | null>(null);
  const [info, setInfo] = useState(false);
  const formRef = useRef<HTMLDivElement>(null);
  const openForm = (p: Partial<Payslip>) => {
    setForm(p);
    setTimeout(() => formRef.current?.scrollIntoView({ behavior: "smooth", block: "center" }), 50);
  };
  const closeForm = () => {
    setForm(null);
    if (incoming) navigate("/finanzas", { replace: true }); // al recargar no se vuelve a abrir
  };
  const go = (y: number) => {
    setYear(y);
    closeForm();
  };
  const pendingId = data && incoming?.transaction_id;
  useEffect(() => {
    if (!data || !incoming) return;
    const plan = data.current.months.find((m) => incoming.date.startsWith(m.month))?.expected;
    openForm({ ...incoming, ...(plan ? fromPlan(plan) : {}) });
  }, [pendingId]); // eslint-disable-line react-hooks/exhaustive-deps
  const notices = data ? noticesOf(data) : [];

  return (
    <Stack>
      <Group justify="space-between">
        <Group gap={4}>
          <ActionIcon variant="subtle" onClick={() => go(year - 1)} aria-label="Año anterior"><IconChevronLeft size={18} /></ActionIcon>
          <Title order={3} miw={64} ta="center">{year}</Title>
          <ActionIcon variant="subtle" onClick={() => go(year + 1)} aria-label="Año siguiente"><IconChevronRight size={18} /></ActionIcon>
          {notices.length > 0 && (
            <ActionIcon variant="subtle" color="gray" onClick={() => setInfo((v) => !v)} aria-expanded={info} aria-label="Información del año">
              <IconInfoCircle size={18} />
            </ActionIcon>
          )}
        </Group>
        {!form && data && (
          <Button leftSection={<IconPlus size={16} />} onClick={() => openForm({})}>Añadir nómina</Button>
        )}
      </Group>
      <LoadState loading={loading} error={error} hasData={!!data} />
      {data && (
        <>
          {info && notices.length > 0 && (
            <Alert variant="light" color="yellow" icon={<IconAlertTriangle size={18} />}>
              <Stack gap={6}>{notices.map((t) => <Text key={t} size="sm">{t}</Text>)}</Stack>
            </Alert>
          )}
          <div ref={formRef}>
            {form && (
              <PayslipForm key={form.id ?? form.date ?? "new"} initial={form} payers={data.payers} cardPayers={data.card_payers} today={data.today}
                onClose={closeForm} onSaved={() => { closeForm(); reload(); }} />
            )}
          </div>
          <YearView data={data} openForm={openForm} />
          <Folded title="Mi situación" hint="Sueldos y datos de la renta">
            <Salaries data={data} reload={reload} />
            <PersonalForm key={data.current.year} year={data.current.year} data={data.personal} reload={reload} />
          </Folded>
        </>
      )}
    </Stack>
  );
}

function YearView({ data, openForm }: { data: PayrollData; openForm: (p: Partial<Payslip>) => void }) {
  const c = data.current;
  if (!c.gross_cents) {
    return (
      <Card withBorder>
        <Text fw={600}>Aún no hay nada en {c.year}</Text>
        <Text size="sm" c="dimmed" mt={4}>Añade una nómina o, para ver la previsión, pon tu sueldo en «Mi situación».</Text>
      </Card>
    );
  }
  const hasCard = data.payslips.some((p) => p.card) || c.months.some((m) => m.expected && data.card_payers.includes(m.expected.payer));
  return (
    <>
      <SimpleGrid cols={{ base: 2, sm: c.estimated ? 4 : 3 }}>
        <StatCard label="Bruto" value={eur0(c.gross_cents)} hint={c.past ? "cobrado" : "cobrado y previsto"} />
        <StatCard label="Neto" value={eur0(c.net_cents)} hint={hasCard ? "antes de la tarjeta de empleado" : "tras Seguridad Social e IRPF"} />
        <StatCard label="IRPF retenido" value={eur0(c.withheld_cents)} hint={`${pct((c.withheld_cents / c.gross_cents) * 100)} de media`} />
        {c.estimated && <StatCard label="IRPF que toca" value={eur0(c.tax_cents)} hint={`${pct((c.tax_cents / c.gross_cents) * 100)} de media`} />}
      </SimpleGrid>
      {c.estimated && <StatusCard data={data} />}
      <MonthsChart months={c.months} />
      <PayslipList data={data} openForm={openForm} />
      {c.estimated && <Folded title="Cálculo paso a paso" hint="Cómo sale el resultado"><Steps data={data} /></Folded>}
      {data.years.length > 1 && <YearsTable rows={data.years} />}
    </>
  );
}

function StatusCard({ data }: { data: PayrollData }) {
  const c = data.current;
  const tag = c.result_cents > 0 ? { label: "A pagar", color: "orange" } : c.result_cents < 0 ? { label: "A devolver", color: "blue" }
    : { label: "A cero", color: "gray" };
  const amount = Math.abs(c.result_cents);
  const closed = c.keep_rate === null;
  let advice: string;
  if (c.past) {
    advice = c.result_cents === 0 ? "No tenías que pagar ni te devolvían nada."
      : c.result_cents < 0 ? "Es lo que te habrían devuelto al presentar la renta."
      : c.must_declare ? "Es lo que tendrías que haber pagado al presentar la renta."
      : "No estabas obligado a declarar: sin presentar la renta, no había que pagarlo.";
  } else if (closed) {
    advice = c.status === "even" ? "Ya no quedan nóminas este año."
      : c.result_cents > 0 ? `Ya no quedan nóminas este año para corregirlo: conviene tener ${eur(amount)} apartados para la renta.`
      : "Ya no quedan nóminas este año: lo recuperas en la renta.";
  } else if (c.status === "below") {
    advice = `Para llegar a cero, pide por escrito a la empresa un ${pct(Math.ceil(c.keep_rate! * 100) / 100)} en lo que queda de año, o aparta ${eur(amount)}.`;
  } else if (c.status === "above") {
    advice = "No tienes que hacer nada: lo recuperas en la renta.";
  } else {
    advice = "No tienes que hacer nada.";
  }
  return (
    <Card withBorder>
      <Group justify="space-between" mb="xs">
        <Text fw={600}>Estimación de la renta</Text>
        <Badge color={tag.color} variant="light" size="lg" tt="none">{tag.label}</Badge>
      </Group>
      <Text size="sm" c="dimmed">La renta {c.past ? "habría salido" : "saldría"} a {c.result_cents >= 0 ? "pagar" : "devolver"}</Text>
      <Text fz={34} fw={700} lh={1.2}>{eur(amount)}</Text>
      <Group gap="xl" mt="sm">
        <Figure label="Última retención" value={pct(c.rate)} />
        {!closed && <Figure label="Para quedar a cero" value={pct(c.keep_rate!)} />}
        <Figure label={c.past ? "¿Tenías que declarar?" : "¿Obligado a declarar?"} value={c.must_declare ? "Sí" : "No"} />
      </Group>
      <Text size="sm" mt="sm">{advice}</Text>
      <Text size="xs" c="dimmed" mt="xs">{data.unlinked.length > 0 && `Falta apuntar la nómina de ${data.unlinked.map((t) => monthName(t.date)).join(", ")}, así que cambiará. `}
        {c.past ? `Es una estimación con las cifras de ${c.year} en ${c.region_name}, sin deducciones que no hayas apuntado. Lo que vale es la renta que presentaste.`
          : "Es una estimación. Antes de presentar la renta, compárala con el borrador de Hacienda."}</Text>
    </Card>
  );
}

const Figure = ({ label, value }: { label: string; value: string }) => (
  <div>
    <Text size="xs" c="dimmed">{label}</Text>
    <Text fw={600}>{value}</Text>
  </div>
);

// Avisos del año, detrás del botón de información.
function noticesOf(data: PayrollData): string[] {
  const c = data.current;
  if (!c.gross_cents) return [];
  const items: string[] = [];
  if (c.missing.length) items.push(`Sin apuntar: ${c.missing.map((m) => longMonth(m).split(" ")[0].toLowerCase()).join(", ")}. De momento cuentan con lo previsto.`);
  for (const t of data.unlinked) items.push(`${longMonth(t.date.slice(0, 7)).split(" ")[0]}: hay un ingreso de ${eur(t.cents)} sin su nómina.`);
  for (const m of data.mismatches) {
    const diff = m.income_cents - m.received_cents;
    items.push(`${longMonth(m.date.slice(0, 7)).split(" ")[0]}: el ingreso es de ${eur(m.income_cents)} y sus nóminas suman ${eur(m.received_cents)}. ${
      diff > 0 ? `Faltan ${eur(diff)}: ¿otra nómina o un finiquito?` : `Sobran ${eur(-diff)}.`}`);
  }
  if (!c.estimated) items.push(`No hay cifras fiscales de ${c.year}: ves tus nóminas, pero no el cálculo de la renta.`);
  else if (c.rules_year !== c.year) items.push(`No hay cifras fiscales de ${c.year}: se usan las de ${c.rules_year}, así que el resultado es orientativo.`);
  items.push(...c.notes);
  return items;
}

function MonthsChart({ months }: { months: MonthRow[] }) {
  const rows = months.map((m) => ({
    label: shortMonth(m.month).split(" ")[0],
    Neto: m.net_cents / 100,
    IRPF: m.irpf_cents / 100,
    "Neto previsto": (m.expected?.net_cents ?? 0) / 100,
    "IRPF previsto": (m.expected?.irpf_cents ?? 0) / 100,
  }));
  const paid = months.some((m) => m.gross_cents);
  const planned = months.some((m) => m.expected);
  return (
    <Card withBorder>
      <Text fw={600} mb="sm">Neto e IRPF por mes</Text>
      <BarChart h={paid && planned ? 270 : 240} data={rows} dataKey="label" type="stacked" valueFormatter={formatMoney0} tickLine="none" gridAxis="y"
        series={[
          ...(paid ? [{ name: "Neto", color: "blue.6" }, { name: "IRPF", color: "orange.7" }] : []),
          ...(planned ? [{ name: "Neto previsto", color: "blue.3" }, { name: "IRPF previsto", color: "orange.3" }] : []),
        ]}
        withLegend legendProps={{ verticalAlign: "top", height: paid && planned ? 64 : 36 }} />
    </Card>
  );
}

function PayslipList({ data, openForm }: { data: PayrollData; openForm: (p: Partial<Payslip>) => void }) {
  return (
    <Card withBorder>
      <Text fw={600} mb="xs">Nóminas</Text>
      <Stack gap={0}>
        {data.current.months.flatMap((m) => [
          ...data.payslips.filter((p) => p.date.startsWith(m.month)).map((p) => (
            <Row key={p.id} title={longMonth(m.month).split(" ")[0]} onClick={() => openForm(p)} net={p.net_cents}
              tag={p.kind === "month" ? undefined : kindLabel(p.kind)}
              detail={`${p.payer} · bruto ${eur(p.gross_cents)} · IRPF ${pct((p.irpf_cents / p.gross_cents) * 100)}`}
              linked={!!p.transaction_id} card={p.card ? Math.max(0, p.net_cents - p.received_cents) : 0}
              extra={p.net_cents < p.received_cents ? `Ingresado ${eur(p.received_cents)}, más que el neto` : undefined} />
          )),
          ...(m.expected ? [
            <Row key={`${m.month}-plan`} title={longMonth(m.month).split(" ")[0]} faded net={m.expected.net_cents}
              tag={m.expected.late ? "Sin apuntar" : "Prevista"}
              detail={`${m.expected.payer} · bruto ${eur(m.expected.gross_cents)}${m.expected.extra ? ", con paga extra" : ""}`}
              onClick={() => openForm({
                date: data.today.startsWith(m.month) ? data.today : lastDay(m.month), ...fromPlan(m.expected!),
              })} />,
          ] : []),
        ])}
      </Stack>
    </Card>
  );
}

// Lo previsto de un mes, como punto de partida del formulario.
const fromPlan = (e: Expected): Partial<Payslip> => ({
  payer: e.payer, kind: e.extra ? "month_extra" : "month", gross_cents: e.gross_cents, ss_cents: e.ss_cents, irpf_cents: e.irpf_cents,
});

const lastDay = (month: string) => {
  const [y, m] = month.split("-").map(Number);
  return `${month}-${String(new Date(y, m, 0).getDate()).padStart(2, "0")}`;
};

// `linked`: tiene su ingreso en Movimientos. `card`: gastado con la tarjeta de empleado. El detalle, al abrirla.
function Row({ title, tag, detail, extra, net, faded, linked, card = 0, onClick }: {
  title: string; tag?: string; detail: string; extra?: string; net: number; faded?: boolean; linked?: boolean; card?: number;
  onClick: () => void;
}) {
  return (
    <UnstyledButton onClick={onClick} py={8} style={{ borderTop: "1px solid var(--mantine-color-default-border)" }}>
      <Group justify="space-between" wrap="nowrap" gap="sm" style={{ opacity: faded ? 0.65 : 1 }}>
        <div style={{ minWidth: 0 }}>
          <Group gap={6}>
            <Text size="sm" fw={600}>{title}</Text>
            {tag && <Badge size="sm" variant="light" color="gray" tt="none">{tag}</Badge>}
            {linked && <IconLink size={14} color="var(--mantine-color-teal-5)" role="img" aria-label="Con su ingreso en Movimientos" />}
            {card > 0 && (
              <IconCreditCard size={15} color="var(--mantine-color-dimmed)" role="img" aria-label={`Gastado con la tarjeta: ${eur(card)}`} />
            )}
          </Group>
          <Text size="xs" c="dimmed">{detail}</Text>
          {extra && <Text size="xs" c="dimmed">{extra}</Text>}
        </div>
        <Text size="sm" fw={600} style={{ whiteSpace: "nowrap" }}>{eur(net)}</Text>
      </Group>
    </UnstyledButton>
  );
}

// --- Formulario de nómina --------------------------------------------------------------------------

function Euros({ label, value, onChange, description, placeholder }: {
  label: string; value: number | string; onChange: (v: number | string) => void; description?: string; placeholder?: string;
}) {
  return (
    <NumberInput label={label} description={description} value={value} onChange={onChange} placeholder={placeholder ?? "0,00"}
      min={0} max={1_000_000} decimalScale={2} fixedDecimalScale decimalSeparator="," thousandSeparator="." suffix=" €" hideControls inputMode="decimal" />
  );
}

interface Match {
  id: string;
  date: string;
  cents: number;
  note: string;
  linked_cents: number;
}

const toEuros = (c: number | undefined) => (c === undefined ? "" : c / 100);

function PayslipForm({ initial, payers, cardPayers, today, onClose, onSaved }: {
  initial: Partial<Payslip>; payers: string[]; cardPayers: string[]; today: string; onClose: () => void; onSaved: () => void;
}) {
  const editing = !!initial.id;
  const [id] = useState(initial.id ?? newId()); // el mismo al reintentar: no se duplica
  const [date, setDate] = useState(initial.date ?? today);
  const [kind, setKind] = useState<Kind>(initial.kind ?? "month");
  const [payer, setPayer] = useState(initial.payer ?? payers[0] ?? "");
  const [gross, setGross] = useState<number | string>(toEuros(initial.gross_cents));
  const [ss, setSs] = useState<number | string>(toEuros(initial.ss_cents));
  const [irpf, setIrpf] = useState<number | string>(toEuros(initial.irpf_cents));
  const [received, setReceived] = useState<number | string>(toEuros(initial.received_cents));
  const [note, setNote] = useState(initial.note ?? "");
  // ID de un ingreso, "new" (crearlo) o "none". Sin tocar, se propone el más probable de ese mes.
  const [choice, setChoice] = useState<string | null>(initial.transaction_id ?? (editing ? "none" : null));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  const { data: found } = useApi<{ incomes: Match[] }>(date ? `/api/finances/payslips/match?date=${date}${editing ? `&exclude=${id}` : ""}` : null);
  const incomes = found?.incomes ?? [];
  const suggested = incomes.find((t) => t.linked_cents < t.cents);
  const income = choice && (choice === "new" || choice === "none" || incomes.some((t) => t.id === choice)) ? choice : suggested?.id ?? "new";
  const linked = incomes.find((t) => t.id === income);

  const net = cents(gross) - cents(ss) - cents(irpf);
  // Sin escribirlo: lo que queda libre del ingreso elegido o, si no hay, el neto.
  const guess = linked ? linked.cents - linked.linked_cents : net;
  const got = received === "" ? guess : cents(received);
  const ready = !!date && !!payer.trim() && cents(gross) > 0 && net >= 0 && (income !== "new" || got > 0) && !!found;

  const submit = async () => {
    setBusy(true);
    try {
      await api.post("/api/finances/payslips", {
        id, date, kind, payer, gross_cents: cents(gross), ss_cents: cents(ss), irpf_cents: cents(irpf),
        received_cents: Math.max(0, got), note, transaction_id: linked?.id ?? null, create_income: income === "new",
      });
      onSaved();
    } catch (e) {
      setError(errText(e));
      setBusy(false);
    }
  };
  const remove = async (deleteIncome: boolean) => {
    setBusy(true);
    try {
      await api.post("/api/finances/payslips/delete", { id, delete_income: deleteIncome });
      onSaved();
    } catch (e) {
      setError(errText(e));
      setBusy(false);
    }
  };
  const hasCard = cardPayers.includes(payer.trim());
  const shared = !!linked && linked.linked_cents > 0;

  return (
    <Card withBorder>
      <form onSubmit={(e) => { e.preventDefault(); if (ready && !busy) submit(); }}>
        <Stack gap="sm">
          <Text fw={600}>{editing ? "Editar nómina" : "Nueva nómina"}</Text>
          <SimpleGrid cols={{ base: 1, xs: 3 }} spacing="sm">
            <TextInput type="date" label="Fecha de cobro" value={date} onChange={(e) => setDate(e.currentTarget.value)} />
            <Autocomplete label="Empresa" value={payer} onChange={setPayer} data={payers} maxLength={80} />
            <Select label="Tipo" data={KINDS} value={kind} allowDeselect={false} onChange={(v) => v && setKind(v as Kind)} />
          </SimpleGrid>
          <SimpleGrid cols={{ base: 1, xs: 3 }} spacing="sm">
            <Euros label="Bruto sujeto a IRPF" value={gross} onChange={setGross} />
            <Euros label="Seguridad Social" value={ss} onChange={setSs} />
            <Euros label="IRPF retenido" value={irpf} onChange={setIrpf} />
          </SimpleGrid>
          <Group justify="space-between">
            <Text size="sm">Neto de la nómina</Text>
            <Text size="sm" fw={700} c={net < 0 ? "red" : undefined}>{eur(net)}</Text>
          </Group>

          <Radio.Group label="Ingreso en Movimientos" value={income} onChange={setChoice}>
            <Stack gap={8} mt={6}>
              {incomes.map((t) => (
                <Radio key={t.id} value={t.id} label={`Es este: ${formatShortDay(t.date)} · ${eur(t.cents)}${
                  t.linked_cents ? ` (${eur(t.linked_cents)} ya son de otra nómina)` : ""}`} />
              ))}
              <Radio value="new" label="Crear el ingreso" />
              <Radio value="none" label="Sin ingreso" />
            </Stack>
          </Radio.Group>
          <Euros label="Ingresado en la cuenta" value={received} onChange={setReceived} placeholder={eur(Math.max(0, guess))}
            description={hasCard ? "Lo que te llegó, ya sin lo gastado con la tarjeta de empleado" : "Lo que te llegó"} />
          {cents(gross) > 0 && net !== got && (
            <Text size="sm" c="dimmed">
              {net > got ? (hasCard ? `Gastado con la tarjeta de empleado: ${eur(net - got)}` : `Te ingresaron ${eur(net - got)} menos que el neto.`) : `Te ingresaron ${eur(got - net)} más que el neto.`}
            </Text>
          )}
          <TextInput label="Nota (opcional)" value={note} maxLength={200} onChange={(e) => setNote(e.currentTarget.value)} />

          {error && <Text size="sm" c="red">{error}</Text>}
          {deleting ? (
            <Stack gap="xs">
              <Text size="sm" fw={600}>¿Qué quieres borrar?</Text>
              <Group gap="xs">
                {linked && !shared && <Button color="red" loading={busy} onClick={() => remove(true)}>La nómina y su ingreso</Button>}
                <Button color="red" variant="light" loading={busy} onClick={() => remove(false)}>Solo la nómina</Button>
                <Button variant="default" onClick={() => setDeleting(false)}>Cancelar</Button>
              </Group>
              {shared && <Text size="xs" c="dimmed">Su ingreso se queda porque también es de otra nómina.</Text>}
            </Stack>
          ) : (
            <Group justify="space-between">
              {editing ? (
                <ActionIcon variant="subtle" color="red" size="lg" aria-label="Borrar nómina" onClick={() => setDeleting(true)}>
                  <IconTrash size={18} />
                </ActionIcon>
              ) : <span />}
              <Group gap="xs">
                <Button variant="default" onClick={onClose}>Cancelar</Button>
                <Button type="submit" disabled={!ready} loading={busy}>Guardar</Button>
              </Group>
            </Group>
          )}
        </Stack>
      </form>
    </Card>
  );
}

// --- Plegables ---------------------------------------------------------------------------------------

function Folded({ title, hint, children }: { title: string; hint: string; children: ReactNode }) {
  const [opened, setOpened] = useState(false);
  return (
    <Card withBorder>
      <UnstyledButton w="100%" onClick={() => setOpened((v) => !v)} aria-expanded={opened}>
        <Group justify="space-between" wrap="nowrap">
          <div>
            <Text fw={600}>{title}</Text>
            <Text size="xs" c="dimmed">{hint}</Text>
          </div>
          <IconChevronDown size={18} color="var(--mantine-color-dimmed)"
            style={{ flex: "none", transform: opened ? "rotate(180deg)" : undefined, transition: "transform 0.2s" }} />
        </Group>
      </UnstyledButton>
      <Collapse expanded={opened}><Stack gap="lg" pt="md">{children}</Stack></Collapse>
    </Card>
  );
}

function Steps({ data }: { data: PayrollData }) {
  const c = data.current;
  const s = c.steps;
  const rows: { label: string; value: number; strong?: boolean; show?: boolean }[] = [
    { label: "Bruto", value: s.gross_cents },
    { label: "− Seguridad Social", value: -s.ss_cents },
    { label: "− Reducción por trabajo", value: -s.reduction_cents, show: s.reduction_cents > 0 },
    { label: "− Gastos deducibles", value: -s.expenses_cents },
    { label: "+ Otras rentas", value: s.other_cents, show: s.other_cents > 0 },
    { label: "− Plan de pensiones", value: -s.pension_cents, show: s.pension_cents > 0 },
    { label: "Base sobre la que se paga", value: s.base_cents, strong: true },
    { label: `Parte estatal (mínimo exento ${eur(s.min_state_cents)})`, value: s.state_cents },
    { label: `Parte de ${c.region_name} (mínimo exento ${eur(s.min_region_cents)})`, value: s.region_cents },
    { label: "− Deducción por salario bajo", value: -s.low_wage_cents, show: s.low_wage_cents > 0 },
    { label: "− Donativos", value: -s.donations_cents, show: s.donations_cents > 0 },
    { label: "− Otras deducciones", value: -s.deductions_cents, show: s.deductions_cents > 0 },
    { label: "+ Impuesto del ahorro", value: s.savings_tax_cents, show: s.savings_tax_cents > 0 },
    { label: "IRPF que toca", value: s.tax_cents, strong: true },
    { label: "− Ya retenido o previsto", value: -c.withheld_cents },
    { label: c.result_cents >= 0 ? "A pagar" : "A devolver", value: Math.abs(c.result_cents), strong: true },
  ];
  return (
    <Stack gap={6}>
      {rows.filter((r) => r.show !== false).map((r) => (
        <Group key={r.label} justify="space-between" wrap="nowrap" gap="sm">
          <Text size="sm" fw={r.strong ? 700 : 400}>{r.label}</Text>
          <Text size="sm" fw={r.strong ? 700 : 400} style={{ whiteSpace: "nowrap" }}>{eur(r.value)}</Text>
        </Group>
      ))}
      <Text size="xs" c="dimmed" mt={4}>
        De cada 100 € más de base pagarías {pct(c.marginal * 100)}. Declaración individual en {c.region_name}, con las cifras de {c.rules_year}.
      </Text>
    </Stack>
  );
}

function YearsTable({ rows }: { rows: PayrollData["years"] }) {
  return (
    <Card withBorder>
      <Text fw={600} mb="xs">Año a año</Text>
      <Table.ScrollContainer minWidth={290}>
        <Table verticalSpacing={6}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Año</Table.Th><Table.Th ta="right">Bruto</Table.Th><Table.Th ta="right">Neto</Table.Th>
              <Table.Th ta="right">Renta</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {rows.map((r) => (
              <Table.Tr key={r.year}>
                <Table.Td>{r.year}</Table.Td>
                <Table.Td ta="right">{eur0(r.gross_cents)}</Table.Td>
                <Table.Td ta="right">{eur0(r.net_cents)}</Table.Td>
                <Table.Td ta="right">{r.estimated ? `${r.result_cents >= 0 ? "Pagar" : "Devolver"} ${eur0(Math.abs(r.result_cents))}` : "–"}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    </Card>
  );
}

// --- Mi situación ------------------------------------------------------------------------------------

function Salaries({ data, reload }: { data: PayrollData; reload: () => void }) {
  const [form, setForm] = useState<Partial<Salary> | null>(null);
  return (
    <div>
      <Group justify="space-between" mb="xs">
        <Text size="sm" fw={600}>Sueldos</Text>
        {!form && <Button size="xs" variant="light" leftSection={<IconPlus size={14} />} onClick={() => setForm({})}>Añadir</Button>}
      </Group>
      {form && (
        <SalaryForm key={form.id ?? "new"} initial={form} payers={data.payers} today={data.today}
          onClose={() => setForm(null)} onSaved={() => { setForm(null); reload(); }} />
      )}
      {data.salaries.length === 0 && !form && (
        <Text size="sm" c="dimmed">Pon tu sueldo para ver la previsión de los meses que faltan.</Text>
      )}
      {[...data.salaries].reverse().map((s) => (
        <UnstyledButton key={s.id} w="100%" py={6} onClick={() => setForm(s)}>
          <Group justify="space-between" wrap="nowrap">
            <div>
              <Text size="sm">{s.annual_cents ? s.payer : "Sin trabajo"}</Text>
              <Text size="xs" c="dimmed">Desde el {formatShortDay(s.valid_from)}/{s.valid_from.slice(0, 4)}{s.annual_cents ? ` · ${s.payments} pagas` : ""}</Text>
            </div>
            {s.annual_cents > 0 && <Text size="sm" fw={600}>{eur(s.annual_cents)}</Text>}
          </Group>
        </UnstyledButton>
      ))}
    </div>
  );
}

function SalaryForm({ initial, payers, today, onClose, onSaved }: {
  initial: Partial<Salary>; payers: string[]; today: string; onClose: () => void; onSaved: () => void;
}) {
  const [id] = useState(initial.id ?? newId());
  const [from, setFrom] = useState(initial.valid_from ?? today);
  const [payer, setPayer] = useState(initial.payer ?? payers[0] ?? "");
  const [annual, setAnnual] = useState<number | string>(toEuros(initial.annual_cents));
  const [payments, setPayments] = useState(String(initial.payments ?? 12));
  const [card, setCard] = useState(!!initial.card);
  const [error, setError] = useState<string | null>(null);
  const run = async (path: string, body: object) => {
    try {
      await api.post(path, body);
      onSaved();
    } catch (e) {
      setError(errText(e));
    }
  };
  return (
    <Card withBorder mb="sm">
      <form onSubmit={(e) => {
        e.preventDefault();
        run("/api/finances/salaries", { id, valid_from: from, payer, annual_cents: cents(annual), payments: Number(payments), card });
      }}>
        <Stack gap="sm">
          <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="sm">
            <TextInput type="date" label="Desde el día" value={from} onChange={(e) => setFrom(e.currentTarget.value)} />
            <Autocomplete label="Empresa" value={payer} onChange={setPayer} data={payers} maxLength={80} />
            <Euros label="Bruto al año (0 = sin trabajo)" value={annual} onChange={setAnnual} />
            <Select label="Pagas" data={["12", "14"]} value={payments} allowDeselect={false} onChange={(v) => v && setPayments(v)} />
          </SimpleGrid>
          <Checkbox label="Tiene tarjeta de empleado (lo gastado se descuenta de la nómina)" checked={card} onChange={(e) => setCard(e.currentTarget.checked)} />
          {error && <Text size="sm" c="red">{error}</Text>}
          <Group justify="space-between">
            {initial.id ? (
              <ActionIcon variant="subtle" color="red" size="lg" aria-label="Borrar sueldo"
                onClick={async () => await askDelete("¿Borrar este sueldo?", "Las nóminas ya apuntadas no cambian.") && run("/api/finances/salaries/delete", { id })}>
                <IconTrash size={18} />
              </ActionIcon>
            ) : <span />}
            <Group gap="xs">
              <Button variant="default" onClick={onClose}>Cancelar</Button>
              <Button type="submit" disabled={!from || annual === "" || (cents(annual) > 0 && !payer.trim())}>Guardar</Button>
            </Group>
          </Group>
        </Stack>
      </form>
    </Card>
  );
}

const PERSONAL: { key: Exclude<keyof Personal, "region" | "irpf_pct" | "children">; label: string }[] = [
  { key: "pension_cents", label: "Aportado al plan de pensiones" },
  { key: "donations_cents", label: "Donativos a ONG" },
  { key: "deductions_cents", label: "Otras deducciones (total a restar)" },
  { key: "other_income_cents", label: "Otras rentas, como un alquiler" },
  { key: "other_withheld_cents", label: "Retenido en esas rentas" },
  { key: "savings_cents", label: "Intereses, dividendos y ganancias" },
  { key: "savings_withheld_cents", label: "Retenido en esos ahorros" },
];

function PersonalForm({ year, data, reload }: { year: number; data: Personal; reload: () => void }) {
  const initial = () => Object.fromEntries(PERSONAL.map((f) => [f.key, data[f.key] ? data[f.key] / 100 : ""])) as Record<string, number | string>;
  const [values, setValues] = useState(initial);
  const [children, setChildren] = useState<number | string>(data.children || "");
  const [rate, setRate] = useState<number | string>(data.irpf_pct ?? "");
  const [region, setRegion] = useState(data.region);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => {
    setValues(initial());
    setChildren(data.children || "");
    setRate(data.irpf_pct ?? "");
    setRegion(data.region);
  }, [data]);
  const save = async () => {
    try {
      await api.post("/api/finances/tax-years", {
        year,
        data: {
          ...Object.fromEntries(PERSONAL.map((f) => [f.key, cents(values[f.key])])),
          region, children: Number(children) || 0, irpf_pct: rate === "" ? null : Number(rate),
        },
      });
      setStatus({ ok: true, text: "Guardado ✓" });
      reload();
    } catch (e) {
      setStatus({ ok: false, text: errText(e) });
    }
  };
  const touch = <T,>(set: (v: T) => void) => (v: T) => {
    set(v);
    setStatus(null);
  };
  return (
    <form onSubmit={(e) => { e.preventDefault(); save(); }}>
      <Text size="sm" fw={600}>Datos de la renta de {year}</Text>
      <Text size="xs" c="dimmed" mb="xs">Todo es opcional salvo la comunidad: deja vacío lo que no tengas.</Text>
      <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="sm">
        <Select label="Dónde viviste más días" value={region} allowDeselect={false} onChange={(v) => v && touch(setRegion)(v)}
          data={[{ value: "galicia", label: "Galicia" }, { value: "catalonia", label: "Cataluña" },
            { value: "balearics", label: "Mallorca" }, { value: "madrid", label: "Madrid" }]} />
        {PERSONAL.map((f) => (
          <Euros key={f.key} label={f.label} value={values[f.key]} onChange={touch((v) => setValues((x) => ({ ...x, [f.key]: v })))} />
        ))}
        <NumberInput label="Hijos a tu cargo" value={children} min={0} max={15} allowDecimal={false} placeholder="0" onChange={touch(setChildren)} />
        <NumberInput label="% de IRPF para lo que falta de año" value={rate} min={0} max={60} decimalScale={2} decimalSeparator=","
          suffix=" %" placeholder="El de tu última nómina" hideControls onChange={touch(setRate)} />
      </SimpleGrid>
      <Group mt="sm">
        <Button type="submit">Guardar</Button>
        {status && <Text size="sm" c={status.ok ? "dimmed" : "red"}>{status.text}</Text>}
      </Group>
    </form>
  );
}
