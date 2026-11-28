import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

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
  // Fail Production deploys without an API origin. Preview may omit the env
  // (PR #5 preview CI failed for that reason); runtime still surfaces a banner.
  const onVercelProduction =
    process.env.VERCEL === "1" && process.env.VERCEL_ENV === "production";
  if (onVercelProduction && !String(process.env.VITE_API_BASE ?? "").trim()) {
    throw new Error(
      "VITE_API_BASE must be set for Vercel Production builds. " +
        "Vercel → Project → Settings → Environment Variables → VITE_API_BASE = " +
        "https://YOUR-SERVICE.up.railway.app (include https://, no trailing slash). Then Redeploy. " +
        "Also enable the same value for Preview if you want PR previews to call Railway.",
    );
  }
  if (
    process.env.VERCEL === "1" &&
    process.env.VERCEL_ENV === "preview" &&
    !String(process.env.VITE_API_BASE ?? "").trim()
  ) {
    console.warn(
      "[stampfill] VITE_API_BASE unset on Preview — desk will show an API-base banner until Preview env is set.",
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
