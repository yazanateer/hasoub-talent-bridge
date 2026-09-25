/// <reference types="vitest/config" />
import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, type ProxyOptions } from "vite";

// Local development only: one public origin for the SPA, each /api/<domain>
// prefix routed to its service port with the prefix stripped, so
// /api/candidates/health/live -> http://localhost:8002/health/live.
// Production ingress is chosen by the infra-baseline spec.
function serviceProxy(prefix: string, port: number): ProxyOptions {
  return {
    target: `http://localhost:${port}`,
    changeOrigin: true,
    rewrite: (requestPath) => {
      const rest = requestPath.slice(prefix.length);
      return rest.startsWith("/") ? rest : `/${rest}`;
    },
  };
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(import.meta.dirname, "./src"),
    },
  },
  server: {
    proxy: {
      "/api/identity": serviceProxy("/api/identity", 8001),
      "/api/candidates": serviceProxy("/api/candidates", 8002),
      "/api/jobs": serviceProxy("/api/jobs", 8003),
      "/api/applications": serviceProxy("/api/applications", 8004),
      "/api/ai": serviceProxy("/api/ai", 8005),
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
});
