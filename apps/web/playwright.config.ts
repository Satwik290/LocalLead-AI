import { defineConfig, devices } from "@playwright/test";

const python =
  process.env.PYTHON ?? (process.platform === "win32" ? ".venv\\Scripts\\python.exe" : "python");

export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 20_000 },
  use: { baseURL: "http://localhost:3100", ...devices["Desktop Chrome"] },
  webServer: [
    {
      command: `${python} -m tests.e2e_server`,
      cwd: "../api",
      url: "http://127.0.0.1:8001/api/v1/health",
      reuseExistingServer: false,
    },
    {
      command: "npx next dev --port 3100",
      url: "http://localhost:3100/login",
      env: { API_URL: "http://127.0.0.1:8001" },
      reuseExistingServer: false,
      timeout: 180_000,
    },
  ],
});
