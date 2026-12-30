/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/search": "http://localhost:8000",
      "/cards": "http://localhost:8000",
      "/decks": "http://localhost:8000",
      "/energy": "http://localhost:8000",
      "/sets": "http://localhost:8000",
      "/rarities": "http://localhost:8000",
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
  },
});
