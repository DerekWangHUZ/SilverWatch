import { defineConfig } from '@playwright/test'

const api = process.env.SW_API_E2E === '1'
const edge = process.env.SW_BROWSER_CHANNEL
const port = api ? 4174 : 4173
const baseURL = 'http://127.0.0.1:' + port

export default defineConfig({
  testDir: 'tests/e2e',
  testMatch: api ? '**/api.spec.ts' : '**/mock.spec.ts',
  timeout: 60000,
  workers: 1,
  use: {
    baseURL, channel: edge, viewport: { width: 1440, height: 950 },
    launchOptions: { args: ['--enable-webgl', '--enable-unsafe-swiftshader'] },
    trace: api ? 'off' : 'retain-on-failure',
  },
  webServer: {
    command: 'node node_modules/vite/bin/vite.js --mode ' + (api ? 'development' : 'mock') + ' --port ' + port + ' --strictPort',
    url: baseURL, reuseExistingServer: false,
  },
})
