// Ajustes de la web: estilo y colores de la web, de la app de gastos y de cada categoría.
// Los cambios se ven al momento y se guardan en la Pi (valen en todos tus dispositivos).

import {
  ActionIcon, Alert, Button, Card, ColorInput, Group, SimpleGrid, Stack, Text, Title, Tooltip, UnstyledButton,
} from "@mantine/core";
import { IconArrowBackUp, IconCheck } from "@tabler/icons-react";
import type { ReactNode } from "react";
import {
  MONEY_KEYS, MONEY_LABELS, type MoneyKey, moneyDefault, moneyHex, PANTONE, type Preset,
  PRESET_LABELS, SECTION_KEYS, SECTION_LABELS, type SectionKey, sectionDefault, sectionHex, useAppearance,
} from "../appearance";
import { applyMoneyPreset } from "../money/AppearanceTab";
import {
  type Category, defaultCategoryColor, EXPENSE_CATEGORIES, INCOME_CATEGORIES, SET_ASIDE_CATEGORIES,
} from "../money/categories";

// Muestras rápidas en el selector: la paleta Pantone y los colores de antes.
const SWATCHES = [
  PANTONE.principal, PANTONE.acento, PANTONE.texto, PANTONE.apoyo, PANTONE.fondo,
  "#3460b8", "#12a3b4", "#9a72d8", "#5b8def", "#e5677d", "#7cc794", "#f08080",
];

const WEB_PREVIEW: Record<Preset, string[]> = {
  pantone: [PANTONE.fondo, PANTONE.apoyo, PANTONE.texto, PANTONE.principal, PANTONE.acento],
  classic: ["#ffffff", "#868e96", "#12b886", "#4c6ef5", "#15aabf"],
};
const MONEY_PREVIEW: Record<Preset, string[]> = {
  pantone: ["#685bc7", "#0aafc7", "#e5677d", "#dde5ed", "#041e42"],
  classic: ["#7cc794", "#f08080", "#5a9bd8", "#f1fbf4", "#4a5a52"],
};

export default function SettingsPage() {
  const { appearance: a, update, saveError } = useAppearance();

  const setWebPreset = (preset: Preset) => update((p) => ({ ...p, web: { preset, sections: {} } }));
  const setSection = (key: SectionKey, hex: string | null) =>
    update((p) => ({ ...p, web: { ...p.web, sections: put(p.web.sections, key, hex, sectionDefault(p, key)) } }));
  const setMoney = (key: MoneyKey, hex: string | null) =>
    update((p) => ({ ...p, money: { ...p.money, colors: put(p.money.colors, key, hex, moneyDefault(p, key)) } }));
  const setCategory = (id: string, hex: string | null) =>
    update((p) => ({ ...p, categories: put(p.categories, id, hex, defaultCategoryColor(id)) as Record<string, string> }));

  const categoryCard = (title: string, list: Category[]) => (
    <Card withBorder radius="lg">
      <Text fw={700} mb="sm">{title}</Text>
      <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="xs">
        {list.map((c) => {
          const value = a.categories[c.id] ?? defaultCategoryColor(c.id);
          return (
            <ColorRow key={c.id} label={c.name} value={value} changed={c.id in a.categories}
              icon={<c.icon size={22} stroke={1.5} color={value} />} onChange={(v) => setCategory(c.id, v)} />
          );
        })}
      </SimpleGrid>
    </Card>
  );

  return (
    <Stack gap="lg" maw={860}>
      <div>
        <Title order={2}>Ajustes</Title>
        <Text c="dimmed">Colores de la web y de la app de gastos. Se guardan en la Pi y valen en todos tus dispositivos.</Text>
      </div>
      {saveError && <Alert color="red" variant="light">No se pudo guardar en la Pi: {saveError}</Alert>}

      <Card withBorder radius="lg">
        <Text fw={700}>Estilo de la web</Text>
        <Text size="sm" c="dimmed" mb="sm">Cambiar de estilo quita los colores que hayas cambiado en las secciones.</Text>
        <PresetPicker value={a.web.preset} previews={WEB_PREVIEW} onPick={setWebPreset}
          clean={!Object.keys(a.web.sections).length} />
        <Text fw={600} mt="lg" mb="xs">Secciones</Text>
        <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="xs">
          {SECTION_KEYS.map((k) => (
            <ColorRow key={k} label={SECTION_LABELS[k]} value={sectionHex(a, k)} changed={k in a.web.sections}
              onChange={(v) => setSection(k, v)} />
          ))}
        </SimpleGrid>
      </Card>

      <Card withBorder radius="lg">
        <Text fw={700}>Estilo de la app de gastos</Text>
        <Text size="sm" c="dimmed" mb="sm">
          Clásico deja la app como era, también los colores de las categorías.
        </Text>
        <PresetPicker value={a.money.preset} previews={MONEY_PREVIEW}
          onPick={(p) => update((prev) => applyMoneyPreset(prev, p))} clean={!Object.keys(a.money.colors).length} />
        <Text fw={600} mt="lg" mb="xs">Colores de la app</Text>
        <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="xs">
          {MONEY_KEYS.map((k) => (
            <ColorRow key={k} label={MONEY_LABELS[k]} value={moneyHex(a, k)} changed={k in a.money.colors}
              onChange={(v) => setMoney(k, v)} />
          ))}
        </SimpleGrid>
      </Card>

      {categoryCard("Categorías de gasto", EXPENSE_CATEGORIES)}
      {categoryCard("Categorías de ingreso", INCOME_CATEGORIES)}
      {categoryCard("Apartar", SET_ASIDE_CATEGORIES)}

      <Group>
        <Button variant="default" leftSection={<IconArrowBackUp size={16} />}
          onClick={() => update(() => ({ web: { preset: "pantone", sections: {} }, money: { preset: "pantone", colors: {} }, categories: {} }))}>
          Restablecer todo
        </Button>
      </Group>
    </Stack>
  );
}

function put<K extends string>(map: Partial<Record<K, string>>, key: K, hex: string | null, def: string) {
  const next = { ...map };
  if (hex === null || hex.toLowerCase() === def) delete next[key];
  else next[key] = hex.toLowerCase();
  return next;
}

function PresetPicker({ value, previews, onPick, clean }: {
  value: Preset;
  previews: Record<Preset, string[]>;
  onPick: (p: Preset) => void;
  clean: boolean;
}) {
  return (
    <SimpleGrid cols={2} spacing="sm">
      {(Object.keys(PRESET_LABELS) as Preset[]).map((p) => (
        <UnstyledButton key={p} onClick={() => onPick(p)}
          style={{
            borderRadius: 12, padding: 10,
            border: `2px solid ${value === p ? "var(--mantine-primary-color-filled)" : "var(--mantine-color-default-border)"}`,
          }}>
          <Group gap={0} h={36} style={{ borderRadius: 8, overflow: "hidden" }} wrap="nowrap">
            {previews[p].map((hex, i) => <div key={i} style={{ flex: 1, height: "100%", background: hex }} />)}
          </Group>
          <Group gap={4} mt={8}>
            {value === p && <IconCheck size={16} stroke={2.4} />}
            <Text fw={700} size="sm">{PRESET_LABELS[p]}</Text>
            {value === p && !clean && <Text size="xs" c="dimmed">· con cambios</Text>}
          </Group>
        </UnstyledButton>
      ))}
    </SimpleGrid>
  );
}

function ColorRow({ label, value, changed, onChange, icon }: {
  label: string;
  value: string;
  changed: boolean;
  onChange: (hex: string | null) => void;
  icon?: ReactNode;
}) {
  return (
    <Group gap="xs" wrap="nowrap">
      <Group gap={8} w={150} wrap="nowrap" style={{ flex: "none" }}>
        {icon}
        <Text size="sm" fw={changed ? 600 : 400} truncate>{label}</Text>
      </Group>
      <ColorInput value={value} onChangeEnd={(v) => /^#[0-9a-f]{6}$/i.test(v) && onChange(v)} format="hex"
        swatches={SWATCHES} swatchesPerRow={6} withEyeDropper={false} style={{ flex: 1 }} aria-label={`Color de ${label}`} />
      <Tooltip label="Restablecer" disabled={!changed}>
        <ActionIcon variant="subtle" color="gray" onClick={() => onChange(null)} disabled={!changed}
          aria-label={`Restablecer ${label}`}>
          <IconArrowBackUp size={18} />
        </ActionIcon>
      </Tooltip>
    </Group>
  );
}
