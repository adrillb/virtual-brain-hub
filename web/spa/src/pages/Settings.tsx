// Ajustes: al abrir, la lista de apartados; al tocar uno, su pantalla (/ajustes/<apartado>).
// Dentro de un apartado se pasa al siguiente o al anterior deslizando, como en ToDos.

import { ActionIcon, Card, Group, Stack, Text, Title, UnstyledButton } from "@mantine/core";
import {
  IconArrowLeft, IconBrandTelegram, IconChevronRight, IconLayoutDashboard, IconListCheck, IconPalette, IconServer,
  IconWallet,
} from "@tabler/icons-react";
import { useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import AppearanceSettings from "./settings/Appearance";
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
    hint: "Plazo por defecto, aviso al crear para hoy y etiquetas" },
  { value: "web", label: "Web", icon: IconLayoutDashboard, view: WebSettings,
    hint: "Modo claro u oscuro, y qué secciones se ven en el menú y en Inicio" },
  { value: "sistema", label: "Sistema", icon: IconServer, view: SystemSettings,
    hint: "Copias de seguridad y avisos por Telegram si la Pi tiene problemas" },
] as const;

export default function SettingsPage() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const current = SECTIONS.findIndex((s) => pathname === `/ajustes/${s.value}`);
  const [enterFrom, setEnterFrom] = useState<"left" | "right" | null>(null);
  const touch = useRef<{ x: number; y: number } | null>(null);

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
  const go = (index: number) => {
    const next = SECTIONS[index];
    if (!next) return;
    setEnterFrom(index > current ? "right" : "left");
    navigate(`/ajustes/${next.value}`, { replace: true });
  };

  return (
    <Stack gap="md" maw={860}
      onTouchStart={(e) => {
        const target = e.target as HTMLElement;
        touch.current = target.closest("input, textarea, table, [data-no-swipe], .mantine-ColorPicker-root") ? null
          : { x: e.touches[0].clientX, y: e.touches[0].clientY };
      }}
      onTouchEnd={(e) => {
        const start = touch.current;
        touch.current = null;
        if (!start) return;
        const dx = e.changedTouches[0].clientX - start.x;
        const dy = e.changedTouches[0].clientY - start.y;
        if (Math.abs(dx) < 60 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
        go(current + (dx < 0 ? 1 : -1));
      }}>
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
