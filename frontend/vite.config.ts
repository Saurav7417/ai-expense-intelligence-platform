/// <reference types="vitest" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In dev, /api is proxied to FastAPI so the browser sees one origin (no CORS setup needed).
// Use 127.0.0.1 rather than localhost: localhost can resolve to IPv6 while uvicorn listens on IPv4.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8000" } },
  test: { environment: "jsdom", setupFiles: ["./src/test/setup.ts"], css: false },
});
