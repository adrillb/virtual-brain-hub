import { useState } from "react";
import { type Period, type PeriodKind, PERIOD_KINDS, periodRange } from "./period";
import { todayIso } from "./store";

// Se abre al tocar el título del periodo: Día / Semana / Mes / Año / Todo, o un rango de fechas.
export default function PeriodPicker({ period, onPick, onClose }: {
  period: Period;
  onPick: (p: Period) => void;
  onClose: () => void;
}) {
  const current = periodRange(period);
  const [ranging, setRanging] = useState(period.kind === "range");
  const [from, setFrom] = useState(current?.from ?? todayIso().slice(0, 8) + "01");
  const [to, setTo] = useState(current?.to ?? todayIso());

  const pick = (kind: PeriodKind) => {
    if (kind === "range") {
      setRanging(true);
      return;
    }
    // Al cambiar de tipo, el nuevo periodo contiene el día que se estaba viendo (o hoy, si se veía Todo).
    const anchor = period.kind === "all" || period.kind === "range" ? todayIso() : period.anchor;
    onPick({ kind, anchor });
  };
  const valid = from && to && from <= to;

  return (
    <>
      <div className="money-menu-backdrop is-dim" onClick={onClose} />
      <div className="money-period" role="dialog" aria-label="Elegir periodo">
        <div className="money-period-grid">
          {PERIOD_KINDS.map(({ kind, label }) => (
            <button key={kind}
              className={(ranging ? kind === "range" : kind === period.kind) ? "is-active" : ""}
              onClick={() => pick(kind)}>
              {label}
            </button>
          ))}
        </div>
        {ranging && (
          <div className="money-period-range">
            <label>
              Desde
              <input type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.currentTarget.value)} />
            </label>
            <label>
              Hasta
              <input type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.currentTarget.value)} />
            </label>
            <button className="money-period-apply" disabled={!valid}
              onClick={() => onPick({ kind: "range", anchor: from, from, to })}>
              Aplicar
            </button>
          </div>
        )}
      </div>
    </>
  );
}
