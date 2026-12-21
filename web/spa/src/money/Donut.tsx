import type { Category } from "./categories";
import { splitEuros } from "./store";

export interface Slice {
  color: string;
  cents: number;
}

const DONUT = { r: 80, width: 26 };

// Anillo de gastos por categoría con ingresos (verde) y gastos (rojo) en el centro.
export default function Donut({ slices, incomeCents, expenseCents, held }: {
  slices: Slice[];
  incomeCents: number;
  expenseCents: number;
  // Categoría mantenida pulsada: su total se muestra en el centro mientras dure la pulsación.
  held?: { category: Category; cents: number } | null;
}) {
  const { r, width } = DONUT;
  const circ = 2 * Math.PI * r;
  const total = slices.reduce((s, x) => s + x.cents, 0);
  let offset = 0;
  const income = splitEuros(incomeCents);
  const expense = splitEuros(expenseCents);
  const heldAmount = held ? splitEuros(held.cents) : null;

  return (
    <svg viewBox="0 0 200 200" className="money-donut" role="img"
      aria-label={`Ingresos ${income.whole}${income.decimals}, gastos ${expense.whole}${expense.decimals}`}>
      <circle cx="100" cy="100" r={r} fill="none" stroke="var(--tint-3)" strokeWidth={width} />
      {total > 0 &&
        slices.map((s, i) => {
          const len = (s.cents / total) * circ;
          const el = (
            <circle key={i} cx="100" cy="100" r={r} fill="none" stroke={s.color} strokeWidth={width}
              strokeDasharray={`${len} ${circ - len}`} strokeDashoffset={-offset}
              transform="rotate(-90 100 100)" className="money-donut-slice" />
          );
          offset += len;
          return el;
        })}
      {/* Barrido inicial: una máscara que se retira al abrir el mes. */}
      <circle cx="100" cy="100" r={r} fill="none" style={{ stroke: "var(--bg)" }} strokeWidth={width + 2}
        className="money-donut-sweep" strokeDasharray={`${circ} ${circ}`} transform="rotate(-90 100 100)" />
      {/* Relieve: borde exterior e interior algo más oscuros. */}
      <circle cx="100" cy="100" r={r + width / 2 - 1.5} fill="none" stroke="rgba(0,0,0,0.16)" strokeWidth="3" />
      <circle cx="100" cy="100" r={r - width / 2 + 2} fill="none" stroke="rgba(0,0,0,0.09)" strokeWidth="4" />
      <g className="money-donut-center">
        <text x="100" y="95" textAnchor="middle" className="money-donut-income">
          {income.whole}
          <tspan className="money-cents">{income.decimals}</tspan>
        </text>
        <text x="100" y="124" textAnchor="middle" className="money-donut-expense">
          {expense.whole}
          <tspan className="money-cents">{expense.decimals}</tspan>
        </text>
      </g>
      {held && heldAmount && (
        <g className="money-donut-held" key={held.category.id}>
          <circle cx="100" cy="100" r={r - width / 2 - 1} className="money-held-ring" />
          <circle cx="100" cy="100" r={r - width / 2 - 4} className="money-held-fill" />
          <held.category.icon x={84} y={44} width={32} height={32} stroke={1.3} color="#fff" />
          <text x="100" y="104" textAnchor="middle" className="money-held-name">{held.category.name}</text>
          <text x="100" y="128" textAnchor="middle" className="money-held-amount">
            {heldAmount.whole}
            <tspan className="money-cents">{heldAmount.decimals}</tspan>
          </text>
        </g>
      )}
    </svg>
  );
}
