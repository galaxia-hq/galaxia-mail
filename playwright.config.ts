// Mail's browser tests, as an app's own repository runs them (galaxia/testing/README.md): a platform of an installed
// Galaxia, on its test home, with this folder installed as an app and no other (`serve --app .`), and Galaxia's
// Playwright helpers linked in at e2e/galaxia (`e2e_path --link`). GALAXIA_PYTHON: the Python Galaxia is installed in
// (default python3); GALAXIA_E2E_PORT: the platform's port. The mail is the sample mailbox (GALAXIA_MAIL_PROVIDER), and
// the app's own agent is held (GALAXIA_MAIL_AGENT): the tests answer its asks with its tools, as the agent would.
// Its ports, by default 27941 and the next, are below the ports a system hands out itself (Linux's 32768-60999, macOS's
// and Windows' 49152-65535): there a port the platform asks for its apps, or a connection's own, could take them first
// (CI, 2026-12-10: the second platform's 47942 in use, on Linux).
// A second platform, at the next port, runs Mail on Google with no account signed in, for its sign-in screen
// (setup.spec.ts, the "-setup" projects): nothing there reaches Google (the clients the tests use name made-up
// addresses). Its home and the folder it reads as the user's Downloads are made here, once, and named to the tests in
// MAIL_E2E_SETUP (<it>/home, <it>/downloads): the tests put client files and the shared sign-in's files there.
import { defineConfig, devices } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const PYTHON = process.env.GALAXIA_PYTHON || "python3";
const PORT = Number(process.env.GALAXIA_E2E_PORT || 27941);
process.env.GALAXIA_MAIL_PROVIDER = "sample"; // (its process's: never a real Google account)
process.env.GALAXIA_MAIL_AGENT = "hold";
delete process.env.GALAXIA_MAIL_GOOGLE_API;
if (!process.env.MAIL_E2E_SETUP) {                // (the runner's: its workers are given the same, in their environment)
  process.env.MAIL_E2E_SETUP = mkdtempSync(join(tmpdir(), "mail-e2e-"));
  mkdirSync(join(process.env.MAIL_E2E_SETUP, "downloads"));
}
process.env.GALAXIA_GOOGLE_DOWNLOADS = join(process.env.MAIL_E2E_SETUP, "downloads");   // (never the user's own)
execFileSync(PYTHON, ["-m", "galaxia.testing.e2e_path", "--link", "e2e/galaxia"]);

const USE = {
  baseURL: `http://127.0.0.1:${PORT}`,
  viewport: { width: 1400, height: 900 },
  locale: "en-US",
  timezoneId: "UTC",
  trace: "retain-on-failure" as const,
};

const SETUP = { ...USE, baseURL: `http://127.0.0.1:${PORT + 1}` };
const sample = { testIgnore: /setup\.spec\.ts/ };
const setup = { testMatch: /setup\.spec\.ts/ };

export default defineConfig({
  testDir: "e2e",
  workers: 1, // one platform, one home
  // on CI, an HTML report too (playwright-report/), uploaded with test-results/ (each failed test's trace) when a run
  // fails: .github/workflows/tests.yml
  reporter: process.env.CI ? [["dot"], ["html", { open: "never" }]] : "list",
  projects: [
    {
      name: "chromium",
      ...sample,
      use: { ...devices["Desktop Chrome"], ...USE, channel: process.env.PW_CHANNEL || undefined },
    },
    { name: "firefox", ...sample, use: { ...devices["Desktop Firefox"], ...USE } },
    { name: "webkit", ...sample, use: { ...devices["Desktop Safari"], ...USE } },
    {
      name: "chromium-setup",
      ...setup,
      use: { ...devices["Desktop Chrome"], ...SETUP, channel: process.env.PW_CHANNEL || undefined },
    },
    { name: "firefox-setup", ...setup, use: { ...devices["Desktop Firefox"], ...SETUP } },
    { name: "webkit-setup", ...setup, use: { ...devices["Desktop Safari"], ...SETUP } },
  ],
  webServer: [
    {
      command: `${PYTHON} -m galaxia.testing.serve --app . --port ${PORT}`,
      url: `http://127.0.0.1:${PORT}/api/home`,
      reuseExistingServer: false,
      timeout: 120_000,
      stdout: "ignore",
      stderr: "pipe",
    },
    {
      command: `${PYTHON} -m galaxia.testing.serve --app . --port ${PORT + 1} --home ${join(process.env.MAIL_E2E_SETUP, "home")}`,
      url: `http://127.0.0.1:${PORT + 1}/api/home`,
      env: { ...(process.env as Record<string, string>), GALAXIA_MAIL_PROVIDER: "google" },
      reuseExistingServer: false,
      timeout: 120_000,
      stdout: "ignore",
      stderr: "pipe",
    },
  ],
});
