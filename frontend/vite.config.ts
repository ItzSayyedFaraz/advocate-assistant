/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The browser talks only to the Vite origin; /api is proxied to Django so that
// session + CSRF cookies are same-origin (no CORS needed).
const apiTarget = process.env.VITE_API_PROXY_TARGET ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Pre-bundle the editor so the dev server never re-optimises (and reloads) on first use.
  optimizeDeps: {
    include: [
      "@tiptap/react", "@tiptap/pm/state", "@tiptap/starter-kit", "@tiptap/extension-table", "@tiptap/extension-text-align",
      "@fullcalendar/react", "@fullcalendar/daygrid", "@fullcalendar/list",
    ],
  },
  server: {
    host: true,
    port: 5173,
    proxy: { "/api": { target: apiTarget, changeOrigin: false } },
    // Compile the entry and home page when the server starts, so the first visit is not slow
    // (the first e2e test used to time out on a cold start).
    warmup: { clientFiles: ["./src/main.tsx", "./src/App.tsx", "./src/router.tsx", "./src/pages/HomePage.tsx"] },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    css: false,
  },
});
