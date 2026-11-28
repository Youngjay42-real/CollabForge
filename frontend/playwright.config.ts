import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests/browser",
  testMatch: process.env.POLLAR_ONBOARDING_E2E === "true"
    ? "pollar-onboarding.spec.ts"
    : process.env.UI_EFFECTS_E2E === "true"
      ? "experience.spec.ts"
      : process.env.LOCAL_WALLET_E2E === "true"
        ? "local-wallet.spec.ts"
        : "preview.spec.ts",
  timeout: 60000,
  workers: 1,
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL || "http://localhost:3000",
    ...(process.env.POLLAR_E2E_STORAGE_STATE
      ? { storageState: process.env.POLLAR_E2E_STORAGE_STATE }
      : {}),
    launchOptions: {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH,
    },
  },
  reporter: "list",
  outputDir: "../.tmp/browser-results",
});
