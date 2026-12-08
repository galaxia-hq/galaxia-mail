// Screenshots of Mail's setup screen (shared with Calendar: panel/google-setup.js) on the platform of Mail on Google
// with no account (playwright.config.ts), in each of its states, light and wide, dark and narrow -- SHOTS=<folder> to
// take them: for looking at, not asserted. Its agent is held: its steps are reported here as it would report them.
import type { Page } from "@playwright/test";
import { mkdirSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "./galaxia/test";
import { alone, appPost, kitLoaded, openApp, pickTheme } from "./galaxia/app-panels";
import { GATHERER, open } from "./galaxia/home";

const DIR = process.env.SHOTS || "";
test.skip(!DIR, "SHOTS names the folder for the screenshots");
const SETUP = process.env.MAIL_E2E_SETUP as string;
const SHARED = join(SETUP, "home", "google");
const DOWNLOADS = join(SETUP, "downloads");
const ID = "123-abc.apps.googleusercontent.com";
const client = { installed: { client_id: ID, client_secret: "shot-secret", auth_uri: "https://accounts.google.com/o/oauth2/auth",
  token_uri: "http://127.0.0.1:9/token", redirect_uris: ["http://localhost"] } };
const pane = (page: Page) => page.locator("#top-row > .app-pane[data-app=mail]");

function reset() {
  for (const f of ["client.json", "accounts"]) rmSync(join(SHARED, f), { recursive: true, force: true });
  mkdirSync(DOWNLOADS, { recursive: true });
  for (const f of readdirSync(DOWNLOADS)) rmSync(join(DOWNLOADS, f), { force: true });
}

async function shown(page: Page, theme: string, w: number, h: number, before: () => void) {
  await page.setViewportSize({ width: w, height: h });
  await alone(page, "mail");
  await open(page);
  await pickTheme(page, theme);
  let got = await openApp(page, "Mail", "mail");
  await kitLoaded(got.panel);
  await appPost(got.panel, got.instance, "google/auto/cancel");
  await appPost(got.panel, got.instance, "google/auto/dismiss");
  reset();
  before();
  await page.reload();
  got = await openApp(page, "Mail", "mail");
  await kitLoaded(got.panel);
  await expect(got.panel.locator("#screen h2")).toHaveText("Connect Gmail");
  return got;
}

const STATES: [string, () => void, ((page: Page, panel: import("@playwright/test").FrameLocator, instance: string) => Promise<void>)?][] = [
  ["start", () => {}],
  ["found", () => writeFileSync(join(DOWNLOADS, "galaxia-google-client.json"), JSON.stringify(client))],
  ["kept", () => {
    mkdirSync(join(SHARED, "accounts"), { recursive: true });
    writeFileSync(join(SHARED, "client.json"), JSON.stringify(client), { mode: 0o600 });
    writeFileSync(join(SHARED, "accounts", "dana@example.com.json"), JSON.stringify({ address: "dana@example.com", refresh_token: "rt",
      client_id: ID, scopes: ["https://www.googleapis.com/auth/calendar"], apps: ["calendar"], left: [], updated: 1 }), { mode: 0o600 });
  }],
  ["auto", () => {}, async (page, panel, instance) => {
    await panel.getByRole("button", { name: "Set it up for me" }).click();
    const q = new URLSearchParams({ gatherer: GATHERER, instance }).toString();
    const request = await panel.locator("body").evaluate(async (_, qs) => (await (await fetch(`/api/setup?${qs}`)).json()).google.auto.request, q);
    for (const args of [{ step: "browser", state: "done" }, { step: "login", state: "done", account: "dana@example.com" },
      { step: "project", state: "done" }, { step: "apis", state: "done" }, { step: "consent", state: "your_turn" }])
      await page.request.post("/api/apps/call", { data: { app: "mail", gatherer: GATHERER, instance, tool: "setup", args: { request, ...args } } });
    await expect(panel.locator(".gs-turn")).toBeVisible();
  }],
];

test.afterEach(async ({ page }) => {
  await alone(page, "mail", false);
});

for (const [name, before, then] of STATES)
  for (const [theme, w, h] of [["light", 1200, 800], ["dark", 800, 800]] as const)
    test(`mail google setup ${name} ${theme}`, async ({ page }) => {
      const { panel, instance } = await shown(page, theme, w, h, before);
      if (then) await then(page, panel, instance);
      await page.waitForTimeout(400);
      await pane(page).screenshot({ path: `${DIR}/mail-gsetup-${name}-${theme}${w < 1000 ? "-narrow" : ""}.png` });
    });
