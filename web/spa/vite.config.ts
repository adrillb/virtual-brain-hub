import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// En desarrollo, /api y /auth van al web-svc local (./scripts/dev.sh web, puerto 8080).
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8080",
      "/auth": "http://127.0.0.1:8080",
    },
  },
});
