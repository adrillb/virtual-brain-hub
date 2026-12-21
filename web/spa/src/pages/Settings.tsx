// Ajustes: una pestaña por apartado. En el móvil se cambia de pestaña deslizando, como en ToDos.

import { Stack, Tabs, Title } from "@mantine/core";
import { IconBrandTelegram, IconListCheck, IconPalette } from "@tabler/icons-react";
import { useRef, useState } from "react";
import AppearanceSettings from "./settings/Appearance";
import TelegramSettings from "./settings/Telegram";
import TodosSettings from "./settings/Todos";

const TABS = [
  { value: "apariencia", label: "Apariencia", icon: IconPalette, view: AppearanceSettings },
  { value: "telegram", label: "Telegram", icon: IconBrandTelegram, view: TelegramSettings },
  { value: "todos", label: "ToDos", icon: IconListCheck, view: TodosSettings },
] as const;
type Tab = (typeof TABS)[number]["value"];

export default function SettingsPage() {
  const [tab, setTab] = useState<Tab>("apariencia");
  const [enterFrom, setEnterFrom] = useState<"left" | "right" | null>(null);
  const touch = useRef<{ x: number; y: number } | null>(null);
  const index = TABS.findIndex((t) => t.value === tab);

  const go = (next: Tab) => {
    if (next === tab) return;
    setEnterFrom(TABS.findIndex((t) => t.value === next) > index ? "right" : "left");
    setTab(next);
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
        const next = TABS[index + (dx < 0 ? 1 : -1)];
        if (next) go(next.value);
      }}>
      <Title order={2}>Ajustes</Title>
      <Tabs value={tab} onChange={(v) => v && go(v as Tab)} keepMounted={false}>
        <Tabs.List>
          {TABS.map(({ value, label, icon: Icon }) => (
            <Tabs.Tab key={value} value={value} leftSection={<Icon size={16} />}>{label}</Tabs.Tab>
          ))}
        </Tabs.List>
      </Tabs>
      {TABS.map(({ value, view: View }) =>
        value === tab ? (
          <div key={value} className={enterFrom ? `vbh-in-from-${enterFrom}` : undefined}>
            <View />
          </div>
        ) : null,
      )}
    </Stack>
  );
}
