import { defineConfig, devices } from '@playwright/test';

const pilot = process.env.OPERATIONS_APP_SWITCHER_BROWSER_TEST === 'true';
const port = 3310;
const buildFlags = pilot
  ? 'NEXT_PUBLIC_TRAINING_MODE=false NEXT_PUBLIC_OPERATIONS_APP_SWITCHER_ENABLED=true'
  : 'NEXT_PUBLIC_TRAINING_MODE=true';
const baseURL = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  // Stop after a handful of genuinely failing cases instead of letting dozens
  // of blocked-click retries exhaust the hosted runner. A green run still
  // executes the complete suite.
  maxFailures: process.env.CI ? 6 : 0,
  workers: 1,
  reporter: process.env.CI ? [['line'], ['html', { open: 'never' }]] : 'line',
  use: {
    baseURL,
    launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'], channel: process.env.PLAYWRIGHT_USE_SYSTEM_CHROME === 'true' ? 'chrome' : undefined } },
  ],
  webServer: {
    command: `${buildFlags} npm run build && PORT=${port} HOSTNAME=127.0.0.1 node .next/standalone/server.js`,
    url: baseURL,
    reuseExistingServer: false,
    timeout: 180_000,
  },
});
