import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

/**
 * Preview-only fallback when VITE_API_BASE is unset.
 * Keeps PR preview CI green and prevents promote-to-Production from shipping
 * an empty API base (Vite inlines at build time; promotion does not rebuild).
 * Override with STAMPFILL_PREVIEW_API_BASE if the Railway host changes.
 */
const PREVIEW_API_FALLBACK = normalizeApiBase(
  process.env.STAMPFILL_PREVIEW_API_BASE ??
    "https://trading-desk-production-0f09c29b.up.railway.app",
);

/** Keep in sync with apps/frontend/src/api.ts normalizeApiBase. */
function normalizeApiBase(raw: string): string {
  let value = String(raw ?? "").trim();
  if (!value) return "";
  if (
    (value.startsWith('"') && value.endsWith('"')) ||
    (value.startsWith("'") && value.endsWith("'"))
  ) {
    value = value.slice(1, -1).trim();
  }
  value = value.replace(/\/+$/, "");
  if (!value) return "";
  if (!/^https?:\/\//i.test(value)) {
    value = `https://${value.replace(/^\/+/, "")}`;
  }
  value = value.replace(/\/api(?:\/.*)?$/i, "");
  return value.replace(/\/+$/, "");
}

function stampfillApiBasePlugin(): Plugin {
  return {
    name: "stampfill-normalize-vite-api-base",
    config() {
      const raw = process.env.VITE_API_BASE;
      if (raw == null || !String(raw).trim()) return;
      const normalized = normalizeApiBase(raw);
      if (normalized !== String(raw).trim().replace(/\/+$/, "")) {
        console.warn(
          `[stampfill] Normalized VITE_API_BASE ${JSON.stringify(raw)} → ${JSON.stringify(normalized)}`,
        );
      }
      process.env.VITE_API_BASE = normalized;
    },
  };
}

export default defineConfig(({ mode }) => {
  const onVercel = process.env.VERCEL === "1";
  const vercelEnv = process.env.VERCEL_ENV ?? "";
  const hasApiBase = Boolean(String(process.env.VITE_API_BASE ?? "").trim());

  // Production must set VITE_API_BASE explicitly (no silent fallback).
  if (onVercel && vercelEnv === "production" && !hasApiBase) {
    throw new Error(
      "VITE_API_BASE must be set for Vercel Production builds. " +
        "Vercel → Project → Settings → Environment Variables → VITE_API_BASE = " +
        "https://YOUR-SERVICE.up.railway.app (include https://, no trailing slash). Then Redeploy.",
    );
  }

  // Preview may omit the env (PR CI). Bake a real Railway origin so a later
  // "Promote to Production" cannot publish an empty-base artifact.
  if (onVercel && vercelEnv === "preview" && !hasApiBase) {
    process.env.VITE_API_BASE = PREVIEW_API_FALLBACK;
    console.warn(
      `[stampfill] VITE_API_BASE unset on Preview — using fallback ${PREVIEW_API_FALLBACK}. ` +
        "Set Preview env VITE_API_BASE (or STAMPFILL_PREVIEW_API_BASE) to override.",
    );
  }

  if (mode === "production") {
    const normalized = normalizeApiBase(String(process.env.VITE_API_BASE ?? ""));
    if (normalized) {
      process.env.VITE_API_BASE = normalized;
      try {
        // eslint-disable-next-line no-new
        new URL(normalized);
      } catch {
        throw new Error(
          `VITE_API_BASE must be an absolute http(s) URL (got ${JSON.stringify(process.env.VITE_API_BASE)}).`,
        );
      }
      if (!/^https?:\/\//i.test(normalized)) {
        throw new Error(
          `VITE_API_BASE must include https:// (got ${JSON.stringify(process.env.VITE_API_BASE)}). ` +
            "A host-only value is treated as a relative path on Vercel and returns index.html.",
        );
      }
    }
  }

  return {
    plugins: [stampfillApiBasePlugin(), react()],
    server: {
      host: "127.0.0.1",
      port: 5173,
      proxy: {
        "/api": "http://127.0.0.1:8000",
      },
    },
  };
});
