// The Mail panel on its own backend and the sample mailbox (playwright.config.ts): the split inbox read by keyboard,
// a thread opened and marked done and undone, a snooze in words, a message written and sent with undo, an agent's
// draft sent by the user, the command palette, search, Ask AI answered by the app's agent, and HTML mail kept in a
// sandboxed frame.
import type { FrameLocator, Page } from "@playwright/test";
import { expect, modKey, test } from "./galaxia/test";
import { GATHERER, open } from "./galaxia/home";
import { alone, appPost, kitLoaded, openApp } from "./galaxia/app-panels";

test.afterEach(async ({ page }) => {
  await alone(page, "mail", false);
});

async function opened(page: Page): Promise<{ panel: FrameLocator; instance: string }> {
  await alone(page, "mail");
  await open(page);
  const mail = await openApp(page, "Mail", "mail");
  await kitLoaded(mail.panel);
  await appPost(mail.panel, mail.instance, "sample/reset"); // (each test from the same sample mailbox)
  await expect(mail.panel.locator("#list .row").first()).toContainText("Q3 budget: final numbers");
  await mail.panel.locator(".list-head h2").click(); // (the keyboard's: the panel's frame focused)
  return mail;
}

async function tool(page: Page, instance: string, name: string, args: object) {
  const got = await (
    await page.request.post("/api/apps/call", { data: { app: "mail", gatherer: GATHERER, instance, tool: name, args } })
  ).json();
  expect(got.isError, JSON.stringify(got)).toBeFalsy();
  return got;
}

test("Mail: the split inbox by keyboard, a thread opened, done and undone, and a snooze in words", async ({ page }) => {
  const { panel } = await opened(page);
  await expect(panel.getByRole("tab", { name: /Important/ })).toHaveAttribute("aria-selected", "true");
  const rows = panel.locator("#list .row");
  await expect(rows.first()).toContainText("Q3 budget: final numbers");

  // j/k move the cursor; Enter opens; Esc goes back
  await page.keyboard.press("j");
  await expect(rows.nth(1)).toHaveClass(/cur/);
  await page.keyboard.press("k");
  await page.keyboard.press("Enter");
  await expect(panel.locator(".t-title h1")).toHaveText("Q3 budget: final numbers");
  await expect(panel.locator("#thread")).toContainText("Sounds good. If we keep it");
  await panel.locator(".msg.folded .msg-head").first().click(); // (an earlier message, read: folded until clicked)
  await expect(panel.locator("#thread")).toContainText("Finance closed the Q3 numbers");
  await expect(panel.locator(".att").first()).toContainText("Q3-budget.pdf");
  await page.keyboard.press("Escape");
  await expect(panel.locator("#list")).toBeVisible();

  // Tab: the next split
  await page.keyboard.press("Tab");
  await expect(panel.getByRole("tab", { name: /Other/ })).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("Shift+Tab");
  await expect(panel.getByRole("tab", { name: /Important/ })).toHaveAttribute("aria-selected", "true");

  // e: done, gone at once; z: back
  const hiring = panel.locator("#list .row", { hasText: "Hiring plan for Q4" });
  await hiring.click({ position: { x: 300, y: 20 } });
  await page.keyboard.press("Escape");
  await expect(panel.locator("#list .row.cur")).toContainText("Hiring plan for Q4");
  await page.keyboard.press("e");
  await expect(hiring).toHaveCount(0);
  await expect(panel.locator("#toasts")).toContainText("Marked done");
  await page.keyboard.press("z");
  await expect(hiring).toHaveCount(1);

  // h: snooze, in words
  await hiring.hover();
  await hiring.getByRole("button", { name: "Snooze (H)" }).click();
  await panel.getByLabel("When, in words").fill("tomorrow 3pm");
  await expect(panel.locator("#pop .parsed")).toContainText("Tomorrow, 3:00 PM");
  await page.keyboard.press("Enter");
  await expect(hiring).toHaveCount(0);
  await panel.locator(".nav-item", { hasText: "Snoozed" }).click();
  await expect(panel.locator("#list")).toContainText("Hiring plan for Q4");
});

test("Mail: a message written with autocomplete, sent, undone and sent again", async ({ page }) => {
  const { panel, instance } = await opened(page);
  await appPost(panel, instance, "settings", { undo_seconds: 5 });
  await page.keyboard.press("c");
  const compose = panel.locator("#compose");
  await expect(compose).toBeVisible();
  await page.keyboard.type("leo");
  await compose.locator(".suggest").getByText("Leo Park").click();
  await expect(compose.locator(".pchip")).toHaveText(/Leo Park/);
  await compose.getByLabel("Subject").fill("Prints");
  await compose.locator(".editor").click();
  await page.keyboard.type("Are the prints ready?");
  await page.keyboard.press(`${await modKey(page)}+Enter`);
  await expect(compose).toBeHidden();
  const toasts = panel.locator("#toasts");
  await expect(toasts).toContainText("Sending in");
  await toasts.getByRole("button", { name: /Undo/ }).click();
  await expect(compose).toBeVisible();
  await expect(compose.locator(".editor")).toContainText("Are the prints ready?");
  await compose.getByRole("button", { name: "Send", exact: true }).click();
  await expect(toasts).toContainText("Sent", { timeout: 15_000 });
  await panel.locator(".nav-item", { hasText: "Sent" }).click();
  await expect(panel.locator("#list")).toContainText("Prints");
});

test("Mail: an agent's draft waits in its thread until the user sends it", async ({ page }) => {
  const { panel, instance } = await opened(page);
  await appPost(panel, instance, "settings", { undo_seconds: 0 });
  await tool(page, instance, "draft", { thread: "t-coffee", text: "Tuesday at 9 works for me!" });
  await expect(panel.locator("#toasts")).toContainText("drafted");
  await panel.locator("#list .row", { hasText: "Coffee next week?" }).click();
  const card = panel.locator(".agent-draft");
  await expect(card).toContainText("Tuesday at 9 works for me!");
  await expect(card).toContainText("Not sent");
  await card.getByRole("button", { name: "Send" }).click();
  await expect(card).toHaveCount(0);
  await expect(panel.locator("#thread .msg").last()).toContainText("Tuesday at 9 works for me!");
});

test("Mail: the command palette, search, and Ask AI answered by the app's agent", async ({ page }) => {
  const { panel, instance } = await opened(page);
  await page.keyboard.press(`${await modKey(page)}+k`);
  const pal = panel.locator("#palette");
  await expect(pal).toBeVisible();
  await page.keyboard.type("go to starred");
  await expect(pal.locator(".cmd").first()).toContainText("Go to Starred");
  await page.keyboard.press("Enter");
  await expect(panel.locator(".list-head h2")).toHaveText("Starred");

  await page.keyboard.press("/");
  await page.keyboard.type("denver");
  await page.keyboard.press("Enter");
  await expect(panel.locator("#list")).toContainText("Your trip to Denver");
  await expect(panel.locator("#list")).toContainText("Larkspur Hotel");

  await page.keyboard.press("Escape");
  const asked = page.waitForResponse((r) => r.url().includes("/api/ai/ask"));
  await page.keyboard.press("Shift+?");
  await page.keyboard.type("When is my flight to Denver?");
  await page.keyboard.press("Enter");
  const { request } = await (await asked).json();
  await expect(panel.locator(".ask-a .shimmer").first()).toBeVisible();
  await tool(page, instance, "answer", { request, answer: "Saturday at 8:05 AM, SK 482.", threads: ["t-flight"] });
  await expect(panel.locator(".ask-a")).toContainText("Saturday at 8:05 AM, SK 482.");
  await panel.locator(".ask-a .src button").first().click();
  await expect(panel.locator(".t-title h1")).toContainText("Your trip to Denver");
});

test("Mail: HTML mail is drawn in a sandboxed frame, its remote pictures held back", async ({ page }) => {
  const { panel } = await opened(page);
  await panel.getByRole("tab", { name: /News/ }).click();
  await panel.locator("#list .row", { hasText: "Fall layers are here" }).click();
  const frame = panel.locator("iframe.mailframe");
  await expect(frame).toHaveAttribute("sandbox", "allow-same-origin");
  const doc = await frame.getAttribute("srcdoc");
  expect(doc).toContain("script-src 'none'");
  expect(doc).not.toContain("https: http:");
  await expect(panel.locator(".imgs-note")).toContainText("Pictures from the web are hidden");
  await panel.getByRole("button", { name: "Show images" }).click();
  expect(await panel.locator("iframe.mailframe").getAttribute("srcdoc")).toContain("https: http:");
  await expect(panel.frameLocator("iframe.mailframe").locator("h1")).toHaveText("Fall layers are here");
});
