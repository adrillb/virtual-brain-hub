import { ActionIcon, AppShell, Center, Drawer, Group, Loader, NavLink, Stack, Text, Tooltip, UnstyledButton } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { IconArchive, IconBrain, IconChartDonut, IconHome, IconSettings, IconLayoutSidebar, IconLayoutSidebarLeftCollapse, IconChecklist, IconListCheck, IconLogout, IconMessageChatbot, IconServer, IconWallet } from "@tabler/icons-react";
import MeisterIcon from "./MeisterIcon";
import MoneyRingIcon from "./MoneyRingIcon";
import { lazy, Suspense, useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { type SectionKey, sectionColor, sectionVar, useAppearance } from "./appearance";
import { api, ApiError, isDemo, setUnauthorizedHandler } from "./api";
import { DEMO_STRIP_H, DemoNotice, leaveDemo, switchLocal } from "./demo";
import { inform } from "./dialogs";
import { useSwipe } from "./useSwipe";
import LoginPage from "./pages/Login";
import SystemPage from "./pages/System";
import TasksPage from "./pages/Tasks";

// Las gráficas (recharts) solo se descargan al abrir la pantalla del bot.
const ArchivePage = lazy(() => import("./pages/Archive"));
const BotPage = lazy(() => import("./pages/Bot"));
const FinancesPage = lazy(() => import("./pages/Finances"));
const HomePage = lazy(() => import("./pages/Home"));
const SettingsPage = lazy(() => import("./pages/Settings"));
const TodosPage = lazy(() => import("./pages/Todos"));
// Prototipo de la app de gastos: pantalla completa, sin la cabecera del panel.
const MoneyApp = lazy(() => import("./money/MoneyApp"));

const AUTH_FLAG = "vbh-authed";

// Orden del menú; la primera es la de inicio.
// Cada sección con su color, según el estilo elegido en Ajustes (appearance.tsx).
const PAGES: { path: string; label: string; icon: typeof IconHome; section: SectionKey | null; menu: boolean }[] = [
  { path: "/inicio", label: "Inicio", icon: IconHome, section: "inicio", menu: true },
  { path: "/todos", label: "ToDos", icon: IconListCheck, section: "todos", menu: true },
  { path: "/dinero", label: "Gastos", icon: IconChartDonut, section: "gastos", menu: true },
  { path: "/finanzas", label: "Finanzas", icon: IconWallet, section: "finanzas", menu: true },
  { path: "/tareas", label: "Meister", icon: IconChecklist, section: "tareas", menu: true },
  { path: "/archivo", label: "Archivo", icon: IconArchive, section: "archivo", menu: true },
  { path: "/bot", label: "Bot", icon: IconMessageChatbot, section: "bot", menu: true },
  { path: "/sistema", label: "Sistema", icon: IconServer, section: "sistema", menu: true },
  { path: "/ajustes", label: "Ajustes", icon: IconSettings, section: null, menu: false },
];

export default function App() {
  const [authed, setAuthed] = useState<boolean | null>(null);
  const navigate = useNavigate();
  const [menuOpen, { open: openMenu, close: closeMenu }] = useDisclosure(false);
  const location = useLocation();
  // Deslizar a la derecha abre el menú, salvo donde la página ya usa el gesto (pestañas de ToDos y Ajustes).
  const swipe = useSwipe((direction) => {
    if (direction !== "right") return false;
    openMenu();
    return true;
  });
  const { refresh: refreshAppearance, appearance } = useAppearance();

  useEffect(() => {
    const remember = (value: boolean) => {
      localStorage.setItem(AUTH_FLAG, value ? "1" : "0");
      setAuthed(value);
    };
    setUnauthorizedHandler(() => remember(false));
    api
      .get<{ authenticated: boolean; demo?: boolean }>("/auth/me")
      .then((r) => {
        // Lo guardado en el dispositivo es del otro modo (la demostración ha caducado, por ejemplo): se limpia y se empieza de nuevo.
        if (!!r.demo !== isDemo) {
          switchLocal(!!r.demo);
          window.location.replace("/inicio");
        } else remember(r.authenticated);
      })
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
          refreshAppearance(); // los colores guardados en la Pi
        }}
      />
    );

  const logout = async () => {
    if (isDemo) {
      leaveDemo().catch(() => inform({ title: "No se ha podido salir", text: "Sin conexión con la Pi. Prueba otra vez." }));
      return;
    }
    await api.post("/auth/logout").catch(() => {});
    localStorage.setItem(AUTH_FLAG, "0");
    setAuthed(false);
  };

  if (location.pathname.startsWith("/dinero")) {
    return (
      <Suspense fallback={<Center h="100vh"><Loader /></Center>}>
        <MoneyApp />
        {isDemo && <DemoNotice onLeave={logout} inMoney />}
      </Suspense>
    );
  }

  const current = PAGES.find((p) => location.pathname.startsWith(p.path)) ?? PAGES[0];
  // Menú: Inicio y luego las secciones en el orden de Ajustes > Web, sin las ocultas.
  const { layout } = appearance;
  const menuPages = [PAGES[0], ...layout.order.filter((k) => !layout.hidden_menu.includes(k))
    .map((k) => PAGES.find((p) => p.section === k)).filter((p): p is (typeof PAGES)[number] => !!p)];

  return (
    <AppShell header={{ height: isDemo ? 56 + DEMO_STRIP_H : 56 }} padding="md">
      {/* Menú lateral: ocupa todo el alto y sale desde la izquierda. */}
      <Drawer opened={menuOpen} onClose={closeMenu} position="left" size="min(82vw, 320px)" padding={0}
        withCloseButton={false} overlayProps={{ backgroundOpacity: 0.45, blur: 2 }}
        transitionProps={{ transition: "slide-right", duration: 220, timingFunction: "cubic-bezier(0.2, 0.8, 0.2, 1)" }}
        styles={{ body: { height: "100%", padding: 0 }, content: { display: "flex", flexDirection: "column" } }}>
        <Stack gap={0} h="100%">
          <Group justify="space-between" px="lg" py="md" style={{ borderBottom: "1px solid var(--mantine-color-default-border)" }}>
            <UnstyledButton aria-label="Ir al inicio" onClick={() => {
              navigate("/inicio");
              closeMenu();
            }}>
              <Group gap="sm">
                <IconBrain size={26} />
                <Text fw={800} fz="xl">Virtual Brain</Text>
              </Group>
            </UnstyledButton>
            <ActionIcon variant="subtle" color="gray" size="lg" onClick={closeMenu} aria-label="Cerrar menú">
              <IconLayoutSidebarLeftCollapse size={22} stroke={1.6} />
            </ActionIcon>
          </Group>
          <Stack gap={6} p="sm" style={{ flex: 1 }}>
            {menuPages.map(({ path, label, icon: Icon, section }) => (
              <NavLink key={path} label={label} active={path === current.path} variant="light"
                color={section ? sectionColor(section) : "gray"}
                leftSection={section === "gastos" ? <MoneyRingIcon size={26} />
                  : section === "tareas" ? <MeisterIcon size={26} />
                  : <Icon size={26} stroke={1.7} color={section ? sectionVar(section) : undefined} />}
                onClick={() => {
                  navigate(path);
                  closeMenu();
                }}
                styles={{ root: { borderRadius: 12, padding: "16px 18px" }, label: { fontSize: 19, fontWeight: 600 } }} />
            ))}
          </Stack>
          <Stack gap={6} p="sm" style={{ borderTop: "1px solid var(--mantine-color-default-border)" }}>
            {layout.hidden_menu.includes("gastos") && (
              <NavLink label="App de gastos" leftSection={<MoneyRingIcon size={22} />}
                onClick={() => navigate("/dinero")}
                styles={{ root: { borderRadius: 12, padding: "12px 18px" }, label: { fontSize: 16 } }} />
            )}
            <NavLink label="Ajustes" leftSection={<IconSettings size={22} stroke={1.6} />}
              active={location.pathname.startsWith("/ajustes")} variant="light" color="gray"
              onClick={() => {
                navigate("/ajustes");
                closeMenu();
              }}
              styles={{ root: { borderRadius: 12, padding: "12px 18px" }, label: { fontSize: 16 } }} />
            <NavLink label="Cerrar sesión" leftSection={<IconLogout size={22} stroke={1.6} />} c="dimmed"
              onClick={() => {
                closeMenu();
                logout();
              }}
              styles={{ root: { borderRadius: 12, padding: "12px 18px" }, label: { fontSize: 16 } }} />
          </Stack>
        </Stack>
      </Drawer>
      <AppShell.Header px="md" pt={isDemo ? DEMO_STRIP_H : undefined}>
        {/* Tres columnas: los lados iguales, para que el título quede en el centro exacto. */}
        <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) auto minmax(0, 1fr)", alignItems: "center", height: "100%" }}>
          <Group gap={4} wrap="nowrap">
            <ActionIcon variant="subtle" color="gray" size="lg" onClick={openMenu} aria-label="Abrir menú">
              <IconLayoutSidebar size={22} stroke={1.6} />
            </ActionIcon>
            <ActionIcon variant="subtle" color="accent" size="lg" onClick={() => navigate("/inicio")} aria-label="Ir al inicio">
              <IconBrain size={26} stroke={1.7} />
            </ActionIcon>
          </Group>
          <UnstyledButton onClick={() => navigate("/inicio")} aria-label={`${current.label}: ir al inicio`} style={{ minWidth: 0 }}>
            <Group gap={6} wrap="nowrap">
              {current.section === "tareas" ? <MeisterIcon size={20} />
                : <current.icon size={20} style={{ flex: "none" }} color={current.section ? sectionVar(current.section) : undefined} />}
              <Text fw={700} fz="lg" truncate>{current.label}</Text>
            </Group>
          </UnstyledButton>
          <Group gap={4} justify="flex-end" wrap="nowrap">
          <Tooltip label="Gastos">
            <ActionIcon variant="subtle" color="teal" onClick={() => navigate("/dinero")} aria-label="Gastos">
              <MoneyRingIcon size={19} />
            </ActionIcon>
          </Tooltip>
          <Tooltip label="Cerrar sesión">
            <ActionIcon variant="subtle" color="gray" onClick={logout} aria-label="Cerrar sesión">
              <IconLogout size={18} />
            </ActionIcon>
          </Tooltip>
          </Group>
        </div>
      </AppShell.Header>
      {isDemo && <DemoNotice onLeave={logout} />}
      <AppShell.Main maw={1100} mx="auto" pb={isDemo ? 80 : undefined} {...swipe}>
        <Routes>
          <Route
            path="/inicio"
            element={
              <Suspense fallback={<Center p="xl"><Loader /></Center>}>
                <HomePage />
              </Suspense>
            }
          />
          <Route path="/sistema" element={<SystemPage />} />
          <Route
            path="/ajustes/*"
            element={
              <Suspense fallback={<Center p="xl"><Loader /></Center>}>
                <SettingsPage />
              </Suspense>
            }
          />
          <Route path="/tareas" element={<TasksPage />} />
          <Route
            path="/todos"
            element={
              <Suspense fallback={<Center p="xl"><Loader /></Center>}>
                <TodosPage />
              </Suspense>
            }
          />
          <Route
            path="/archivo/*"
            element={
              <Suspense fallback={<Center p="xl"><Loader /></Center>}>
                <ArchivePage />
              </Suspense>
            }
          />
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
          <Route path="*" element={<Navigate to={PAGES[0].path} replace />} />
        </Routes>
      </AppShell.Main>
    </AppShell>
  );
}
