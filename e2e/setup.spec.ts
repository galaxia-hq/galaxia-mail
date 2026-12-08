// Mail on Google with no account (the second platform: playwright.config.ts): its setup screen, shared with Calendar
// (panel/google-setup.js). Before asking for anything it uses what is there: a client file found in the downloads
// ("Use it"), the shared client (Sign in with Google), an account Calendar signed in ("Connect <address>"); else "Set it
// up for me" -- the app's agent (held here: the tests report its steps with mail_setup, as it would) making the client
// in the Browser, the user's turns shown, the downloaded client picked up -- and, folded under "Use another client", the
// console's steps and the pasted JSON. Nothing reaches Google: its pages are answered here, and the clients name
// made-up addresses. (Signing in itself, the shared folder's rules and the migration are tested against a fake Google
// in tests/.)
import type { BrowserContext, FrameLocator, Page } from "@playwright/test";
import { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, utimesSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "./galaxia/test";
import { alone, appPost, kitLoaded, openApp } from "./galaxia/app-panels";
import { GATHERER, open } from "./galaxia/home";

const DIR = process.env.MAIL_E2E_SETUP as string;
const HOME = join(DIR, "home");
const SHARED = join(HOME, "google");
const DOWNLOADS = join(DIR, "downloads");
const BROWSER = join(HOME, "apps", "browser", "data", "downloads");
const ID = "123-abc.apps.googleusercontent.com";
const client = (id = ID) => ({ installed: { client_id: id, client_secret: "e2e-secret", project_id: "galaxia-mail-and-calendar",
  auth_uri: "https://accounts.google.com/o/oauth2/auth", token_uri: "http://127.0.0.1:9/token", redirect_uris: ["http://localhost"] } });
const CAL = "https://www.googleapis.com/auth/calendar";

function emptied(folder: string) {
  mkdirSync(folder, { recursive: true });
  for (const f of readdirSync(folder)) rmSync(join(folder, f), { recursive: true, force: true });
}

/** The Mail panel on its setup screen, from nothing: no client kept, no account, nothing in the downloads. */
async function opened(page: Page, context: BrowserContext, before?: () => void) {
  // (Google's own pages never reached: whatever the browser would open there is answered here)
  await context.route(/^https?:\/\/([^/]*\.)?(google\.com|googleapis\.com)\//, (r) => r.fulfill({ status: 200, contentType: "text/html", body: "<title>Google, played</title>" }));
  await alone(page, "mail");
  await open(page);
  let got = await openApp(page, "Mail", "mail");
  await kitLoaded(got.panel);
  await appPost(got.panel, got.instance, "google/auto/cancel");
  await appPost(got.panel, got.instance, "google/auto/dismiss");
  for (const f of ["client.json", "accounts", "clients"]) rmSync(join(SHARED, f), { recursive: true, force: true });
  emptied(DOWNLOADS);
  emptied(BROWSER);
  if (before) before();
  await page.reload();
  got = await openApp(page, "Mail", "mail");
  await kitLoaded(got.panel);
  const scr = got.panel.locator("#screen");
  await expect(scr.locator("h2")).toHaveText("Connect Gmail");
  return { ...got, scr };
}

/** What Mail's agent reports with mail_setup, as it would. */
async function report(page: Page, instance: string, args: object) {
  const got = await (await page.request.post("/api/apps/call", { data: { app: "mail", gatherer: GATHERER, instance, tool: "setup", args } })).json();
  expect(!!got.isError, JSON.stringify(got)).toBe(false);
  return got.content.map((c: { text?: string }) => c.text || "").join("\n");
}

async function autoState(panel: FrameLocator, instance: string) {
  const q = new URLSearchParams({ gatherer: GATHERER, instance }).toString();
  return panel.locator("body").evaluate(async (_, qs) => (await (await fetch(`/api/setup?${qs}`)).json()).google.auto, q);
}

async function consentOpened(context: BrowserContext, press: () => Promise<unknown>) {
  const tab = context.waitForEvent("page");
  await press();
  const p = await tab;
  await expect.poll(() => p.url()).toContain("https://accounts.google.com/o/oauth2/auth?");   // (played: routed above)
  const url = new URL(p.url());
  await p.close();
  return url.searchParams;
}

test.describe.configure({ timeout: 90_000 });   // (each opens the panel twice: slow on a loaded machine)

test.afterEach(async ({ page }) => {
  await alone(page, "mail", false);
});

test("Setup: Set it up for me offered; under Use another client, the console's steps and the client JSON, checked, pasted or dropped", async ({ page, context }) => {
  const { panel, scr } = await opened(page, context);
  await expect(scr.locator(".gs-auto")).toContainText("Set it up for me");
  await expect(scr.getByRole("button", { name: "Set it up for me" })).toBeVisible();
  await expect(panel.locator("#nav .conn")).toContainText("Not connected");
  // folded: the console's steps and the box
  const other = scr.locator("details.gs-other");
  await expect(other).not.toHaveAttribute("open", "");
  await other.locator("summary").click();
  await expect(other.locator(".gs-manual li")).toHaveCount(4);
  const tab = context.waitForEvent("page");                  // a step's link: opened by the page, in a tab of its own
  await other.getByRole("link", { name: "Turn on the Gmail API" }).click();
  const t = await tab;
  await expect.poll(() => t.url()).toBe("https://console.cloud.google.com/apis/library/gmail.googleapis.com");
  await t.close();
  const area = other.getByLabel("Your OAuth client's JSON");
  const btn = other.getByRole("button", { name: "Sign in with this client" });
  await btn.click();
  await expect(scr.locator(".gs-err")).toContainText("Paste the client's JSON first.");
  for (const [bad, said] of [["not json", "isn't the client's JSON"], ['{"web": {"client_id": "x"}}', "Desktop app"]]) {
    await area.fill(bad);
    await btn.click();
    await expect(scr.locator(".gs-err")).toContainText(said);
  }
  // a file dropped on it: its text in the box
  await other.locator(".gs-drop").evaluate((n, text) => {
    const dt = new DataTransfer();
    dt.items.add(new File([text], "client_secret.json", { type: "application/json" }));
    n.dispatchEvent(new DragEvent("dragover", { dataTransfer: dt, bubbles: true, cancelable: true }));
    n.dispatchEvent(new DragEvent("drop", { dataTransfer: dt, bubbles: true, cancelable: true }));
  }, JSON.stringify(client("e2e-client.apps.example")));
  await expect(area).toHaveValue(/e2e-client\.apps\.example/);
  const q = await consentOpened(context, () => other.getByRole("button", { name: "Sign in with this client" }).click());
  expect(q.get("client_id")).toBe("e2e-client.apps.example");
  expect(q.get("code_challenge_method")).toBe("S256");
  expect(q.get("redirect_uri")).toMatch(/^http:\/\/127\.0\.0\.1:\d+\/$/);
  // kept as the client both apps share: the screen now signs in with it, waiting for Google meanwhile
  await expect(scr.locator(".gs-wait")).toHaveText("Waiting for Google: finish in the tab that opened.");
  await expect(scr.getByRole("button", { name: "Sign in with Google" })).toBeEnabled();
  await expect(scr.locator(".gs")).toContainText("Client e2e-client.a");
  expect(JSON.parse(readFileSync(join(SHARED, "client.json"), "utf8")).installed.client_id).toBe("e2e-client.apps.example");
});

test("Setup: a client in Downloads is used with one click, and Google's sign-in opens with it", async ({ page, context }) => {
  const { scr } = await opened(page, context, () => {
    writeFileSync(join(DOWNLOADS, "galaxia-google-client.json"), JSON.stringify(client()));      // (any name: its content)
    writeFileSync(join(DOWNLOADS, "notes.json"), JSON.stringify({ hello: "world" }));
  });
  const found = scr.locator(".gs-found");
  await expect(found).toContainText("Use the Google client in Downloads/galaxia-google-client.json?");
  const q = await consentOpened(context, () => found.getByRole("button", { name: "Use it" }).click());
  expect(q.get("client_id")).toBe(ID);
  expect(q.get("scope")).toContain("gmail.send");
  expect(existsSync(join(DOWNLOADS, "galaxia-google-client.json"))).toBe(true);     // (the user's Downloads: only read)
  expect(JSON.parse(readFileSync(join(SHARED, "client.json"), "utf8")).installed.client_id).toBe(ID);
  await expect(scr.locator(".gs-found")).toHaveCount(0);
  await expect(scr.getByRole("button", { name: "Sign in with Google" })).toBeVisible();
  await expect(scr.locator(".gs-wait")).toBeVisible();
});

test("Setup: with the shared client, Sign in with Google; an account Calendar signed in is one click: Connect", async ({ page, context }) => {
  const { scr } = await opened(page, context, () => {
    mkdirSync(join(SHARED, "accounts"), { recursive: true });
    writeFileSync(join(SHARED, "client.json"), JSON.stringify(client()), { mode: 0o600 });
    writeFileSync(join(SHARED, "accounts", "dana@example.com.json"), JSON.stringify({ address: "dana@example.com",
      refresh_token: "rt-e2e", client_id: ID, scopes: [CAL], apps: ["calendar"], left: [], updated: 1 }), { mode: 0o600 });
  });
  await expect(scr.locator(".gs-lead")).toContainText("Mail and Calendar share one sign-in");
  await expect(scr.locator(".gs")).toContainText("Client 123-abc.apps…");
  await expect(scr.locator(".gs-offers")).toContainText("Signed in for another app");
  const q = await consentOpened(context, () => scr.getByRole("button", { name: "Connect dana@example.com" }).click());
  expect(q.get("login_hint")).toBe("dana@example.com");
  expect(q.get("scope")).toContain("gmail.modify");
  expect(q.get("scope")).toContain(CAL);                               // (what it was granted, asked again)
  expect(q.get("include_granted_scopes")).toBe("true");
  const q2 = await consentOpened(context, () => scr.getByRole("button", { name: "Sign in with Google" }).click());
  expect(q2.get("login_hint")).toBeNull();
  expect(q2.get("client_id")).toBe(ID);
});

test("Set it up for me: the agent's steps, the user's turns, test users asked, the downloaded client picked up", async ({ page, context }) => {
  const { panel, instance, scr } = await opened(page, context);
  writeFileSync(join(BROWSER, "old-client.json"), JSON.stringify(client("old-1.apps.googleusercontent.com")));
  utimesSync(join(BROWSER, "old-client.json"), new Date(Date.now() - 3600_000), new Date(Date.now() - 3600_000));   // (downloaded before)
  await scr.getByRole("button", { name: "Set it up for me" }).click();
  const steps = scr.locator(".gs-steps .gs-step");
  await expect(steps).toHaveCount(8);
  await expect(scr.locator(".gs-lead")).toContainText("Mail's agent is making your Google client in the Browser");
  await expect(steps.nth(0)).toHaveClass(/now/);
  await expect(scr.getByRole("button", { name: "Cancel" })).toBeVisible();
  const request = (await autoState(panel, instance)).request;
  expect(await report(page, instance, { request, step: "browser", state: "done" })).toContain("Go on");
  await report(page, instance, { request, step: "login", state: "your_turn" });
  await expect(scr.locator(".gs-turn")).toHaveText("Your turn in the Browser: log in to Google.");
  await expect(steps.nth(1)).toHaveClass(/your_turn/);
  await expect(steps.nth(0)).toHaveClass(/done/);
  await report(page, instance, { request, step: "login", state: "done", account: "dana@example.com" });
  await expect(scr.locator(".gs")).toContainText("Using dana@example.com in the Browser.");
  await expect(scr.locator(".gs-turn")).toHaveCount(0);
  await report(page, instance, { request, step: "project", state: "done", project: "galaxia-mail-and-calendar-1" });
  await report(page, instance, { request, step: "apis", state: "done" });
  await report(page, instance, { request, step: "consent", state: "your_turn" });
  await expect(scr.locator(".gs-turn")).toHaveText("Your turn in the Browser: tick “I agree”, then Continue and Create.");
  await report(page, instance, { request, step: "consent", state: "done" });
  // publishing refused: the user's addresses asked for, sent to the agent
  await report(page, instance, { request, step: "publish", state: "your_turn", need: "addresses" });
  const box = scr.getByLabel("Your Google addresses");
  await expect(scr.locator(".gs-turn")).toContainText("Google didn't let the app be published.");
  await box.fill("not an address");
  await scr.locator(".gs-turn").getByRole("button", { name: "Send" }).click();
  await expect(scr.locator(".gs-err")).toContainText("Your Google addresses");
  await scr.getByLabel("Your Google addresses").fill("dana@example.com, dana@home.example");
  await scr.getByLabel("Your Google addresses").press("Enter");
  await expect(scr.getByLabel("Your Google addresses")).toHaveCount(0);
  await expect(steps.nth(5)).toHaveClass(/now/);
  await report(page, instance, { request, step: "publish", state: "done" });
  await report(page, instance, { request, step: "client", state: "done" });
  await expect(steps.nth(7)).toHaveClass(/now/);
  // the client downloaded in the Browser: picked up, the Browser's copy deleted, Sign in with Google next
  writeFileSync(join(BROWSER, `client_secret_${ID}.json`), JSON.stringify(client()));
  await expect(scr.locator(".gs-ready")).toHaveText("✓ Client ready. Sign in with Google to finish.");
  expect(readdirSync(BROWSER)).toEqual(["old-client.json"]);
  expect(JSON.parse(readFileSync(join(SHARED, "client.json"), "utf8")).installed.client_id).toBe(ID);
  expect(await report(page, instance, { request, step: "download", state: "done" })).toContain("has the client already");
  const q = await consentOpened(context, () => scr.getByRole("button", { name: "Sign in with Google" }).click());
  expect(q.get("client_id")).toBe(ID);
  expect(await panel.locator("body").textContent()).not.toContain("e2e-secret");
});

test("Set it up for me: Cancel, no Browser in the task, Try again, Do it yourself", async ({ page, context }) => {
  const { panel, instance, scr } = await opened(page, context);
  await scr.getByRole("button", { name: "Set it up for me" }).click();
  let request = (await autoState(panel, instance)).request;
  await scr.getByRole("button", { name: "Cancel" }).click();
  await expect(scr.locator(".gs")).toContainText("Cancelled. Nothing more is done in the Browser.");
  expect(await report(page, instance, { request, step: "login", state: "done" })).toContain("cancelled");
  await scr.getByRole("button", { name: "Try again" }).click();
  await expect(scr.getByRole("button", { name: "Cancel" })).toBeVisible();
  request = (await autoState(panel, instance)).request;
  await report(page, instance, { request, step: "browser", state: "failed", note: "no_browser" });
  await expect(scr.locator(".gs-turn.bad")).toContainText("No Browser in this task.");
  await expect(scr.locator(".gs-step.failed")).toHaveCount(1);
  await report(page, instance, { request, step: "browser", state: "done" }).catch(() => {});
  await scr.getByRole("button", { name: "Do it yourself" }).click();
  await expect(scr.getByRole("button", { name: "Set it up for me" })).toBeVisible();
  await expect(scr.locator("details.gs-other")).toHaveAttribute("open", "");
  await expect(scr.locator(".gs-manual li")).toHaveCount(4);
  expect(await autoState(panel, instance)).toBeNull();
});
