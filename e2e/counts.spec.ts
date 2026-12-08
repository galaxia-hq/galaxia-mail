// The numbers Mail shows, on the sample mailboxes (two accounts): each split tab's unread/total over the whole inbox
// (in All inboxes and in one account), the folders' Inbox and each label's unread and the list's head as the mailbox
// counts them, and a split longer than a page read a page at a time as it's scrolled. (A mailbox bigger than what Mail
// keeps: the Python tests, test_counts.py.)
import type { FrameLocator } from "@playwright/test";
import { expect, test } from "./galaxia/test";
import { alone } from "./galaxia/app-panels";
import { appGet, appPost, focusList, opened } from "./mail";

test.afterEach(async ({ page }) => {
  await alone(page, "mail", false);
});

type N = { total: number; unread: number };
const shown = (c: N) => (c.total ? `${c.unread}/${c.total}` : "");

/** Each split tab as the backend counts it (every account's, or `key`'s): "unread/total", and said in words. */
async function tabsAsCounted(panel: FrameLocator, instance: string, key = "") {
  const st = await appGet(panel, instance, "state");
  const c = key ? st.counts.accounts[key] : st.counts;
  for (const s of st.splits as { id: string; name: string }[]) {
    const x: N = c.splits[s.id] || { total: 0, unread: 0 };
    const tab = panel.getByRole("tab", { name: new RegExp(`^${s.name},`) });
    await expect(tab.locator(".n")).toHaveText(shown(x));
    await expect(tab).toHaveAttribute("aria-label", x.total ? `${s.name}, ${x.unread} unread of ${x.total} conversations` : `${s.name}, no conversations`);
  }
  return c;
}

test("Counts: each split's unread/total, the Inbox's and a label's unread, and the list's head, in All inboxes and one account", async ({ page }) => {
  const { panel, instance } = await opened(page);
  const nav = panel.locator("#nav");
  const inbox = nav.locator(".nav-item:not(.acct)", { hasText: /^Inbox/ }).locator(".n");
  const c = await tabsAsCounted(panel, instance);
  // the Inbox's unread: the mailbox's, the same as its splits' together (the sample's: all of it kept)
  const sum = Object.values(c.splits as Record<string, N>).reduce((a, x) => a + x.unread, 0);
  expect(c.folders.inbox.unread).toBe(sum);
  await expect(inbox).toHaveText(String(c.folders.inbox.unread));
  await expect(panel.getByRole("tab", { name: /^Important,/ }).locator(".u")).toHaveCSS("font-weight", "650");
  // a label's unread, and a folder's head: how many it has, and its unread
  const st0 = await appGet(panel, instance, "state");
  const lid = st0.accounts.find((a: { key: string }) => a.key === "a1").labels.find((l: { name: string }) => l.name === "Travel").id;
  const travel = c.labels[`a1/${lid}`] as N;
  expect(travel.total).toBe(2);
  await nav.locator(".nav-item", { hasText: "Travel" }).click();
  await expect(panel.locator(".list-head .sub")).toHaveText(`${travel.total}${travel.unread ? ` · ${travel.unread} unread` : ""}`);
  await expect(nav.locator(".nav-item", { hasText: "Travel" }).locator(".n")).toHaveText(travel.unread ? String(travel.unread) : "");
  await nav.locator(".nav-item", { hasText: /^Starred/ }).click();
  const st = c.folders.starred as N;
  await expect(panel.locator(".list-head .sub")).toHaveText(`${st.total}${st.unread ? ` · ${st.unread} unread` : ""}`);
  // one account: its own numbers
  await focusList(panel);
  await page.keyboard.press("Control+2");
  await expect(nav.locator('.nav-item.acct[data-account="a2"]')).toHaveAttribute("aria-current", "true");
  const own = await tabsAsCounted(panel, instance, "a2");
  await expect(inbox).toHaveText(own.folders.inbox.unread ? String(own.folders.inbox.unread) : "");
  expect(own.folders.inbox.total).toBeLessThan(c.folders.inbox.total);
});

test("Counts: a split longer than a page, read a page at a time as it's scrolled", async ({ page }) => {
  const { panel, instance } = await opened(page);
  const before = (await appGet(panel, instance, "state")).counts.splits.other as N;
  for (let i = 1; i <= 105; i++) await appPost(panel, instance, "sample/deliver", { from: "leo", subject: `Batch note ${i}`, text: "For the record." });
  const total = before.total + 105;
  const tab = panel.getByRole("tab", { name: /^Other,/ });
  await expect(tab.locator(".n")).toHaveText(`${before.unread + 105}/${total}`, { timeout: 30_000 });
  await tab.click();
  const rows = panel.locator("#list .row");
  await expect(rows).toHaveCount(100);
  await expect(panel.locator(".list-head .sub")).toHaveText(`100 of ${total}`);
  const more = panel.locator("#list .more");
  await expect(more).toContainText(`100 of ${total}`);
  await expect(more.getByRole("button")).toHaveText(`Show ${total - 100} more`);
  // scrolled to its end: the rest
  await panel.locator("#list").evaluate((n) => { n.scrollTop = n.scrollHeight; });
  await expect(rows).toHaveCount(total);
  await expect(more).toHaveCount(0);
  await expect(panel.locator(".list-head .sub")).toHaveText(String(total));
});
