// Ajustes > Apariencia (app de gastos): el estilo con un toque, y cada color por separado.
// Se guarda en la Pi y vale para la web y la app (mismos datos que Ajustes de la web).

import { IconArrowBackUp, IconCheck } from "@tabler/icons-react";
import {
  type Appearance, MONEY_KEYS, MONEY_LABELS, type MoneyKey, moneyDefault, moneyHex, type Preset, PRESET_LABELS,
  SECTION_KEYS, SECTION_LABELS, type SectionKey, sectionDefault, sectionHex, useAppearance,
} from "../appearance";
import { type Category, defaultCategoryColor, EXPENSE_CATEGORIES, INCOME_CATEGORIES, SET_ASIDE_CATEGORIES } from "./categories";

// Clásico deja la app exactamente como era (también las categorías); Índigo y cian conserva tus categorías.
export function applyMoneyPreset(a: Appearance, preset: Preset): Appearance {
  return { ...a, money: { preset, colors: {} }, categories: preset === "classic" ? {} : a.categories };
}

const PREVIEW: Record<Preset, string[]> = {
  pantone: ["#685bc7", "#05c3de", "#e5677d", "#dde5ed", "#041e42"],
  classic: ["#7cc794", "#f08080", "#5a9bd8", "#f1fbf4", "#4a5a52"],
};

export default function AppearanceTab() {
  const { appearance: a, update, saveError } = useAppearance();

  const setMoney = (key: MoneyKey, hex: string | null) =>
    update((p) => {
      const colors = { ...p.money.colors };
      if (hex === null || hex === moneyDefault(p, key)) delete colors[key];
      else colors[key] = hex;
      return { ...p, money: { ...p.money, colors } };
    });
  const setSection = (key: SectionKey, hex: string | null) =>
    update((p) => {
      const sections = { ...p.web.sections };
      if (hex === null || hex === sectionDefault(p, key)) delete sections[key];
      else sections[key] = hex;
      return { ...p, web: { ...p.web, sections } };
    });
  const setCategory = (id: string, hex: string | null) =>
    update((p) => {
      const categories = { ...p.categories };
      if (hex === null || hex === defaultCategoryColor(id)) delete categories[id];
      else categories[id] = hex;
      return { ...p, categories };
    });

  const categoryRows = (list: Category[]) =>
    list.map((c) => (
      <ColorRow key={c.id} label={c.name} value={a.categories[c.id] ?? defaultCategoryColor(c.id)}
        changed={c.id in a.categories} onChange={(v) => setCategory(c.id, v)}
        icon={<c.icon size={28} stroke={1.3} color={a.categories[c.id] ?? defaultCategoryColor(c.id)} />} />
    ));

  return (
    <>
      {saveError && <div className="money-settings-error">No se pudo guardar en la Pi: {saveError}</div>}
      <h3>Estilo de la app</h3>
      <div className="money-presets">
        {(Object.keys(PRESET_LABELS) as Preset[]).map((p) => {
          const active = a.money.preset === p && !Object.keys(a.money.colors).length;
          return (
            <button key={p} className={`money-preset${a.money.preset === p ? " is-active" : ""}`}
              onClick={() => update((prev) => applyMoneyPreset(prev, p))}>
              <span className="money-preset-swatches">
                {PREVIEW[p].map((hex) => <span key={hex} style={{ background: hex }} />)}
              </span>
              <span className="money-preset-name">
                {active && <IconCheck size={16} stroke={2.4} />} {PRESET_LABELS[p]}
              </span>
            </button>
          );
        })}
      </div>
      <p className="money-hint">
        Clásico deja la app como era, también los colores de las categorías. Después puedes cambiar cualquier color.
      </p>

      <h3>Colores de la app</h3>
      {MONEY_KEYS.map((k) => (
        <ColorRow key={k} label={MONEY_LABELS[k]} value={moneyHex(a, k)} changed={k in a.money.colors}
          onChange={(v) => setMoney(k, v)} />
      ))}

      <h3>Categorías de gasto</h3>
      {categoryRows(EXPENSE_CATEGORIES)}
      <h3>Ingresos</h3>
      {categoryRows(INCOME_CATEGORIES)}
      <h3>Apartar</h3>
      {categoryRows(SET_ASIDE_CATEGORIES)}

      <h3>Secciones de la web</h3>
      <p className="money-hint">El estilo de la web ({PRESET_LABELS[a.web.preset]}) se cambia en Ajustes de la web.</p>
      {SECTION_KEYS.map((k) => (
        <ColorRow key={k} label={SECTION_LABELS[k]} value={sectionHex(a, k)} changed={k in a.web.sections}
          onChange={(v) => setSection(k, v)} />
      ))}
    </>
  );
}

function ColorRow({ label, value, changed, onChange, icon }: {
  label: string;
  value: string;
  changed: boolean;
  onChange: (hex: string | null) => void;
  icon?: React.ReactNode;
}) {
  return (
    <div className="money-row">
      {icon ?? <span className="money-color-dot" style={{ background: value }} />}
      <span className="money-row-name">
        {label}
        {changed && <small>Cambiado</small>}
      </span>
      {changed && (
        <button className="money-row-link" onClick={() => onChange(null)} aria-label={`Restablecer ${label}`}>
          <IconArrowBackUp size={22} stroke={1.6} />
        </button>
      )}
      <label className="money-color-input" style={{ background: value }}>
        <input type="color" value={value} onChange={(e) => onChange(e.target.value.toLowerCase())}
          aria-label={`Color de ${label}`} />
      </label>
    </div>
  );
}
