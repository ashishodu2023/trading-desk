import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  // Vercel sets VERCEL=1. Fail the build early instead of shipping a desk that
  // calls relative /api and parses index.html as JSON.
  if (process.env.VERCEL === "1" && !String(process.env.VITE_API_BASE ?? "").trim()) {
    throw new Error(
      "VITE_API_BASE must be set for Vercel builds. " +
        "Vercel → Project → Settings → Environment Variables → VITE_API_BASE = " +
        "https://YOUR-SERVICE.up.railway.app (no trailing slash). Then Redeploy.",
    );
  }

  if (mode === "production") {
    const base = String(process.env.VITE_API_BASE ?? "").trim();
    if (base && !/^https?:\/\//i.test(base)) {
      throw new Error(
        `VITE_API_BASE must be an absolute http(s) URL (got ${JSON.stringify(base)}). ` +
          "Do not use a relative path; the Vercel host has no /api backend.",
      );
    }
  }

  return {
    plugins: [react()],
    server: {
      host: "127.0.0.1",
      port: 5173,
      proxy: {
        "/api": "http://127.0.0.1:8000",
      },
    },
  };
});
