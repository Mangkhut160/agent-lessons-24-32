import { fileURLToPath } from 'node:url';

import { defineConfig, devices } from '@playwright/test';

const webRoot = fileURLToPath(new URL('.', import.meta.url));
const repoRoot = fileURLToPath(new URL('../..', import.meta.url));
const apiBaseURL = 'http://127.0.0.1:8012';
const webBaseURL = 'http://127.0.0.1:5175';

export default defineConfig({
  testDir: './e2e',
  outputDir: fileURLToPath(
    new URL('../../harness/evidence/M0-07/playwright-test-results', import.meta.url),
  ),
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: [['list']],
  timeout: 120_000,
  expect: {
    timeout: 15_000,
  },
  use: {
    baseURL: webBaseURL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  webServer: [
    {
      // 避开本机演示服务，并使用 runtime/var/e2e 独立数据库和存储。
      command: 'make e2e-api API_PORT=8012',
      cwd: repoRoot,
      url: `${apiBaseURL}/healthz`,
      timeout: 120_000,
      reuseExistingServer: false,
      stdout: 'pipe',
      stderr: 'pipe',
      env: {
        ...process.env,
        GENERATION_MODE: 'mock',
        MOCK_JOB_DELAY_MS: '150',
        JOB_AUTO_RETRY: 'false',
      },
    },
    {
      // Vite 代理目标由测试配置显式注入，确保浏览器请求落到本次 E2E 后端。
      command:
        'npm run dev -- --host 127.0.0.1 --port 5175 --strictPort',
      cwd: webRoot,
      url: `${webBaseURL}/projects`,
      timeout: 120_000,
      reuseExistingServer: false,
      stdout: 'pipe',
      stderr: 'pipe',
      env: {
        ...process.env,
        VITE_API_TARGET: apiBaseURL,
      },
    },
  ],
});
