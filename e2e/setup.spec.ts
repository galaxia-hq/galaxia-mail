// Mail on Google with no account (the second platform: playwright.config.ts): its sign-in screen -- the console's
// links, the client JSON pasted or dropped and checked, "Sign in with Google" opening Google's page in a tab of its own
// with the backend waiting for its answer. (Signing in itself, with PKCE and the loopback, and a second account, are
// tested against a fake Google in tests/test_google.py and tests/test_accounts.py.)
import { expect, test } from "./galaxia/test";
import { alone, kitLoaded, openApp } from "./galaxia/app-panels";
import { open } from "./galaxia/home";

test.afterEach(async ({ page }) => {
  await alone(page, "mail", false);
});

const CLIENT = { installed: { client_id: "e2e-client.apps.example", client_secret: "e2e-secret",
  auth_uri: "https://accounts.google.com/o/oauth2/auth", token_uri: "http://127.0.0.1:9/token", redirect_uris: ["http://localhost"] } };

test("Setup: the console's links, the client JSON checked, pasted or dropped, and Sign in with Google", async ({ page, context }) => {
  // (Google's own pages never reached: whatever the browser would open there is answered here)
  await context.route(/^https?:\/\/([^/]*\.)?(google\.com|googleapis\.com)\//, (r) => r.fulfill({ status: 200, contentType: "text/html", body: "<title>Google, played</title>" }));
  await alone(page, "mail");
  await open(page);
  const { panel } = await openApp(page, "Mail", "mail");
  await kitLoaded(panel);
  const scr = panel.locator("#screen");
  await expect(scr.locator("h2")).toHaveText("Connect Gmail");
  await expect(scr.locator(".steps li")).toHaveCount(5);
  await expect(panel.locator("#nav .conn")).toContainText("Not connected");
  // a link to Google's console: opened by the page, in a tab of its own
  const tab = context.waitForEvent("page");
  await scr.getByRole("link", { name: "Gmail API" }).click();
  const t = await tab;
  await expect.poll(() => t.url()).toBe("https://console.cloud.google.com/apis/library/gmail.googleapis.com");
  await t.close();
  // what is pasted is checked
  const area = scr.getByLabel("OAuth client JSON");
  const btn = scr.getByRole("button", { name: "Sign in with Google" });
  for (const [bad, said] of [["not json", "isn't the client's JSON"], ['{"web": {"client_id": "x"}}', "Desktop app"]]) {
    await area.fill(bad);
    await btn.click();
    await expect(scr.locator(".err")).toContainText(said);
  }
  // a file dropped on it: its text in the box
  await scr.locator(".drop").evaluate((n, text) => {
    const dt = new DataTransfer();
    dt.items.add(new File([text], "client_secret.json", { type: "application/json" }));
    n.dispatchEvent(new DragEvent("dragover", { dataTransfer: dt, bubbles: true, cancelable: true }));
    n.dispatchEvent(new DragEvent("drop", { dataTransfer: dt, bubbles: true, cancelable: true }));
  }, JSON.stringify(CLIENT));
  await expect(area).toHaveValue(/e2e-client\.apps\.example/);
  // Sign in with Google: its consent page in a tab, the backend's listener waiting
  const consent = context.waitForEvent("page");
  await btn.click();
  const p = await consent;
  await expect.poll(() => p.url()).toContain("https://accounts.google.com/o/oauth2/auth?");   // (played: routed above)
  expect(p.url()).toContain("code_challenge_method=S256");
  expect(p.url()).toContain("client_id=e2e-client.apps.example");
  expect(p.url()).toContain("redirect_uri=http%3A%2F%2F127.0.0.1%3A");
  await p.close();
  await expect(scr.getByRole("status")).toHaveText("Waiting for Google: finish in the tab that opened.");
  await expect(btn).toBeEnabled();                          // (signed in again from here, the tab closed by mistake)
  await expect(scr.locator(".d")).toContainText("Client e2e-client.a");
});
