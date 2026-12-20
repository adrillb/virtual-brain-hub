import { ActionIcon, AppShell, Center, Group, Loader, Tabs, Text, Tooltip } from "@mantine/core";
import { IconBrain, IconChecklist, IconCoin, IconLogout, IconMessageChatbot, IconServer, IconWallet } from "@tabler/icons-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { api, ApiError, setUnauthorizedHandler } from "./api";
import LoginPage from "./pages/Login";
import SystemPage from "./pages/System";
import TasksPage from "./pages/Tasks";

// Las gráficas (recharts) solo se descargan al abrir la pantalla del bot.
const BotPage = lazy(() => import("./pages/Bot"));
const FinancesPage = lazy(() => import("./pages/Finances"));
// Prototipo de la app de gastos: pantalla completa, sin la cabecera del panel.
const MoneyApp = lazy(() => import("./money/MoneyApp"));

const AUTH_FLAG = "vbh-authed";

const PAGES = [
  { path: "/sistema", label: "Sistema", icon: IconServer },
  { path: "/tareas", label: "Tareas", icon: IconChecklist },
  { path: "/finanzas", label: "Finanzas", icon: IconWallet },
  { path: "/bot", label: "Bot", icon: IconMessageChatbot },
];

export default function App() {
  const [authed, setAuthed] = useState<boolean | null>(null);
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    const remember = (value: boolean) => {
      localStorage.setItem(AUTH_FLAG, value ? "1" : "0");
      setAuthed(value);
    };
    setUnauthorizedHandler(() => remember(false));
    api
      .get<{ authenticated: boolean }>("/auth/me")
      .then((r) => remember(r.authenticated))
      // Sin conexión con la Pi (fuera de Tailscale, sin cobertura): si ya habías entrado, se abre igual
      // y la app de gastos funciona con lo guardado en el móvil.
      .catch((e) => setAuthed(e instanceof ApiError ? false : localStorage.getItem(AUTH_FLAG) === "1"));
  }, []);

  if (authed === null) {
    return (
      <Center h="100vh">
        <Loader />
      </Center>
    );
  }
  if (!authed)
    return (
      <LoginPage
        onLogin={() => {
          localStorage.setItem(AUTH_FLAG, "1");
          setAuthed(true);
        }}
      />
    );

  const logout = async () => {
    await api.post("/auth/logout").catch(() => {});
    localStorage.setItem(AUTH_FLAG, "0");
    setAuthed(false);
  };

  if (location.pathname.startsWith("/dinero")) {
    return (
      <Suspense fallback={<Center h="100vh"><Loader /></Center>}>
        <MoneyApp />
      </Suspense>
    );
  }

  const current = PAGES.find((p) => location.pathname.startsWith(p.path))?.path ?? PAGES[0].path;

  return (
    <AppShell header={{ height: 96 }} padding="md">
      <AppShell.Header px="md" pt="xs">
        <Group justify="space-between">
          <Group gap="xs">
            <IconBrain size={22} />
            <Text fw={700}>Virtual Brain</Text>
          </Group>
          <Group gap={4}>
          <Tooltip label="Gastos">
            <ActionIcon variant="subtle" color="teal" onClick={() => navigate("/dinero")} aria-label="Gastos">
              <IconCoin size={18} />
            </ActionIcon>
          </Tooltip>
          <Tooltip label="Cerrar sesión">
            <ActionIcon variant="subtle" color="gray" onClick={logout} aria-label="Cerrar sesión">
              <IconLogout size={18} />
            </ActionIcon>
          </Tooltip>
          </Group>
        </Group>
        <Tabs value={current} onChange={(v) => v && navigate(v)} mt={6}>
          <Tabs.List grow>
            {PAGES.map(({ path, label, icon: Icon }) => (
              <Tabs.Tab key={path} value={path} leftSection={<Icon size={16} />}>
                {label}
              </Tabs.Tab>
            ))}
          </Tabs.List>
        </Tabs>
      </AppShell.Header>
      <AppShell.Main maw={1100} mx="auto">
        <Routes>
          <Route path="/sistema" element={<SystemPage />} />
          <Route path="/tareas" element={<TasksPage />} />
          <Route
            path="/bot"
            element={
              <Suspense fallback={<Center p="xl"><Loader /></Center>}>
                <BotPage />
              </Suspense>
            }
          />
          <Route
            path="/finanzas"
            element={
              <Suspense fallback={<Center p="xl"><Loader /></Center>}>
                <FinancesPage />
              </Suspense>
            }
          />
          <Route path="*" element={<Navigate to="/sistema" replace />} />
        </Routes>
      </AppShell.Main>
    </AppShell>
  );
}
