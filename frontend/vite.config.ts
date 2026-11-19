import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In dev, requests to /api/* are forwarded to the FastAPI backend (port 8000),
// so the browser sees ONE origin and we avoid CORS headaches.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": { target: "http://localhost:8000", rewrite: (p) => p.replace(/^\/api/, "") } } },
});
