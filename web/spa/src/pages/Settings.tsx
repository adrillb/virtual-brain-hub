// Ajustes: al abrir, la lista de apartados; al tocar uno, su pantalla (/ajustes/<apartado>).
// Dentro de un apartado se pasa al siguiente o al anterior deslizando, como en ToDos.

import { ActionIcon, Card, Group, Stack, Text, Title, UnstyledButton } from "@mantine/core";
import {
  IconArchive, IconArrowLeft, IconBrandTelegram, IconChevronRight, IconDatabaseExport, IconLayoutDashboard, IconListCheck, IconPalette, IconServer,
  IconWallet,
} from "@tabler/icons-react";
import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useSwipe } from "../useSwipe";
import AppearanceSettings from "./settings/Appearance";
import ArchiveSettings from "./settings/Archive";
import BackupsSettings from "./settings/Backups";
import FinanceSettings from "./settings/Finances";
import TelegramSettings from "./settings/Telegram";
import SystemSettings from "./settings/System";
import TodosSettings from "./settings/Todos";
import WebSettings from "./settings/Web";

const SECTIONS = [
  { value: "apariencia", label: "Apariencia", icon: IconPalette, view: AppearanceSettings,
    hint: "Estilo y colores de la web, la app de gastos y las categorías" },
  { value: "telegram", label: "Telegram", icon: IconBrandTelegram, view: TelegramSettings,
    hint: "Resumen diario, repaso de objetivos y avisos urgentes" },
  { value: "finanzas", label: "Finanzas", icon: IconWallet, view: FinanceSettings,
    hint: "Alertas de presupuesto, recordatorio de apuntar, categorías y exportar" },
  { value: "todos", label: "ToDos", icon: IconListCheck, view: TodosSettings,
    hint: "Plazo por defecto y etiquetas" },
  { value: "archivo", label: "Archivo", icon: IconArchive, view: ArchiveSettings,
    hint: "Colecciones y sus campos" },
  { value: "web", label: "Web", icon: IconLayoutDashboard, view: WebSettings,
    hint: "Modo claro u oscuro, y qué secciones se ven en el menú y en Inicio" },
  { value: "copias", label: "Copias de seguridad", icon: IconDatabaseExport, view: BackupsSettings,
    hint: "Última copia, hora de la diaria, canal de Telegram y copia ahora" },
  { value: "sistema", label: "Sistema", icon: IconServer, view: SystemSettings,
    hint: "Avisos por Telegram si la Pi tiene problemas" },
] as const;

export default function SettingsPage() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const current = SECTIONS.findIndex((s) => pathname === `/ajustes/${s.value}`);
  const [enterFrom, setEnterFrom] = useState<"left" | "right" | null>(null);
  const go = (index: number) => {
    const next = SECTIONS[index];
    if (!next) return false;
    setEnterFrom(index > current ? "right" : "left");
    navigate(`/ajustes/${next.value}`, { replace: true });
    return true;
  };
  const swipe = useSwipe((direction) => current >= 0 && go(current + (direction === "left" ? 1 : -1)));

  if (current < 0) {
    return (
      <Stack gap="md" maw={860}>
        <Title order={2}>Ajustes</Title>
        {SECTIONS.map(({ value, label, icon: Icon, hint }) => (
          <UnstyledButton key={value} onClick={() => { setEnterFrom(null); navigate(`/ajustes/${value}`); }}>
            <Card withBorder radius="lg" padding="md">
              <Group wrap="nowrap" gap="md">
                <Icon size={28} stroke={1.6} color="var(--mantine-color-accent-6)" style={{ flex: "none" }} />
                <div style={{ flex: 1, minWidth: 0 }}>
                  <Text fw={700} fz="lg">{label}</Text>
                  <Text size="sm" c="dimmed">{hint}</Text>
                </div>
                <IconChevronRight size={20} color="var(--mantine-color-dimmed)" />
              </Group>
            </Card>
          </UnstyledButton>
        ))}
      </Stack>
    );
  }

  const section = SECTIONS[current];
  const View = section.view;
  return (
    <Stack gap="md" maw={860} {...swipe}>
      <Group gap="xs">
        <ActionIcon variant="subtle" color="gray" size="lg" onClick={() => navigate("/ajustes")} aria-label="Volver a Ajustes">
          <IconArrowLeft size={22} />
        </ActionIcon>
        <Text c="dimmed">Ajustes /</Text>
        <Title order={3}>{section.label}</Title>
      </Group>
      <div key={section.value} className={enterFrom ? `vbh-in-from-${enterFrom}` : undefined}>
        <View />
      </div>
    </Stack>
  );
}
