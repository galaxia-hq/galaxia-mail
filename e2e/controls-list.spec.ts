// Every control of the list and the folders, by mouse and by key: the folders' button and each folder, a label, the
// split tabs and "+", the rows' quick actions on hover (done, snooze, star, trash; restore, not spam, unsnooze where
// they are), selection (a click on the box, Shift and Ctrl/Cmd clicks, X) and its bar, every single key (J K Enter O E
// Shift+E # ! S U H Shift+H L V Z X / C ? Tab Shift+Tab [ and the G two-key moves), Undo in its toast, and Tab moving
// focus from a button rather than switching splits.
import { expect, modKey, test } from "./galaxia/test";
import { alone } from "./galaxia/app-panels";
import { appGet, focusList, opened, tool } from "./mail";

test.afterEach(async ({ page }) => {
  await alone(page, "mail", false);
});

test("Controls: the folders, labels, split tabs and the folders' button", async ({ page }) => {
  const { panel } = await opened(page);
  const nav = panel.locator("#nav");
  const head = panel.locator(".list-head h2");
  // each folder opens its list
  for (const [name, has] of [["Inbox", "Q3 budget"], ["Starred", "Your trip to Denver"], ["Sent", "Slides for Monday"],
    ["Drafts", "Team offsite ideas"], ["Done", "Vendor invoices for October"], ["Spam", "You've won a cruise"],
    ["Trash", "Morning Brief: a slow news day"]] as const) {
    await nav.locator(".nav-item", { hasText: new RegExp(`^${name}`) }).click();
    await expect(head).toHaveText(name);
    await expect(panel.locator("#list")).toContainText(has);
  }
  for (const [name, empty] of [["Snoozed", "Nothing snoozed"], ["Reminders", "No reminders"], ["Scheduled", "Nothing scheduled"]] as const) {
    await nav.locator(".nav-item", { hasText: new RegExp(`^${name}`) }).click();
    await expect(head).toHaveText(name);
    await expect(panel.locator("#list .empty")).toContainText(empty);
  }
  // a label (each account's, under it)
  await nav.locator(".nav-item", { hasText: "Travel" }).click();
  await expect(head).toHaveText("Travel");
  await expect(panel.locator("#list .row")).toHaveCount(2);
  // the split tabs, and "+" (a split of one's own, in settings)
  for (const name of ["Other", "News", "Notifications", "Important"]) {
    await panel.getByRole("tab", { name: new RegExp(name) }).click();
    await expect(panel.getByRole("tab", { name: new RegExp(name) })).toHaveAttribute("aria-selected", "true");
    await expect(head).toHaveText(name);
  }
  await panel.getByRole("button", { name: "Add a split" }).click();
  await expect(panel.locator("#set-splits")).toBeVisible();
  await expect(panel.getByLabel("Split name")).toBeFocused();
  // from a screen, a folder shows its list again
  await nav.locator(".nav-item", { hasText: /^Inbox/ }).click();
  await expect(panel.locator("#list")).toBeVisible();
  await expect(panel.locator("#screen")).toBeHidden();
  // the folders' button, and [
  const btn = panel.locator("#nav-btn");
  await expect(btn).toHaveAttribute("aria-expanded", "true");
  await btn.click();
  await expect(nav).toBeHidden();
  await expect(btn).toHaveAttribute("aria-expanded", "false");
  await focusList(panel);
  await page.keyboard.press("[");
  await expect(nav).toBeVisible();
});

test("Controls: a row's quick actions on hover, and Restore, Not spam and Unsnooze where they are", async ({ page }) => {
  const { panel } = await opened(page);
  const row = (t: string) => panel.locator("#list .row", { hasText: t });
  const toasts = panel.locator("#toasts");
  // star, then unstar
  await row("Design review").hover();
  await row("Design review").getByRole("button", { name: "Star (S)" }).click();
  await expect(row("Design review").locator(".end .ic[title=Starred]")).toHaveCount(1);
  await row("Design review").hover();
  await row("Design review").getByRole("button", { name: "Unstar (S)" }).click();
  await expect(row("Design review").locator(".end .ic[title=Starred]")).toHaveCount(0);
  // done: gone, and Undo in its toast brings it back
  await row("Coffee next week?").hover();
  await row("Coffee next week?").getByRole("button", { name: "Done (E)" }).click();
  await expect(row("Coffee next week?")).toHaveCount(0);
  await toasts.getByRole("button", { name: /Undo/ }).click();
  await expect(row("Coffee next week?")).toHaveCount(1);
  // snooze: its picker, a preset by its number
  await row("Coffee next week?").hover();
  await row("Coffee next week?").getByRole("button", { name: "Snooze (H)" }).click();
  await expect(panel.locator("#pop h3")).toHaveText("Snooze until");
  await page.keyboard.press("1");
  await expect(row("Coffee next week?")).toHaveCount(0);
  await panel.locator("#nav .nav-item", { hasText: /^Snoozed/ }).click();
  await row("Coffee next week?").hover();
  await row("Coffee next week?").getByRole("button", { name: "Unsnooze (Shift+H)" }).click();
  await expect(row("Coffee next week?")).toHaveCount(0);
  await panel.locator("#nav .nav-item", { hasText: /^Inbox/ }).click();
  await expect(row("Coffee next week?")).toHaveCount(1);
  // trash, then Restore from Trash
  await row("Coffee next week?").hover();
  await row("Coffee next week?").getByRole("button", { name: "Trash (#)" }).click();
  await expect(row("Coffee next week?")).toHaveCount(0);
  await panel.locator("#nav .nav-item", { hasText: /^Trash/ }).click();
  await row("Coffee next week?").hover();
  await row("Coffee next week?").getByRole("button", { name: "Restore (#)" }).click();
  await expect(row("Coffee next week?")).toHaveCount(0);
  await panel.locator("#nav .nav-item", { hasText: /^Inbox/ }).click();
  await expect(row("Coffee next week?")).toHaveCount(1);
  // spam: Not spam puts it in the inbox
  await panel.locator("#nav .nav-item", { hasText: /^Spam/ }).click();
  await row("verify your account").hover();
  await row("verify your account").getByRole("button", { name: "Not spam (!)" }).click();
  await expect(row("verify your account")).toHaveCount(0);
  await panel.locator("#nav .nav-item", { hasText: /^Inbox/ }).click();
  await expect(row("verify your account")).toHaveCount(1);
  // Done: Move to inbox
  await row("Coffee next week?").hover();
  await row("Coffee next week?").getByRole("button", { name: "Done (E)" }).click();
  await panel.locator("#nav .nav-item", { hasText: /^Done/ }).click();
  await row("Coffee next week?").hover();
  await row("Coffee next week?").getByRole("button", { name: "Move to inbox (Shift+E)" }).click();
  await expect(row("Coffee next week?")).toHaveCount(0);
});

test("Controls: a row's Mark read and Mark unread: the counts moved at once, its thread not opened", async ({ page }) => {
  const { panel, instance } = await opened(page);
  const st = (await appGet(panel, instance, "state")).counts;
  const imp = st.splits.important, inbox = st.folders.inbox;
  const tab = panel.getByRole("tab", { name: /^Important,/ });
  const inboxN = panel.locator("#nav .nav-item:not(.acct)", { hasText: /^Inbox/ }).locator(".n");
  await expect(tab.locator(".n")).toHaveText(`${imp.unread}/${imp.total}`);
  const subject = (await panel.locator("#list .row.unread .subj").first().textContent()) || "";
  const row = panel.locator("#list .row", { hasText: subject });
  // unread: Mark read
  await row.hover();
  await row.getByRole("button", { name: "Mark read (U)" }).click();
  await expect(row).not.toHaveClass(/unread/);
  await expect(tab.locator(".n")).toHaveText(`${imp.unread - 1}/${imp.total}`);
  await expect(inboxN).toHaveText(inbox.unread - 1 ? String(inbox.unread - 1) : "");
  await expect(panel.locator("#thread")).toBeHidden();
  await expect(panel.locator("#list")).toBeVisible();
  await expect(panel.locator("#toasts")).toContainText("Marked read");
  await expect.poll(async () => (await appGet(panel, instance, "state")).counts.splits.important.unread).toBe(imp.unread - 1);
  // read: Mark unread
  await row.hover();
  await row.getByRole("button", { name: "Mark unread (U)" }).click();
  await expect(row).toHaveClass(/unread/);
  await expect(tab.locator(".n")).toHaveText(`${imp.unread}/${imp.total}`);
  await expect(inboxN).toHaveText(String(inbox.unread));
  await expect(panel.locator("#thread")).toBeHidden();
  await expect.poll(async () => (await appGet(panel, instance, "state")).counts.folders.inbox.unread).toBe(inbox.unread);
  // and Undo in its toast: read again
  await panel.locator("#toasts").getByRole("button", { name: /Undo/ }).click();
  await expect(row).not.toHaveClass(/unread/);
});

test("Controls: a row drawn again under the pointer (its AI summary come) keeps its hover, and a click being made", async ({ page }) => {
  // (the list is drawn again whenever the backend tells of a change -- the AI's sorting started or done, new mail; a
  // row whose markup changed was a new node then: its quick buttons gone from under the pointer, and a click being
  // made on one lost -- CI's Firefox lost a Snooze so, when the sorting the sample reset asks for came mid-click)
  const { panel, instance } = await opened(page);
  const row = panel.locator("#list .row", { hasText: "Hiring plan for Q4" });
  await row.hover();
  const snooze = row.getByRole("button", { name: "Snooze (H)" });
  const at = (await snooze.boundingBox())!;
  await row.evaluate((n) => { (n as HTMLElement & { kept?: boolean }).kept = true; });
  await page.mouse.move(at.x + at.width / 2, at.y + at.height / 2);
  await page.mouse.down();
  await tool(page, instance, "triage", { threads: [{ id: "t-hiring", summary: "Nina wants the Q4 headcount plan by Friday" }] });
  await expect(row.locator(".snip.ai")).toHaveText("Nina wants the Q4 headcount plan by Friday");
  expect(await row.evaluate((n) => !!(n as HTMLElement & { kept?: boolean }).kept)).toBe(true);   // the same node
  expect(await snooze.isVisible()).toBe(true);                                                     // still hovered
  await page.mouse.up();
  await expect(panel.getByLabel("When, in words")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(panel.locator("#pop")).toBeHidden();
  // its listeners look it up when used: a click on the kept row opens its thread, with the cursor on it
  await row.click({ position: { x: 300, y: 20 } });
  await expect(panel.locator(".t-title h1")).toHaveText("Hiring plan for Q4");
});

test("Controls: selection -- its box, Shift and Ctrl/Cmd clicks, X -- and every button of its bar", async ({ page }) => {
  const { panel, instance } = await opened(page);
  const rows = panel.locator("#list .row");
  const bar = panel.locator(".sel-bar");
  // the box, then Shift-click: a range
  await rows.nth(0).hover();
  await rows.nth(0).locator(".check").click();
  await expect(bar.locator(".lbl")).toHaveText("1 selected");
  await rows.nth(2).click({ modifiers: ["Shift"] });
  await expect(bar.locator(".lbl")).toHaveText("3 selected");
  // Ctrl/Cmd click: one more, and off again
  await rows.nth(4).click({ modifiers: [process.platform === "darwin" ? "Meta" : "Control"] });
  await expect(bar.locator(".lbl")).toHaveText("4 selected");
  await rows.nth(4).click({ modifiers: [process.platform === "darwin" ? "Meta" : "Control"] });
  await expect(bar.locator(".lbl")).toHaveText("3 selected");
  // read / unread, both ways
  await bar.getByRole("button", { name: "Read / unread (U)" }).click();
  await expect(panel.locator("#list .row.picked.unread")).toHaveCount(0);
  await bar.getByRole("button", { name: "Read / unread (U)" }).click();
  await expect(panel.locator("#list .row.picked.unread")).toHaveCount(3);
  // label: its picker, a label put on all three
  await bar.getByRole("button", { name: "Label (L)" }).click();
  await panel.getByLabel("Label", { exact: true }).fill("Follow");
  await panel.locator("#pop .opt", { hasText: "Create “Follow”" }).click();
  await expect(panel.locator("#list .row.picked .chip.lb", { hasText: "Follow" })).toHaveCount(3);
  // clear (Esc), then X and the bar's done, snooze and trash
  await bar.getByRole("button", { name: "Clear selection (Esc)" }).click();
  await expect(bar).toHaveCount(0);
  await focusList(panel);
  await page.keyboard.press("x");
  await page.keyboard.press("j");
  await page.keyboard.press("x");
  await expect(bar.locator(".lbl")).toHaveText("2 selected");
  await page.keyboard.press("Escape");
  await expect(bar).toHaveCount(0);
  const first = await rows.nth(0).locator(".subj").textContent();
  await rows.nth(0).hover();
  await rows.nth(0).locator(".check").click();
  await bar.getByRole("button", { name: "Done (E)" }).click();
  await expect(panel.locator("#list .row", { hasText: first || "" })).toHaveCount(0);
  await rows.nth(0).hover();
  await rows.nth(0).locator(".check").click();
  await bar.getByRole("button", { name: "Snooze (H)" }).click();
  await panel.getByLabel("When, in words").fill("in 3 days");
  await page.keyboard.press("Enter");
  await expect(bar).toHaveCount(0);
  expect((await appGet(panel, instance, "state")).counts.snoozed).toBe(1);
  await rows.nth(0).hover();
  await rows.nth(0).locator(".check").click();
  await bar.getByRole("button", { name: "Trash (#)" }).click();
  await expect(bar).toHaveCount(0);
  await expect(panel.locator("#toasts")).toContainText("Moved to trash");
});

test("Controls: every single key, the G moves, and Tab from a button moving focus", async ({ page }) => {
  const { panel, instance } = await opened(page);
  const head = panel.locator(".list-head h2");
  const cur = panel.locator("#list .row.cur");
  // j k o Enter Esc
  await page.keyboard.press("j");
  await page.keyboard.press("j");
  await page.keyboard.press("k");
  const second = (await cur.locator(".subj").textContent()) || "";
  await page.keyboard.press("o");
  await expect(panel.locator(".t-title h1")).toHaveText(second);
  await page.keyboard.press("j");                           // (in a thread: the next one)
  await expect(panel.locator(".t-title h1")).not.toHaveText(second);
  await page.keyboard.press("k");
  await expect(panel.locator(".t-title h1")).toHaveText(second);
  await page.keyboard.press("Escape");
  await expect(panel.locator("#list")).toBeVisible();
  // s u U: star, unread both ways (on the current row)
  await page.keyboard.press("s");
  await expect(cur.locator(".end .ic[title=Starred]")).toHaveCount(1);
  await page.keyboard.press("s");
  await expect(cur.locator(".end .ic[title=Starred]")).toHaveCount(0);
  const wasUnread = await cur.evaluate((n) => n.classList.contains("unread"));
  await page.keyboard.press("u");
  await expect(cur).toHaveClass(wasUnread ? /^(?!.*unread)/ : /unread/);
  await page.keyboard.press("Shift+U");
  await expect(cur).toHaveClass(wasUnread ? /unread/ : /^(?!.*unread)/);
  // l v: the label and move pickers, Esc closes them
  await page.keyboard.press("l");
  await expect(panel.locator("#pop h3")).toHaveText("Label");
  await page.keyboard.press("Escape");
  await expect(panel.locator("#pop")).toBeHidden();
  await page.keyboard.press("v");
  await expect(panel.locator("#pop h3")).toHaveText("Move to");
  await page.keyboard.press("Escape");
  // e, z; # (trash) then # in Trash (restore); ! then ! in Spam (not spam); h, then Shift+H in Snoozed
  const subj = (await cur.locator(".subj").textContent()) || "";
  const there = panel.locator("#list .row", { hasText: subj });
  await page.keyboard.press("e");
  await expect(there).toHaveCount(0);
  await page.keyboard.press("z");
  await expect(there).toHaveCount(1);
  for (const [key, folder] of [["#", "t"], ["!", "!"]] as const) {
    await panel.locator("#list .row", { hasText: subj }).click({ modifiers: [process.platform === "darwin" ? "Meta" : "Control"] });
    await page.keyboard.press("Escape");
    await focusList(panel);
    await panel.locator("#list .row", { hasText: subj }).hover();
    const i = await panel.locator("#list .row").evaluateAll((rs, s) => rs.findIndex((r) => r.textContent!.includes(s)), subj);
    for (let k = 0; k < 30; k++) await page.keyboard.press("k");
    for (let k = 0; k < i; k++) await page.keyboard.press("j");
    await page.keyboard.press(key);
    await expect(there).toHaveCount(0);
    if (folder === "t") await panel.locator("#nav .nav-item", { hasText: /^Trash/ }).click();
    else { await page.keyboard.press("g"); await page.keyboard.press("!"); }
    await expect(head).toHaveText(folder === "t" ? "Trash" : "Spam");
    await focusList(panel);
    const j = await panel.locator("#list .row").evaluateAll((rs, s) => rs.findIndex((r) => r.textContent!.includes(s)), subj);
    for (let k = 0; k < j; k++) await page.keyboard.press("j");
    await page.keyboard.press(key);
    await expect(there).toHaveCount(0);
    await page.keyboard.press("g");
    await page.keyboard.press("i");
    await expect(head).toHaveText("Inbox");
    await expect(there).toHaveCount(1);
  }
  // the G moves
  for (const [k, name] of [["s", "Starred"], ["t", "Sent"], ["d", "Drafts"], ["e", "Done"], ["h", "Snoozed"], ["!", "Spam"], ["i", "Inbox"]]) {
    await page.keyboard.press("g");
    await page.keyboard.press(k);
    await expect(head).toHaveText(name);
  }
  // Tab / Shift+Tab: the splits (from the list), and Tab from a button: focus moves on
  await panel.getByRole("tab", { name: /Important/ }).click();
  await focusList(panel);
  await page.keyboard.press("Tab");
  await expect(head).toHaveText("Other");
  await page.keyboard.press("Shift+Tab");
  await expect(head).toHaveText("Important");
  await panel.locator("#search-btn").focus();
  await page.keyboard.press("Tab");
  await expect(head).toHaveText("Important");
  // (WebKit, as Safari on macOS, moves Tab to text fields only unless Full Keyboard Access is on: there, Tab is the
  // page's own and only the split staying put is checked)
  if (!test.info().project.name.startsWith("webkit")) await expect(panel.locator("#ask-btn")).toBeFocused();
  // Enter on a focused button presses it (not the list's Enter)
  await panel.locator("#settings-btn").focus();
  await page.keyboard.press("Enter");
  await expect(panel.locator("#screen h2", { hasText: "Settings" })).toBeVisible();
  await page.keyboard.press("Escape");
  // / c ? open search, compose and Ask AI
  await focusList(panel);
  await page.keyboard.press("/");
  await expect(panel.getByRole("searchbox", { name: "Search mail" })).toBeFocused();
  await page.keyboard.press("Escape");
  await focusList(panel);
  await page.keyboard.press("c");
  await expect(panel.locator("#compose")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(panel.locator("#compose")).toBeHidden();
  await focusList(panel);
  await page.keyboard.press("Shift+?");
  await expect(panel.locator("#askpane")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(panel.locator("#askpane")).toBeHidden();
  expect((await appGet(panel, instance, "state")).counts.splits.important.total).toBeGreaterThan(0);
  void modKey;
});

test("Controls: narrow -- the folders over the list, closed by a click beside them or by picking one", async ({ page }) => {
  await page.setViewportSize({ width: 800, height: 900 });
  const { panel } = await opened(page);
  const nav = panel.locator("#nav");
  if (await nav.isVisible()) await panel.locator("#nav-btn").click();
  await expect(nav).toBeHidden();
  await panel.locator("#nav-btn").click();
  await expect(nav).toBeVisible();
  await panel.locator("#list .row").last().click({ position: { x: 30, y: 10 }, force: true });
  await expect(nav).toBeHidden();
  await panel.locator("#nav-btn").click();
  await nav.locator(".nav-item", { hasText: /^Starred/ }).click();
  await expect(nav).toBeHidden();
  await expect(panel.locator(".list-head h2")).toHaveText("Starred");
});
