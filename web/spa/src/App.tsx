import { ActionIcon, AppShell, Burger, Center, Group, Loader, Menu, Text, Tooltip } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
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

// Orden del menú; la primera es la de inicio.
const PAGES = [
  { path: "/finanzas", label: "Finanzas", icon: IconWallet },
  { path: "/tareas", label: "Tareas", icon: IconChecklist },
  { path: "/bot", label: "Bot", icon: IconMessageChatbot },
  { path: "/sistema", label: "Sistema", icon: IconServer },
];

export default function App() {
  const [authed, setAuthed] = useState<boolean | null>(null);
  const navigate = useNavigate();
  const [menuOpen, { open: openMenu, close: closeMenu }] = useDisclosure(false);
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

  const current = PAGES.find((p) => location.pathname.startsWith(p.path)) ?? PAGES[0];

  return (
    <AppShell header={{ height: 56 }} padding="md">
      <AppShell.Header px="md">
        <Group justify="space-between" h="100%">
          <Group gap="xs">
            <Menu opened={menuOpen} onChange={(o) => (o ? openMenu() : closeMenu())} position="bottom-start" shadow="md" width={200}>
              <Menu.Target>
                <Burger opened={menuOpen} size="sm" aria-label="Menú" />
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Label>
                  <Group gap={6}><IconBrain size={14} /> Virtual Brain</Group>
                </Menu.Label>
                {PAGES.map(({ path, label, icon: Icon }) => (
                  <Menu.Item key={path} leftSection={<Icon size={16} />} onClick={() => navigate(path)}
                    color={path === current.path ? "teal" : undefined} fw={path === current.path ? 700 : undefined}>
                    {label}
                  </Menu.Item>
                ))}
              </Menu.Dropdown>
            </Menu>
            <current.icon size={20} />
            <Text fw={700}>{current.label}</Text>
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
          <Route path="*" element={<Navigate to="/finanzas" replace />} />
        </Routes>
      </AppShell.Main>
    </AppShell>
  );
}
