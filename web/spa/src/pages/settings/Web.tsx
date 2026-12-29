// Ajustes > Web: modo claro/oscuro y qué secciones se ven en el menú y en Inicio, y en qué orden.
// Se guarda con la apariencia (en la Pi) y vale para todos los dispositivos.

import { ActionIcon, Button, Card, Checkbox, Group, SegmentedControl, Stack, Switch, Table, Text } from "@mantine/core";
import { IconArrowDown, IconArrowUp, IconEye } from "@tabler/icons-react";
import { useState } from "react";
import { isDemo } from "../../api";
import { type Layout, type LayoutKey, NOT_IN_HOME, SECTION_LABELS, sectionVar, useAppearance } from "../../appearance";
import { enterDemo } from "../../demo";

export default function WebSettings() {
  const { appearance, update, saveError } = useAppearance();
  const layout = appearance.layout;
  const set = (patch: Partial<Layout>) => update((a) => ({ ...a, layout: { ...a.layout, ...patch } }));
  const toggle = (list: LayoutKey[], key: LayoutKey, show: boolean) =>
    show ? list.filter((k) => k !== key) : [...list, key];
  const move = (i: number, delta: number) => {
    const order = [...layout.order];
    [order[i], order[i + delta]] = [order[i + delta], order[i]];
    set({ order });
  };

  return (
    <Stack gap="lg">
      <Text c="dimmed" size="sm">Cómo se ve la web. Se guarda al momento y vale en todos tus dispositivos.</Text>
      {saveError && <Text size="sm" c="red">{saveError}</Text>}

      <Card withBorder radius="lg">
        <Text fw={700} mb="xs">Modo</Text>
        <SegmentedControl value={layout.mode} onChange={(v) => set({ mode: v as Layout["mode"] })}
          data={[{ value: "auto", label: "Automático" }, { value: "light", label: "Claro" }, { value: "dark", label: "Oscuro" }]} />
        <Text size="sm" c="dimmed" mt="xs">Automático sigue el modo del móvil u ordenador.</Text>
      </Card>

      <Card withBorder radius="lg">
        <Text fw={700}>Secciones</Text>
        <Text size="sm" c="dimmed" mb="sm">
          El orden vale para el menú y para las tarjetas de Inicio. Inicio va siempre primero en el menú.
        </Text>
        <Table verticalSpacing={6} data-no-swipe>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Sección</Table.Th>
              <Table.Th ta="center">Menú</Table.Th>
              <Table.Th ta="center">Inicio</Table.Th>
              <Table.Th />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {layout.order.map((key, i) => (
              <Table.Tr key={key}>
                <Table.Td>
                  <Text fw={600} style={{ color: sectionVar(key) }}>{SECTION_LABELS[key]}</Text>
                </Table.Td>
                <Table.Td>
                  <Group justify="center">
                    <Checkbox aria-label={`${SECTION_LABELS[key]} en el menú`} checked={!layout.hidden_menu.includes(key)}
                      onChange={(e) => set({ hidden_menu: toggle(layout.hidden_menu, key, e.currentTarget.checked) })} />
                  </Group>
                </Table.Td>
                <Table.Td>
                  <Group justify="center">
                    {!NOT_IN_HOME.includes(key) && (
                      <Checkbox aria-label={`${SECTION_LABELS[key]} en Inicio`} checked={!layout.hidden_home.includes(key)}
                        onChange={(e) => set({ hidden_home: toggle(layout.hidden_home, key, e.currentTarget.checked) })} />
                    )}
                  </Group>
                </Table.Td>
                <Table.Td w={72}>
                  <Group gap={2} wrap="nowrap">
                    <ActionIcon variant="subtle" color="gray" disabled={i === 0} onClick={() => move(i, -1)}
                      aria-label={`Subir ${SECTION_LABELS[key]}`}><IconArrowUp size={16} /></ActionIcon>
                    <ActionIcon variant="subtle" color="gray" disabled={i === layout.order.length - 1} onClick={() => move(i, 1)}
                      aria-label={`Bajar ${SECTION_LABELS[key]}`}><IconArrowDown size={16} /></ActionIcon>
                  </Group>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
        <Text size="xs" c="dimmed" mt="xs">
          Si quitas Gastos del menú, sigue abajo como «App de gastos» y en el botón de arriba a la derecha.
        </Text>
        <Switch mt="md" checked={layout.day} onChange={(e) => set({ day: e.currentTarget.checked })}
          label="Mostrar «Tu día» en Inicio" />
      </Card>

      {!isDemo && <DemoCard />}
    </Stack>
  );
}

function DemoCard() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const enter = async () => {
    setBusy(true);
    setError(null);
    try {
      await enterDemo();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  };
  return (
    <Card withBorder radius="lg">
      <Text fw={700}>Demostración</Text>
      <Text size="sm" c="dimmed" mb="sm">
        La web entera con datos inventados, para enseñarla. Se puede tocar todo: nada se guarda ni se envía. Tu sesión se
        cierra en este dispositivo, así que para volver tendrás que poner la contraseña.
      </Text>
      <Button w="fit-content" variant="default" leftSection={<IconEye size={16} />} disabled={busy} onClick={enter}>
        {busy ? "Preparando…" : "Ver demostración"}
      </Button>
      {error && <Text size="sm" c="red" mt="xs">{error}</Text>}
    </Card>
  );
}
