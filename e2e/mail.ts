// What Mail's browser specs share: the Mail panel opened on the sample mailboxes (reset first, so each test starts from
// the same two accounts, work and personal), its routes asked as the panel asks them, and the app's tools called as an
// agent calls them (the app's own agent is held: playwright.config.ts).
import type { FrameLocator, Page } from "@playwright/test";
import { expect } from "./galaxia/test";
import { GATHERER, open } from "./galaxia/home";
import { alone, appPost, kitLoaded, openApp } from "./galaxia/app-panels";

export { appPost };

export async function opened(page: Page, settings: object = {}): Promise<{ panel: FrameLocator; instance: string }> {
  await alone(page, "mail");
  await open(page);
  const mail = await openApp(page, "Mail", "mail");
  await kitLoaded(mail.panel);
  await appPost(mail.panel, mail.instance, "sample/reset"); // (each test from the same sample mailboxes)
  if (Object.keys(settings).length) await appPost(mail.panel, mail.instance, "settings", settings);
  await expect(mail.panel.locator("#list .row").first()).toContainText("Q3 budget: final numbers");
  await focusList(mail.panel);
  return mail;
}

/** The keyboard's: the panel's frame focused, on its list (not on a control). */
export async function focusList(panel: FrameLocator) {
  await panel.locator(".list-head h2").click();
}

/** An app tool called as an agent calls it: its result (checked not an error, unless `error`). */
export async function tool(page: Page, instance: string, name: string, args: object, error = false) {
  const got = await (
    await page.request.post("/api/apps/call", { data: { app: "mail", gatherer: GATHERER, instance, tool: name, args } })
  ).json();
  expect(!!got.isError, JSON.stringify(got)).toBe(error);
  return got;
}

/** A GET route of the backend, as the panel asks it. */
export async function appGet(panel: FrameLocator, instance: string, path: string) {
  const q = new URLSearchParams({ gatherer: GATHERER, instance }).toString();
  return panel.locator("body").evaluate(async (_, [p, qs]) => (await fetch(`/api/${p}${p.includes("?") ? "&" : "?"}${qs}`)).json(), [path, q] as const);
}

/** The AI's ask the panel's request made (the app's agent held): its request id. */
export async function asked(page: Page, path: string, act: () => Promise<unknown>): Promise<string> {
  const resp = page.waitForResponse((r) => r.url().includes(`/api/${path}`) && r.request().method() === "POST");
  await act();
  return (await (await resp).json()).request;
}
