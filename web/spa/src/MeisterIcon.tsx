// Icono de la sección Meister: el hexágono azul con la M de MeisterTask. Lleva sus propios colores.

const HEXAGON = "M37.3 13.7Q45.1 9.2 52.9 13.7L71.9 24.7Q79.7 29.2 79.7 38.2V60.4Q79.7 69.4 71.9 73.9L52.9 84.9Q45.1 89.4 37.3 84.9L18.3 73.9Q10.5 69.4 10.5 60.4V38.2Q10.5 29.2 18.3 24.7Z";
const LETTER = "M28 36.7A4 4 0 0 1 34.8 33.9L40.7 39.8L36 44.5V61.2A4 4 0 0 1 28 61.2Z"
  + "M37.2 47.6L42.6 41.9L45.1 44.1L55.3 33.9A4 4 0 0 1 60.9 39.5L45.1 56.2Z"
  + "M62 41.9V61.2A4 4 0 0 1 54 61.2V50.2Z";

export default function MeisterIcon({ size = 20 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="6.1 10.3 78 78" aria-hidden="true" style={{ display: "block", flexShrink: 0 }}>
      <path d={HEXAGON} fill="#5991f7" />
      <path d={LETTER} fill="#fff" />
    </svg>
  );
}
