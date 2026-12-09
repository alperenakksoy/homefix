import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// In dev, requests to /api/* are forwarded to the backend, so the browser sees
// ONE origin and we avoid CORS headaches.
//   API_TARGET=n8n (default)  /api/diagnose -> http://localhost:5678/webhook/diagnose
//   API_TARGET=fastapi        /api/diagnose -> http://localhost:8000/diagnose
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const fastapi = env.API_TARGET === "fastapi";
  return {
    plugins: [react()],
    server: {
      // Sharing with teammates through a temporary Cloudflare Tunnel
      // (cloudflared tunnel --url http://localhost:5173): allow its hostname.
      allowedHosts: [".trycloudflare.com"],
      proxy: {
        // Categories + manuals (list/upload) live in the Python API, not n8n.
        // RAG stages + index stats (the "How it works" page calls them one by one)
        "/rag": { target: "http://localhost:8000" },
        "/api/categories": { target: "http://localhost:8000", rewrite: (p) => p.replace(/^\/api/, "") },
        "/api/manuals": { target: "http://localhost:8000", rewrite: (p) => p.replace(/^\/api/, "") },
        "/api/history": { target: "http://localhost:8000", rewrite: (p) => p.replace(/^\/api/, "") },
        "/api/memory": { target: "http://localhost:8000", rewrite: (p) => p.replace(/^\/api/, "") },
        "/api": {
          target: fastapi ? "http://localhost:8000" : "http://localhost:5678",
          rewrite: (p) => p.replace(/^\/api/, fastapi ? "" : "/webhook"),
        },
        // Manual page images are served by the retrieval API (src/homefix/api.py)
        "/pages": { target: "http://localhost:8000" },
      },
    },
  };
});
