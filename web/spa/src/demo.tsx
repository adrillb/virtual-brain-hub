// Demostración: la web entera con datos inventados. Entrar y salir de ella, y los dos avisos que lo recuerdan: franja y etiqueta.

import { UnstyledButton } from "@mantine/core";
import { IconEye } from "@tabler/icons-react";
import { api, DEMO_FLAG } from "./api";
import { ask } from "./dialogs";
import { unsentCount } from "./money/store";

const KEPT = "vbh-demo-kept";
// Preferencias y el ToDo a medio escribir: se apartan al entrar y vuelven al salir. Lo demás se descarga de nuevo.
const KEEP = ["vbh-money-period", "vbh-money-list", "vbh-emoji-recent", "vbh-todo-draft", "vbh-todos-folded"];

// Cambia lo guardado en este dispositivo de un modo al otro, sin que se mezcle nada.
export function switchLocal(demo: boolean) {
  const kept = demo
    ? JSON.stringify(Object.fromEntries(KEEP.map((k) => [k, localStorage.getItem(k)]).filter(([, v]) => v !== null)))
    : localStorage.getItem(KEPT);
  localStorage.setItem(DEMO_FLAG, demo ? "1" : "0"); // lo primero: las otras pestañas dejan de guardar
  for (const key of Object.keys(localStorage)) {
    if (key.startsWith("vbh-") && key !== DEMO_FLAG) localStorage.removeItem(key);
  }
  localStorage.setItem("vbh-money-migrated", "1"); // no hay nada del prototipo que subir
  if (demo) localStorage.setItem(KEPT, kept!);
  else for (const [key, value] of Object.entries<string>(JSON.parse(kept ?? "{}"))) localStorage.setItem(key, value);
}

export async function enterDemo() {
  const n = unsentCount();
  if (n) throw new Error(`Hay ${n === 1 ? "un cambio" : `${n} cambios`} de Gastos sin enviar a la Pi. Abre Gastos con conexión y vuelve a probar.`);
  await api.post("/auth/demo");
  switchLocal(true);
  location.replace("/inicio");
}

export async function leaveDemo() {
  await api.post("/auth/logout");
  switchLocal(false);
  location.replace("/inicio");
}

// Alto de la franja; el mismo que --vbh-demo-h en app.css.
export const DEMO_STRIP_H = 28;

// Franja arriba y etiqueta abajo, en todas las pantallas. Tocarlas explica qué es; «Salir» pregunta antes, para no salir
// sin querer. `inMoney`: en la app de gastos las esquinas de abajo son botones, así que la etiqueta va en la cabecera, abreviada.
export function DemoNotice({ onLeave, inMoney }: { onLeave: () => void; inMoney?: boolean }) {
  const explain = async () => {
    const leave = await ask({
      title: "Estás en la demostración",
      text: "Todo lo que ves es inventado. Puedes añadir, cambiar y borrar: no se envía nada y, al volver a entrar, todo está como al principio. Para salir hace falta la contraseña.",
      confirm: "Salir",
      cancel: "Seguir aquí",
    });
    if (leave) onLeave();
  };
  const leave = async () => {
    const sure = await ask({
      title: "¿Salir de la demostración?",
      text: "Para volver a tus datos tendrás que poner la contraseña.",
      confirm: "Salir",
      cancel: "Seguir aquí",
    });
    if (sure) onLeave();
  };
  return (
    <>
      <div className="vbh-demo">
        <UnstyledButton className="vbh-demo-info" onClick={explain} aria-label="Demo, Mock Data: qué es">
          <IconEye size={15} stroke={1.8} /> Demo · Mock Data
        </UnstyledButton>
        <UnstyledButton className="vbh-demo-leave" onClick={leave} aria-label="Salir de la demostración">Salir</UnstyledButton>
      </div>
      <UnstyledButton className={`vbh-demo-tag ${inMoney ? "in-money" : ""}`} onClick={explain} aria-label="Demostración: qué es">
        <IconEye size={inMoney ? 15 : 21} stroke={1.8} /> {inMoney ? "Demo" : "Demostración"}
      </UnstyledButton>
    </>
  );
}
