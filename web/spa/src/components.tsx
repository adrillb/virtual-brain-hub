import { Alert, Card, Group, Loader, Text } from "@mantine/core";
import { IconAlertTriangle } from "@tabler/icons-react";
import type { ReactNode } from "react";

// Cifra destacada con su etiqueta.
export function StatCard({ label, value, hint, color }: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  color?: string;
}) {
  return (
    <Card withBorder padding="md">
      <Text size="xs" c="dimmed" tt="uppercase" fw={600}>
        {label}
      </Text>
      <Text fz={28} fw={700} c={color} lh={1.2} mt={4}>
        {value}
      </Text>
      {hint && (
        <Text size="xs" c="dimmed" mt={2}>
          {hint}
        </Text>
      )}
    </Card>
  );
}

// Estado de carga/error común a todas las pantallas.
export function LoadState({ loading, error, hasData }: { loading: boolean; error: string | null; hasData: boolean }) {
  if (error) {
    return (
      <Alert color="red" variant="light" icon={<IconAlertTriangle size={18} />} title="No se pudieron cargar los datos">
        {error}
      </Alert>
    );
  }
  if (loading && !hasData) {
    return (
      <Group justify="center" p="xl">
        <Loader />
      </Group>
    );
  }
  return null;
}
