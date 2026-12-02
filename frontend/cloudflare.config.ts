import { bindings, defineConfig, defineWorker } from "cf/config";

export default defineConfig({
  accountId: "7563d627b81b506e49774274ad108b12",
  worker: defineWorker({
    name: "rovana",
    entrypoint: "vinext/server/fetch-handler",
    compatibilityDate: "2026-12-02",
    compatibilityFlags: ["nodejs_compat"],
    observability: {
      enabled: true,
      logs: { enabled: true },
      traces: { enabled: true },
    },
    assets: {
      htmlHandling: "none",
      notFoundHandling: "none",
      runWorkerFirst: ["/*", "!/_next/static/*", "!/*/_next/static/*"],
    },
    env: {
      ASSETS: bindings.assets(),
      NEXT_PUBLIC_API_URL: bindings.text(
        "https://rovana-api-production-691795a3.up.railway.app/api/v1"
      ),
      INTERNAL_API_ORIGIN: bindings.text(
        "https://rovana-api-production-691795a3.up.railway.app"
      ),
      ENABLE_HTTPS: bindings.text("true"),
    },
  }),
});
