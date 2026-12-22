import "@mantine/core/styles.css";
import "@mantine/charts/styles.css";
import "./app.css";

import { MantineProvider } from "@mantine/core";
import { StrictMode, useMemo } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { Dialogs } from "./dialogs";
import { type Appearance, AppearanceProvider, buildCssResolver, buildTheme } from "./appearance";

function Themed({ appearance }: { appearance: Appearance }) {
  const theme = useMemo(() => buildTheme(appearance), [appearance]);
  const resolver = useMemo(() => buildCssResolver(appearance), [appearance]);
  return (
    <MantineProvider theme={theme} cssVariablesResolver={resolver} defaultColorScheme="auto"
      forceColorScheme={appearance.layout.mode === "auto" ? undefined : appearance.layout.mode}>
      <App />
      <Dialogs />
    </MantineProvider>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <AppearanceProvider>{(appearance) => <Themed appearance={appearance} />}</AppearanceProvider>
    </BrowserRouter>
  </StrictMode>,
);

// Instalable como app en el móvil (PWA). Solo en producción: en desarrollo molestaría con cachés.
if (import.meta.env.PROD && "serviceWorker" in navigator) {
  window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
}
