import { splitEuros } from "./store";

// Importe en euros con los céntimos más pequeños: 2.066,92 €
export default function Money({ value, className }: { value: number; className?: string }) {
  const { whole, decimals } = splitEuros(value);
  return (
    <span className={className}>
      {whole}
      <small>{decimals}</small>
    </span>
  );
}
