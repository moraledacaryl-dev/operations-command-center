import { defineConfig, devices } from '@playwright/test';
import path from 'node:path';

const port = 3311;
const baseURL = `http://127.0.0.1:${port}`;

// Role navigation is verified against the normal production web surface, not
// a training-only build. Existing training regressions remain unchanged.
export default defineConfig({
  testDir: '.',
  testMatch: '**/role-dashboard.production.ts',
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: 'line',
  outputDir: '../test-results/role-dashboard-production',
  use: { baseURL, trace: 'retain-on-failure', screenshot: 'only-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], channel: process.env.PLAYWRIGHT_USE_SYSTEM_CHROME === 'true' ? 'chrome' : undefined } }],
  webServer: {
    cwd: path.resolve(__dirname, '..'),
    command: `NEXT_PUBLIC_TRAINING_MODE=false NEXT_PUBLIC_STAFF_PAYROLL_APP_URL=https://staff.hiddenoasis.app NEXT_PUBLIC_POS_APP_URL=https://pos.hiddenoasis.app NEXT_PUBLIC_ACCOUNTING_APP_URL=https://accounting.hiddenoasis.app NEXT_PUBLIC_RECEPTION_BEDS24_LINK_ENABLED=true NEXT_PUBLIC_RECEPTION_POS_LINK_ENABLED=true NEXT_PUBLIC_RECEPTION_STAFF_LINK_ENABLED=true NEXT_PUBLIC_RECEPTION_ACCOUNTING_LINK_ENABLED=true NEXT_PUBLIC_RECEPTION_ACCOUNTING_URL=https://accounting.hiddenoasis.app npm run build && PORT=${port} HOSTNAME=127.0.0.1 node .next/standalone/server.js`,
    url: baseURL,
    reuseExistingServer: false,
    timeout: 180_000,
  },
});
