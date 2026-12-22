// Ajustes > Copias de seguridad > Imagen de la SD: pedir una nueva y ver por dónde va.
// La prepara la Pi, la recoge el PC (scripts/sd-image.sh) y OneDrive la sube desde su carpeta.

import { Alert, Badge, Button, Card, Group, Loader, Stack, Text } from "@mantine/core";
import { IconDeviceSdCard } from "@tabler/icons-react";
import { useState } from "react";
import { api } from "../../api";
import { LoadState } from "../../components";
import { ask } from "../../dialogs";
import { formatDateTime } from "../../format";
import { useApi } from "../../useApi";

interface Image {
  file: string;
  at: string;
  bytes: number;
}

interface SdStatus {
  state: "idle" | "requested" | "copying" | "checking" | "compressing" | "ready" | "error";
  error: string | null;
  started: string | null;
  image: Image | null;
  saved: (Image & { saved_at: string }) | null;
}

const STEPS: Partial<Record<SdStatus["state"], string>> = {
  requested: "Empezando",
  copying: "Paso 1 de 3: copiando los ficheros",
  checking: "Paso 2 de 3: comprobando la imagen",
  compressing: "Paso 3 de 3: comprimiendo y cifrando",
};
const gb = (b: number) => `${(b / 1e9).toLocaleString("es-ES", { maximumFractionDigits: 1 })} GB`;

export default function SdImage() {
  const { data, error, loading, reload } = useApi<SdStatus>("/api/backups/sd-image", 15_000);
  const [sending, setSending] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const step = data && STEPS[data.state];

  const create = async () => {
    const ok = await ask({
      title: "¿Crear una imagen nueva?",
      text: "La Pi tardará un buen rato y puede ir algo más lenta mientras tanto. Todo sigue funcionando.",
      confirm: "Crear imagen",
    });
    if (!ok) return;
    setSending(true);
    setFailed(null);
    try {
      await api.post("/api/backups/sd-image", {});
    } catch (e) {
      setFailed(e instanceof Error ? e.message : String(e));
    }
    setSending(false);
    reload();
  };

  return (
    <Card withBorder radius="lg">
      <Group justify="space-between" mb="xs">
        <Text fw={700}>Imagen de la SD</Text>
        {data?.state === "ready" && <Badge color="yellow" variant="light">Por recoger</Badge>}
        {data?.state === "idle" && data.saved && <Badge color="green" variant="light">Guardada</Badge>}
        {data?.state === "error" && <Badge color="red" variant="light">Ha fallado</Badge>}
      </Group>
      <LoadState loading={loading} error={error} hasData={!!data} />
      {data && (
        <Stack gap="sm">
          <Text size="sm">
            {data.saved
              ? <>Última guardada: {formatDateTime(data.saved.at)} · {gb(data.saved.bytes)}</>
              : "Aún no hay ninguna guardada."}
          </Text>
          {step && (
            <Group gap="xs" wrap="nowrap">
              <Loader size="xs" />
              <Text size="sm">
                {step}
                {data.started && ` · desde las ${new Date(data.started).toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" })}`}
              </Text>
            </Group>
          )}
          {data.image && !step && (
            <Alert color="yellow" variant="light" title="Lista en la Pi, falta que la recoja tu PC">
              {gb(data.image.bytes)}, del {formatDateTime(data.image.at)}. Con el PC encendido empieza a recogerla sola en
              menos de media hora; con mala wifi, la descarga tarda más.
            </Alert>
          )}
          {data.state === "error" && <Text size="sm" c="red">{data.error}</Text>}
          <Button w="fit-content" leftSection={<IconDeviceSdCard size={16} />} loading={sending} disabled={!!step} onClick={create}>
            Crear imagen
          </Button>
          {failed && <Text size="sm" c="red">{failed}</Text>}
          <Text size="xs" c="dimmed">
            Copia de todo el sistema, para rehacer la Pi si muere la tarjeta. Conviene repetirla tras un cambio grande en la
            Pi. Va cifrada con tu misma clave: la última, en OneDrive; la anterior, en tu PC.
          </Text>
        </Stack>
      )}
    </Card>
  );
}
