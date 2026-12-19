import { ActionIcon, AppShell, Center, Group, Loader, Tabs, Text, Tooltip } from "@mantine/core";
import { IconBrain, IconChecklist, IconLogout, IconMessageChatbot, IconServer } from "@tabler/icons-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { api, setUnauthorizedHandler } from "./api";
import LoginPage from "./pages/Login";
import SystemPage from "./pages/System";
import TasksPage from "./pages/Tasks";

// Las gráficas (recharts) solo se descargan al abrir la pantalla del bot.
const BotPage = lazy(() => import("./pages/Bot"));

const PAGES = [
  { path: "/sistema", label: "Sistema", icon: IconServer },
  { path: "/tareas", label: "Tareas", icon: IconChecklist },
  { path: "/bot", label: "Bot", icon: IconMessageChatbot },
];

export default function App() {
  const [authed, setAuthed] = useState<boolean | null>(null);
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    setUnauthorizedHandler(() => setAuthed(false));
    api
      .get<{ authenticated: boolean }>("/auth/me")
      .then((r) => setAuthed(r.authenticated))
      .catch(() => setAuthed(false));
  }, []);

  if (authed === null) {
    return (
      <Center h="100vh">
        <Loader />
      </Center>
    );
  }
  if (!authed) return <LoginPage onLogin={() => setAuthed(true)} />;

  const logout = async () => {
    await api.post("/auth/logout").catch(() => {});
    setAuthed(false);
  };

  const current = PAGES.find((p) => location.pathname.startsWith(p.path))?.path ?? PAGES[0].path;

  return (
    <AppShell header={{ height: 96 }} padding="md">
      <AppShell.Header px="md" pt="xs">
        <Group justify="space-between">
          <Group gap="xs">
            <IconBrain size={22} />
            <Text fw={700}>Virtual Brain</Text>
          </Group>
          <Tooltip label="Cerrar sesión">
            <ActionIcon variant="subtle" color="gray" onClick={logout} aria-label="Cerrar sesión">
              <IconLogout size={18} />
            </ActionIcon>
          </Tooltip>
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
          <Route path="*" element={<Navigate to="/sistema" replace />} />
        </Routes>
      </AppShell.Main>
    </AppShell>
  );
}
