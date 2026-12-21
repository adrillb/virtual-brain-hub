// Icono de la app de gastos: el anillo de colores que se ve en el centro de la app, en pequeño.
// Los colores son los de algunas categorías (Casa, Supermercado, Comer fuera, Ocio, Ropa, Vehículos).

const SEGMENTS = [
  { color: "#6fb1e0", share: 0.3 },
  { color: "#f08ab4", share: 0.18 },
  { color: "#8fb59a", share: 0.17 },
  { color: "#e8a64b", share: 0.13 },
  { color: "#a86fd6", share: 0.12 },
  { color: "#7d8aa3", share: 0.1 },
];

export default function MoneyRingIcon({ size = 20 }: { size?: number }) {
  const r = 8;
  const circ = 2 * Math.PI * r;
  let offset = 0;
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" style={{ display: "block" }}>
      {SEGMENTS.map((s) => {
        const len = s.share * circ;
        const el = (
          <circle key={s.color} cx="12" cy="12" r={r} fill="none" stroke={s.color} strokeWidth="4.2"
            strokeDasharray={`${len} ${circ - len}`} strokeDashoffset={-offset} transform="rotate(-90 12 12)" />
        );
        offset += len;
        return el;
      })}
    </svg>
  );
}
