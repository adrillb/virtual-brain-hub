// Campo de texto con un botón que despliega emojis habituales: el elegido se inserta donde esté el cursor.
// Son texto normal (los dibuja el propio dispositivo), así que salen igual en Telegram y en el buscador.

import { ActionIcon, Collapse, Text, TextInput, type TextInputProps, UnstyledButton } from "@mantine/core";
import { IconMoodSmile } from "@tabler/icons-react";
import { type Ref, useImperativeHandle, useRef, useState } from "react";

const GROUPS: [string, string][] = [
  ["Habituales", "⭐ ❗ ❓ ✅ ⏰ 📌 🔥 💡 🎯 📅 🔔 ❤️ 👍 🎉 🙏 💪"],
  ["Casa y compras", "🏠 🛒 🧹 🧺 🧽 🗑️ 🔧 🔨 🪛 💡 🛋️ 🛏️ 🚿 🔑 📦 🎁"],
  ["Comida", "🍽️ 🍳 🥦 🍎 🥖 🥩 🐟 🍕 🍰 ☕ 🍺 🍷"],
  ["Salud y deporte", "🩺 💊 🦷 👓 💉 🧘 🏃 🏋️ 🚴 🏊 ⚽ 💇"],
  ["Trabajo y papeleo", "💼 💻 📞 📧 📝 📄 📊 🏦 💶 💳 🧾 🎓 📚 🖨️"],
  ["Viajes y transporte", "✈️ 🚗 🚆 🚌 ⛽ 🅿️ 🏨 🧳 🗺️ 🏖️ 🏔️ 📷"],
  ["Ocio y gente", "🎬 🎵 🎮 🎟️ 🎂 👨‍👩‍👧 👶 💑 🐶 🐱 🌱 🌧️"],
];
const RECENT_KEY = "vbh-emoji-recent";
const MAX_RECENT = 8;

function readRecent(): string[] {
  try {
    const list = JSON.parse(localStorage.getItem(RECENT_KEY) ?? "[]");
    return Array.isArray(list) ? list.filter((e) => typeof e === "string").slice(0, MAX_RECENT) : [];
  } catch {
    return [];
  }
}

export default function EmojiInput({ value, onChange, ref, ...props }: Omit<TextInputProps, "value" | "onChange" | "ref"> & {
  value: string; onChange: (value: string) => void; ref?: Ref<HTMLInputElement>;
}) {
  const input = useRef<HTMLInputElement>(null);
  useImperativeHandle(ref, () => input.current!);
  const caret = useRef<number | null>(null); // null = al final
  const [opened, setOpened] = useState(false);
  const [recent, setRecent] = useState(readRecent);

  const toggle = () => {
    if (!opened) {
      input.current?.blur(); // en el móvil, que el teclado no tape el panel
      setRecent(readRecent());
    }
    setOpened(!opened);
  };
  const insert = (emoji: string) => {
    const at = Math.min(caret.current ?? value.length, value.length);
    const before = value.slice(0, at);
    const after = value.slice(at);
    // Un espacio de separación, salvo que ya lo haya o que siga a otro emoji.
    const lead = /[\p{L}\p{N}]$/u.test(before) ? " " : "";
    const trail = /^[\p{L}\p{N}]/u.test(after) ? " " : "";
    onChange(before + lead + emoji + trail + after);
    caret.current = at + lead.length + emoji.length;
    localStorage.setItem(RECENT_KEY, JSON.stringify([emoji, ...readRecent().filter((e) => e !== emoji)].slice(0, MAX_RECENT)));
  };

  const groups = recent.length ? [["Recientes", recent.join(" ")], ...GROUPS] : GROUPS;
  return (
    <div>
      <TextInput {...props} ref={input} value={value}
        onChange={(e) => {
          caret.current = e.currentTarget.selectionStart;
          onChange(e.currentTarget.value);
        }}
        onSelect={(e) => { caret.current = e.currentTarget.selectionStart; }}
        rightSection={
          <ActionIcon variant="subtle" color={opened ? "accent" : "gray"} onClick={toggle} aria-expanded={opened}
            aria-label={opened ? "Cerrar los emojis" : "Añadir un emoji"}>
            <IconMoodSmile size={20} stroke={1.7} />
          </ActionIcon>
        } />
      <Collapse expanded={opened}>
        {opened && (
          <div className="vbh-emojis">
            {groups.map(([name, list]) => (
              <div key={name}>
                <Text size="xs" c="dimmed">{name}</Text>
                <div className="vbh-emoji-grid">
                  {list.split(" ").map((e) => (
                    <UnstyledButton key={e} onClick={() => insert(e)} aria-label={`Añadir ${e}`}>{e}</UnstyledButton>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </Collapse>
    </div>
  );
}
