// Notas con enlaces. Se guardan como texto, [Texto](https://…), el formato que el bot ya convierte en Telegram.

import { Anchor, Button, Group, Stack, Text, Textarea, TextInput } from "@mantine/core";
import { IconLink } from "@tabler/icons-react";
import { type KeyboardEvent, type ReactNode, type Ref, useImperativeHandle, useRef, useState } from "react";

// Un enlace con texto o una dirección suelta. Solo http(s): nada de javascript: ni similares.
const LINKS = /\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|https?:\/\/[^\s<>"]+/g;

// `onlyLinks`: solo los enlaces, sin el resto del texto.
export function LinkedText({ children, onlyLinks = false }: { children: string; onlyLinks?: boolean }) {
  const out: ReactNode[] = [];
  let end = 0;
  for (const m of children.matchAll(LINKS)) {
    // En una dirección suelta, el punto o la coma finales son de la frase.
    const url = m[2] ?? m[0].replace(/[.,;:!?)\]]+$/, "");
    out.push(children.slice(end, m.index));
    out.push(
      <Anchor key={m.index} href={url} target="_blank" rel="noopener noreferrer" inherit underline="always"
        onClick={(e) => e.stopPropagation()}>{m[1] ?? url.replace(/^https?:\/\/(www\.)?/, "")}</Anchor>,
    );
    end = m.index + (m[2] ? m[0].length : url.length);
  }
  out.push(children.slice(end));
  return <>{onlyLinks ? out.filter((x) => typeof x !== "string") : out}</>;
}

// Dirección lista para guardar ("ejemplo.com" -> "https://ejemplo.com"), o null si no lo es.
export function cleanUrl(text: string): string | null {
  const raw = text.trim();
  if (!raw || /\s/.test(raw)) return null;
  try {
    const url = new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(raw) ? raw : `https://${raw}`);
    if (!/^https?:$/.test(url.protocol) || !/[.:]|^localhost$/.test(url.hostname)) return null;
    return url.href.replace(/\(/g, "%28").replace(/\)/g, "%29");
  } catch {
    return null;
  }
}

// [texto](dirección); sin texto se muestra la propia dirección.
export function mdLink(label: string, url: string): string {
  const text = label.replace(/[[\]\n]/g, " ").trim() || url.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "");
  return `[${text}](${url})`;
}

// Lo que hay que guardar: la nota con el enlace que se estuviera rellenando, aunque no se haya pulsado «Añadir enlace».
export interface NoteHandle {
  final: () => string;
}

export default function NoteInput({ label, value, onChange, minRows = 1, ref }: {
  label: string; value: string; onChange: (value: string) => void; minRows?: number; ref?: Ref<NoteHandle>;
}) {
  const area = useRef<HTMLTextAreaElement>(null);
  // Formulario del enlace: dónde entra (lo seleccionado se sustituye), su texto y su dirección.
  const [link, setLink] = useState<{ from: number; to: number; text: string; url: string } | null>(null);
  const url = link && cleanUrl(link.url);

  const open = () => {
    const el = area.current;
    // Sin haber tocado la nota el cursor está al principio: entonces, al final.
    const used = !!el && (el.selectionEnd > 0);
    const from = used ? el.selectionStart : value.length;
    const to = used ? el.selectionEnd : value.length;
    const selected = value.slice(from, to).trim();
    setLink(cleanUrl(selected) && /[/.]/.test(selected) ? { from, to, text: "", url: selected } : { from, to, text: selected, url: "" });
  };
  const withLink = () => {
    if (!link || !url) return value;
    const before = value.slice(0, link.from);
    const after = value.slice(link.to);
    return `${before}${/\S$/.test(before) ? " " : ""}${mdLink(link.text, url)}${/^\S/.test(after) ? " " : ""}${after}`;
  };
  const insert = () => {
    if (!url) return;
    onChange(withLink());
    setLink(null);
  };
  useImperativeHandle(ref, () => ({ final: withLink }));
  // Enter añade el enlace, sin enviar el formulario que lo contiene.
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    insert();
  };

  return (
    <div>
      <Textarea ref={area} label={label} autosize minRows={minRows} value={value} onChange={(e) => onChange(e.currentTarget.value)} />
      {!link ? (
        <Group gap="sm" mt={4}>
          <Button size="compact-xs" variant="subtle" color="gray" leftSection={<IconLink size={14} />} onClick={open}>Añadir enlace</Button>
          {value.search(LINKS) >= 0 && (
            <Group gap="sm" fz="sm"><Text size="xs" c="dimmed">Abrir:</Text><LinkedText onlyLinks>{value}</LinkedText></Group>
          )}
        </Group>
      ) : (
        <Stack gap="xs" mt="xs" p="sm" style={{ border: "1px solid var(--mantine-color-default-border)", borderRadius: "var(--mantine-radius-md)" }}>
          <TextInput size="sm" label="Texto a mostrar" placeholder="Reserva del hotel" value={link.text} onKeyDown={onKeyDown}
            onChange={(e) => setLink({ ...link, text: e.currentTarget.value })} />
          <TextInput size="sm" label="Dirección" placeholder="https://…" value={link.url} inputMode="url" autoCapitalize="none"
            autoCorrect="off" onKeyDown={onKeyDown} onChange={(e) => setLink({ ...link, url: e.currentTarget.value })} />
          {link.url.trim() && !url && <Text size="xs" c="dimmed">Esa dirección no parece válida.</Text>}
          <Group gap="xs" justify="flex-end">
            <Button size="xs" variant="default" onClick={() => setLink(null)}>Cancelar</Button>
            <Button size="xs" disabled={!url} onClick={insert}>Añadir enlace</Button>
          </Group>
        </Stack>
      )}
    </div>
  );
}
