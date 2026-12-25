// Diálogos propios de la web y la app de gastos, en lugar de confirm() y alert() del navegador.
//   if (await ask({ title: "¿Borrar el aviso?", text: "…", confirm: "Borrar", danger: true })) …
//   await inform({ title: "No se pudo importar", text: "…" });
//   const id = await choose({ title: "¿A cuál?", options: [{ value: "1", label: "Kayak" }] }); // null si no elige
// <Dialogs /> se monta una sola vez, en main.tsx.

import { Button, Group, Modal, ScrollArea, Stack, Text, ThemeIcon } from "@mantine/core";
import { IconAlertTriangle, IconHelp, IconInfoCircle, IconListCheck, IconTrash } from "@tabler/icons-react";
import { type ReactNode, useEffect, useState } from "react";

interface Options {
  title: string;
  text?: ReactNode;
  confirm?: string; // texto del botón principal
  cancel?: string;
  danger?: boolean; // acción que borra: en rojo
}

interface Choice {
  value: string;
  label: string;
  hint?: string; // en gris, a la derecha
}

interface Request extends Options {
  kind: "ask" | "inform" | "choose";
  options?: Choice[];
  resolve: (answer: boolean | string) => void;
}

let show: ((r: Request) => void) | null = null;

const open = (kind: Request["kind"], options: Options & { options?: Choice[] }) =>
  new Promise<boolean | string>((resolve) => {
    if (show) show({ ...options, kind, resolve });
    else resolve(false);
  });

export const ask = (options: Options) => open("ask", options).then((r) => r === true);
export const choose = (options: Options & { options: Choice[] }) =>
  open("choose", options).then((r) => (typeof r === "string" ? r : null));
export const inform = (options: Options) => open("inform", options).then(() => undefined);
// El caso más común: borrar algo.
export const askDelete = (title: string, text?: ReactNode, confirm = "Borrar") => ask({ title, text, confirm, danger: true });

export function Dialogs() {
  // El contenido se conserva mientras dura la animación de cierre.
  const [request, setRequest] = useState<Request | null>(null);
  const [opened, setOpened] = useState(false);
  useEffect(() => {
    show = (r) => {
      setRequest((previous) => {
        previous?.resolve(false); // si había otro abierto, cuenta como cancelado
        return r;
      });
      setOpened(true);
    };
    return () => {
      show = null;
    };
  }, []);

  const answer = (value: boolean | string) => {
    request?.resolve(value);
    setOpened(false);
  };
  const asking = request?.kind === "ask";
  const choosing = request?.kind === "choose";
  const color = request?.danger ? "red" : "accent";
  const Icon = request?.danger ? (asking ? IconTrash : IconAlertTriangle) : asking ? IconHelp : choosing ? IconListCheck : IconInfoCircle;

  return (
    <Modal opened={opened} onClose={() => answer(false)} withCloseButton={false} centered size={380} radius="lg" padding="lg"
      zIndex={1000} overlayProps={{ backgroundOpacity: 0.45, blur: 2 }}
      transitionProps={{ transition: "pop", duration: 160 }} aria-label={request?.title}>
      <Group wrap="nowrap" align="flex-start" gap="md">
        <ThemeIcon variant="light" color={color} size={44} radius="xl" style={{ flex: "none" }}>
          <Icon size={24} stroke={1.7} />
        </ThemeIcon>
        <div style={{ minWidth: 0, flex: 1, paddingTop: request?.text ? 0 : 9 }}>
          <Text fw={700} fz="lg" lh={1.3} style={{ overflowWrap: "anywhere" }}>{request?.title}</Text>
          {request?.text && <Text size="sm" c="dimmed" mt={4} style={{ overflowWrap: "anywhere" }}>{request.text}</Text>}
        </div>
      </Group>
      {choosing && (
        <ScrollArea.Autosize mah="50dvh" mt="md" type="auto">
          <Stack gap={6} p={4}>
            {request?.options?.map((o) => (
              <Button key={o.value} variant="light" color={color} radius="md" size="md" fullWidth justify="space-between"
                rightSection={o.hint && <Text size="xs" c="dimmed">{o.hint}</Text>} onClick={() => answer(o.value)}>
                {o.label}
              </Button>
            ))}
          </Stack>
        </ScrollArea.Autosize>
      )}
      <Group justify="flex-end" gap="sm" mt="lg">
        {(asking || choosing) && <Button variant="default" radius="md" onClick={() => answer(false)}>{request?.cancel ?? "Cancelar"}</Button>}
        {!choosing && (
          <Button color={color} radius="md" data-autofocus onClick={() => answer(true)}>
            {request?.confirm ?? (asking ? "Aceptar" : "Entendido")}
          </Button>
        )}
      </Group>
    </Modal>
  );
}
