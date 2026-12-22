# Recuperación

Qué hacer si algo se rompe. Las copias de seguridad las hace `backups-svc` (ver ROADMAP, «Copias de
seguridad»): cifradas con `age`, en la Pi (`~/vbh-backups`) y en el canal privado de Telegram.

Necesitas la **clave privada de las copias** (la línea `AGE-SECRET-KEY-…` de tu gestor de contraseñas).
Sin ella las copias no se pueden abrir. Nunca la copies a la Pi: todo se descifra en el PC.

Qué claves usa el proyecto, dónde están y cómo se renueva cada una: `./scripts/keys.py` (no enseña valores).
Con `./scripts/keys.py copy` se copian todas, agrupadas, para el gestor de contraseñas.

## Ver qué hay en una copia (sin tocar nada)

```bash
./scripts/restore.sh vbh-backup-AAAA-MM-DD_HHMM.tar.gz.age --to-dir /tmp/copia
```

Pide la clave sin mostrarla, comprueba que ningún fichero está dañado y lo deja en `/tmp/copia`
(`db/`, `settings/`, `secrets/`, `logs/journal.txt` y `manifest.json` con la fecha y los recuentos).
Bórralo al terminar: lleva tus finanzas y tus secretos.

## Restaurar una parte o todo (la Pi funciona)

Descarga la copia del canal de Telegram o tráela de la Pi:

```bash
scp usuario@pi:vbh-backups/vbh-backup-AAAA-MM-DD_HHMM.tar.gz.age .
```

```bash
./scripts/restore.sh vbh-backup-AAAA-MM-DD_HHMM.tar.gz.age usuario@pi --only finances
```

Partes: `finances`, `todos`, `bot`, `settings`, `secrets` (repetible; sin `--only`, todas). Enseña qué va
a cambiar y pide confirmación; luego para solo los servicios afectados, aparta lo que había en
`~/vbh-restore-<fecha>/antes` (no borra nada), pone lo de la copia y los arranca. Pide la contraseña
de `sudo` de la Pi.

Si te arrepientes, lo anterior sigue en `~/vbh-restore-<fecha>/antes`, con las mismas rutas.

## Con la imagen de la SD (lo más rápido si muere la tarjeta)

La imagen se pide en la web (Ajustes > Copias de seguridad > Crear imagen). La última está en
la carpeta de OneDrive y la anterior en la del PC que elegiste (`~/.config/vbh/sd-image.conf`). Está cifrada
con la misma clave que las copias. En otro PC, descárgala de OneDrive y pásasela al comando del paso 1.

Para revisar que una imagen está bien sin grabarla: `./scripts/sd-image.sh check` (borra lo descifrado al acabar).

1. **Descifrarla** en el PC. Pide la clave y deja un `.img` en Descargas (necesita unos 10 GB libres):
   ```bash
   ./scripts/sd-image.sh open
   ```
2. **Grabarla** en una SD nueva (32 GB o más) con Raspberry Pi Imager: «Usar personalizado» y ese fichero.
   Si pregunta por personalizar ajustes, que no. Ponla en la Pi y enciéndela.
3. **Usar toda la tarjeta** (la imagen solo ocupa lo que había usado). En la Pi:
   ```bash
   sudo raspi-config --expand-rootfs && sudo reboot
   ```
4. **Poner al día el código**, desde el PC:
   ```bash
   ./scripts/push-config.sh usuario@pi --deploy && ./scripts/deploy-web.sh usuario@pi
   ```
5. **Restaurar los datos** con la última copia del canal de Telegram. Hazlo siempre: la imagen se copia con
   todo en marcha y sus bases de datos pueden no ser exactas.
   ```bash
   ./scripts/restore.sh vbh-backup-AAAA-MM-DD_HHMM.tar.gz.age usuario@pi
   ```
6. **Borrar el `.img`** de Descargas: va sin cifrar. Si la web https no responde, `sudo tailscale up` en la Pi.

## Sin imagen: rehacer la Pi desde cero

1. **Sistema.** Con Raspberry Pi Imager, Raspberry Pi OS Lite (64 bits) en una SD nueva. En las
   opciones: el mismo usuario, SSH con tu clave pública y la Wi-Fi. Arranca la Pi.
2. **Paquetes.**
   ```bash
   sudo apt update && sudo apt install -y git python3-venv rsync
   ```
3. **Tailscale** (para entrar desde fuera y la URL https):
   ```bash
   curl -fsSL https://tailscale.com/install.sh | sh && sudo tailscale up
   ```
   Después, en la Pi: `sudo tailscale serve --bg 80` para volver a publicar la web en https.
4. **Repo, configuración y servicios**, desde el PC (clona el repo en la Pi, copia los `.env` y despliega):
   ```bash
   ./scripts/push-config.sh usuario@pi --deploy
   ```
   Si el PC también se ha perdido, los `.env`, `users.json` y `prompt_rules.txt` están en la copia
   (`secrets/`): descifra con `--to-dir` en otro equipo con el repo clonado y ponlos en su sitio antes.
5. **Datos.** Descarga la última copia del canal de Telegram y restaura todo:
   ```bash
   ./scripts/restore.sh vbh-backup-AAAA-MM-DD_HHMM.tar.gz.age usuario@pi
   ```
6. **Web.**
   ```bash
   ./scripts/deploy-web.sh usuario@pi
   ```
7. **Comprobar.** La web (Sistema: todo en marcha), un mensaje al bot y, en Ajustes > Sistema,
   «Copia ahora» para que la nueva Pi empiece a hacer copias.
