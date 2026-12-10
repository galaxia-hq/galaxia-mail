// What stays put while Mail works in the background: a thread read again (a sync; the reply being written, saved to
// Drafts, changes the thread) keeps its emails' frames, its scroll and the reply's focus; an account's state told (a
// rename, offline and back) never takes the focus from the reply or closes the thread; the list stays where it was
// scrolled as new mail comes in, the keys still moving it. And HTML mail sits on the panel's own background, in light
// and dark, its text readable, a coloured band of its own kept. SHOTS=<folder>: screenshots of both themes too.
import type { FrameLocator, Locator, Page } from "@playwright/test";
import { expect, test } from "./galaxia/test";
import { pickTheme } from "./galaxia/app-panels";
import { appPost, opened } from "./mail";

const SHOTS = process.env.SHOTS || "";

async function thread(panel: FrameLocator, tab: RegExp, subject: string): Promise<Locator> {
  await panel.getByRole("tab", { name: tab }).click();
  await panel.locator("#list .row", { hasText: subject }).first().click();
  await expect(panel.locator(".t-title h1")).toContainText(subject);
  const frame = panel.locator("iframe.mailframe").first();
  await expect.poll(() => frame.evaluate((f) => {          // (its email read and drawn)
    const d = (f as HTMLIFrameElement).contentDocument;
    return !!d && d.URL === "about:srcdoc" && d.readyState === "complete";
  })).toBe(true);
  await frame.page().waitForTimeout(100);
  return frame;
}
const flight = (panel: FrameLocator) => thread(panel, /Notifications/, "Your trip to Denver");
const mark = (frame: Locator) => frame.evaluate((f) => { ((f as HTMLIFrameElement).contentWindow as unknown as { kept: number }).kept = 1; });
const marked = (frame: Locator) => frame.evaluate((f) => ((f as HTMLIFrameElement).contentWindow as unknown as { kept?: number }).kept);
const reread = (page: Page) => page.waitForResponse((r) => r.url().includes("/api/thread") && r.request().method() === "GET");

function rgb(s: string): number[] {
  const m = /rgba?\(([^)]+)\)/.exec(s);
  if (!m) throw new Error(`not a colour: ${s}`);
  return m[1].split(/[\s,/]+/).filter(Boolean).map(Number);
}
function contrast(a: string, b: string): number {
  const lum = (c: number[]) => {
    const f = (v: number) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]);
  };
  const x = lum(rgb(a)), y = lum(rgb(b));
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}
// the panel's background under the thread, as the user sees it
const surface = (panel: FrameLocator) => panel.locator("#thread").evaluate((n) => {
  for (let e: Element | null = n; e; e = e.parentElement) {
    const c = getComputedStyle(e).backgroundColor;
    if (c !== "rgba(0, 0, 0, 0)" && c !== "transparent") return c;
  }
  return "rgb(255, 255, 255)";
});

test("Thread: a reply being written keeps its place, its focus and the email above it while the thread is read again", async ({ page }) => {
  await page.setViewportSize({ width: 1400, height: 640 });
  const { panel, instance } = await opened(page);
  const frame = await flight(panel);
  await mark(frame);
  await panel.locator(".reply-box").click();
  const editor = panel.locator(".compose.inline .editor");
  await expect(editor).toBeFocused();
  await page.keyboard.type("Thanks, see you there");
  // kept in Drafts 2.5 s after the last key: in the mailbox that changes the thread, so the next sync reads it again
  await expect(panel.locator(".compose.inline .saved")).toHaveText("Saved to Drafts", { timeout: 10_000 });
  const box = panel.locator("#thread");
  await box.evaluate((t) => { t.scrollTop = t.scrollHeight; });
  const top = await box.evaluate((t) => t.scrollTop);
  expect(top).toBeGreaterThan(40);
  const again = reread(page);
  await appPost(panel, instance, "sync");
  await again;
  await page.waitForTimeout(500);
  expect(await marked(frame)).toBe(1);                                    // (the same frame: never loaded again)
  expect(Math.abs((await box.evaluate((t) => t.scrollTop)) - top)).toBeLessThan(3);
  await expect(editor).toBeFocused();
  await page.keyboard.type(" je#");                                       // (Done, next, Trash -- had the focus gone)
  await expect(editor).toContainText("Thanks, see you there je#");
  await expect(panel.locator(".t-title h1")).toContainText("Your trip to Denver");
});

test("Thread: the reply being written keeps the focus and its words when an account's state is told", async ({ page }) => {
  const { panel, instance } = await opened(page);
  await flight(panel);
  await panel.locator(".reply-box").click();
  const editor = panel.locator(".compose.inline .editor");
  await expect(editor).toBeFocused();
  await page.keyboard.type("Hello");
  await appPost(panel, instance, "account/update", { account: "a1", name: "Office" });  // (told as an account's state)
  await expect(panel.locator("#nav")).toContainText("Office");
  await expect(panel.locator(".compose.inline .from-sel optgroup").first()).toHaveAttribute("label", "Office");
  await expect(editor).toBeFocused();
  await page.keyboard.type(" je#");
  await expect(editor).toContainText("Hello je#");
  await expect(panel.locator(".t-title h1")).toContainText("Your trip to Denver");
});

test("Mail: the accounts offline and back leave the open thread, its reply and its emails where they are", async ({ page }) => {
  const { panel, instance } = await opened(page);
  const frame = await flight(panel);
  await mark(frame);
  await panel.locator(".reply-box").click();
  await page.keyboard.type("Back soon");
  const foot = panel.locator(".nav-foot");
  await appPost(panel, instance, "sample/offline", { offline: true });
  await expect(foot).toContainText("Offline");
  const state = page.waitForResponse((r) => r.url().includes("/api/state") && r.request().method() === "GET");
  const again = reread(page);
  await appPost(panel, instance, "sample/offline", { offline: false });
  await expect(foot).not.toContainText("Offline");
  await state;                                                            // (read again in place: its counts, its drafts)
  await again;
  await page.waitForTimeout(300);
  await expect(panel.locator(".t-title h1")).toContainText("Your trip to Denver");
  await expect(panel.locator(".compose.inline .editor")).toContainText("Back soon");
  await expect(panel.locator(".compose.inline .editor")).toBeFocused();
  expect(await marked(frame)).toBe(1);
});

test("List: where it is scrolled stays as new mail comes in; the keys still bring the cursor's row into view", async ({ page }) => {
  await page.setViewportSize({ width: 1400, height: 520 });
  const { panel, instance } = await opened(page);
  await panel.locator("#nav .nav-item", { hasText: /^Inbox/ }).click();
  await expect(panel.locator(".list-head h2")).toHaveText("Inbox");
  const list = panel.locator("#list");
  await expect.poll(() => list.locator(".row").count()).toBeGreaterThan(14);       // (read: not its placeholders)
  await expect.poll(() => list.evaluate((l) => { l.scrollTop = l.scrollHeight; return l.scrollTop; })).toBeGreaterThan(150);
  const top = await list.evaluate((l) => l.scrollTop);
  await appPost(panel, instance, "sample/deliver", { from: "sam", subject: "Lunch on Friday?" });
  await expect(list.locator(".row", { hasText: "Lunch on Friday?" })).toHaveCount(1);
  await page.waitForTimeout(400);
  expect(await list.evaluate((l) => l.scrollTop)).toBeGreaterThan(top - 5);
  await page.keyboard.press("j");
  await expect.poll(() => list.evaluate((l) => l.scrollTop)).toBeLessThan(top - 100);
});

test("Thread: switching the theme draws an open email again in the new colours", async ({ page }) => {
  const { panel } = await opened(page);
  await pickTheme(page, "light");
  await flight(panel);
  await pickTheme(page, "dark");
  await expect(panel.locator(".t-title h1")).toContainText("Your trip to Denver");
  const under = await surface(panel);
  expect(contrast(under, "rgb(255, 255, 255)")).toBeGreaterThan(3);
  const words = () => panel.locator("iframe.mailframe").first().evaluate((f) => {
    const d = (f as HTMLIFrameElement).contentDocument as Document;
    const p = [...d.querySelectorAll("p")].find((x) => (x.textContent || "").includes("you're all set"));
    return p && d.documentElement.classList.contains("mx-ready") ? (d.defaultView as Window).getComputedStyle(p).color : "rgb(0, 0, 0)";
  });
  await expect.poll(async () => contrast(await words(), under)).toBeGreaterThan(4.5);
});

for (const theme of ["light", "dark"] as const) {
  test(`Thread: an HTML email sits on the panel's own background, its text readable (${theme})`, async ({ page }) => {
    const { panel } = await opened(page);
    await pickTheme(page, theme);
    const frame = await flight(panel);
    const under = await surface(panel);
    expect(contrast(under, "rgb(255, 255, 255)") > 3).toBe(theme === "dark");
    const got = await frame.evaluate((f) => {
      const d = (f as HTMLIFrameElement).contentDocument as Document;
      const w = d.defaultView as Window;
      const p = [...d.querySelectorAll("p")].find((x) => (x.textContent || "").includes("you're all set")) as Element;
      const band = [...d.querySelectorAll("div")].find((x) => (x.textContent || "").trim() === "Skyline Air") as Element;
      const link = [...d.querySelectorAll("a")].find((x) => (x.textContent || "").includes("Manage your trip")) as Element;
      return { frame: getComputedStyle(f).backgroundColor, html: w.getComputedStyle(d.documentElement).backgroundColor,
        body: w.getComputedStyle(d.body).backgroundColor, text: w.getComputedStyle(p).color, link: w.getComputedStyle(link).color,
        band: w.getComputedStyle(band).backgroundColor, bandText: w.getComputedStyle(band).color };
    });
    for (const bg of [got.frame, got.html, got.body]) expect(bg).toBe("rgba(0, 0, 0, 0)");   // (no white card)
    expect(contrast(got.text, under)).toBeGreaterThan(4.5);
    expect(contrast(got.link, under)).toBeGreaterThan(3);
    expect(got.band).toBe("rgb(15, 76, 129)");                            // (its own coloured band, as it is)
    expect(contrast(got.bandText, got.band)).toBeGreaterThan(4.5);
    if (SHOTS) await page.locator("#top-row > .app-pane[data-app=mail]").screenshot({ path: `${SHOTS}/mail-html-${theme}.png` });

    // a newsletter: its own page (a light grey round a white card) let through; its text readable on what is under it
    const news = await thread(panel, /News/, "The Weekly Byte");
    const paper = await news.evaluate((f) => {
      const d = (f as HTMLIFrameElement).contentDocument as Document;
      const w = d.defaultView as Window;
      const [outer, card] = [...d.querySelectorAll("table")];
      const title = [...d.querySelectorAll("td")].find((x) => w.getComputedStyle(x).fontSize === "26px") as Element;
      return { outer: w.getComputedStyle(outer).backgroundColor, card: w.getComputedStyle(card).backgroundColor, title: w.getComputedStyle(title).color };
    });
    expect(paper.outer).toBe("rgba(0, 0, 0, 0)");
    expect(paper.card).toBe("rgba(0, 0, 0, 0)");
    expect(contrast(paper.title, under)).toBeGreaterThan(4.5);
    if (SHOTS) await page.locator("#top-row > .app-pane[data-app=mail]").screenshot({ path: `${SHOTS}/mail-newsletter-${theme}.png` });
  });
}
