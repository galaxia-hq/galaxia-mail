// Every control of the compose box: To with its suggestions (keys and mouse), a chip's remove and Backspace, a pasted
// list, Cc Bcc, Subject; the toolbar (bold, italic, link, lists) and its keys; attach and remove a file; send later
// (and back to now), remind me (typed); Write with AI -- what to write, each quick change, its Cancel and Cmd/Ctrl+J --
// answered by the app's agent with its tool; the draft kept in Drafts when closed, opened from there and discarded;
// Esc from any field; and a scheduled message taken back with Edit.
import { expect, modKey, test } from "./galaxia/test";
import { alone } from "./galaxia/app-panels";
import { appGet, asked, focusList, opened, tool } from "./mail";

test.afterEach(async ({ page }) => {
  await alone(page, "mail", false);
});

test("Compose: recipients, Cc Bcc, subject, the toolbar, a file, send later and remind me", async ({ page }) => {
  const { panel, instance } = await opened(page);
  const mod = await modKey(page);
  await page.keyboard.press("c");
  const c = panel.locator("#compose");
  const to = c.getByLabel("To", { exact: true });
  await expect(to).toBeFocused();
  // a suggestion by keys: typed, Down, Enter
  await page.keyboard.type("pri");
  await expect(c.locator(".suggest button").first()).toContainText("Priya Raman");
  await page.keyboard.press("Enter");
  await expect(c.locator(".pchip")).toHaveText([/Priya Raman/]);
  // typed in full, then a comma; Backspace takes the last off; a chip's x takes it off
  await page.keyboard.type("sam.ortiz@example.org,");
  await expect(c.locator(".pchip")).toHaveCount(2);
  await page.keyboard.press("Backspace");
  await expect(c.locator(".pchip")).toHaveCount(1);
  await c.getByRole("button", { name: "Remove Priya Raman" }).click();
  await expect(c.locator(".pchip")).toHaveCount(0);
  // a pasted list
  await to.evaluate((n) => {
    const dt = new DataTransfer();
    dt.setData("text/plain", "Leo Park <leo@lumen-studio.example>, nina.okafor@northwind.example");
    const ev = new Event("paste", { bubbles: true, cancelable: true });   // (a paste as each engine hands it on)
    Object.defineProperty(ev, "clipboardData", { value: dt });
    n.dispatchEvent(ev);
  });
  await expect(c.locator(".pchip")).toHaveText([/Leo Park/, /nina.okafor/]);
  // Cc Bcc
  await c.getByRole("button", { name: "Cc Bcc" }).click();
  await c.getByLabel("Cc", { exact: true }).fill("maya.chen@northwind.example");
  await c.getByLabel("Bcc", { exact: true }).fill("dana@harborlegal.example");
  await c.getByLabel("Subject").click();
  await expect(c.locator(".pchip")).toHaveCount(4);
  await c.getByLabel("Subject").fill("Prints for the offsite");
  // the editor and its toolbar
  const ed = c.locator(".editor");
  await ed.click();
  await page.keyboard.type("Hello ");
  await c.getByRole("button", { name: /^Bold/ }).click();
  await page.keyboard.type("bold");
  await c.getByRole("button", { name: /^Bold/ }).click();
  await page.keyboard.type(" and ");
  await page.keyboard.press(`${mod}+i`);
  await page.keyboard.type("italic");
  await page.keyboard.press(`${mod}+i`);
  await expect(ed.locator("b")).toHaveText("bold");
  await expect(ed.locator("i")).toHaveText("italic");
  await page.keyboard.press("Enter");
  await c.getByRole("button", { name: "Bulleted list" }).click();
  await page.keyboard.type("one");
  await expect(ed.locator("ul li")).toHaveText(["one"]);
  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter");                    // (an empty item: out of the list)
  await c.getByRole("button", { name: "Numbered list" }).click();
  await page.keyboard.type("first");
  await expect(ed.locator("ol li")).toHaveText(["first"]);
  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter");
  await page.keyboard.type("Prints: ");
  await c.getByRole("button", { name: "Link" }).click();
  await panel.getByLabel("Link address").fill("https://example.org/prints");
  await page.keyboard.press("Enter");
  await expect(ed.locator("a")).toHaveAttribute("href", "https://example.org/prints");
  // a file attached, and taken off
  await c.locator("input[type=file]").setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("Bring the prints.") });
  await expect(c.locator(".c-atts .pchip")).toHaveText([/notes\.txt/]);
  await c.getByRole("button", { name: "Remove notes.txt" }).click();
  await expect(c.locator(".c-atts")).toHaveCount(0);
  await c.locator("input[type=file]").setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("Bring the prints.") });
  // send later: picked, and back to now
  await c.getByRole("button", { name: "Send later" }).click();
  await expect(panel.locator("#pop h3")).toHaveText("Send later");
  await page.keyboard.press("1");
  await expect(c.locator(".c-note").first()).toContainText("Sends ");
  await expect(c.locator(".c-foot .btn.primary")).toHaveAccessibleName(/^Send /);
  await c.getByRole("button", { name: "Send now instead" }).click();
  await expect(c.locator(".c-note")).toHaveCount(0);
  // remind me: typed
  await c.getByRole("button", { name: "Remind me if no reply" }).click();
  await page.keyboard.type("4");
  await expect(panel.locator("#pop .opt").first()).toHaveText("4 days");
  await page.keyboard.press("Enter");
  await expect(c.locator(".c-note")).toContainText("4d");
  // sent (undo off): with its file, from the default account, a reminder kept
  await appGetPost(panel, instance);
  await page.keyboard.press(`${mod}+Enter`);
  await expect(panel.locator("#toasts")).toContainText("Sent", { timeout: 15_000 });
  const sent = (await appGet(panel, instance, "list?view=sent")).rows.find((r: { subject: string }) => r.subject === "Prints for the offsite");
  const t = await appGet(panel, instance, `thread?id=${sent.id}`);
  const m = t.thread.messages[0];
  expect([m.to.length, m.cc.length, m.attachments.map((a: { name: string }) => a.name)]).toEqual([2, 1, ["notes.txt"]]);
  expect(t.thread.reminder).toBeTruthy();
});

async function appGetPost(panel: import("@playwright/test").FrameLocator, instance: string) {
  const { appPost } = await import("./mail");
  await appPost(panel, instance, "settings", { undo_seconds: 0 });
}

test("Compose: Write with AI -- what to write, each quick change, Cancel, and Cmd/Ctrl+J", async ({ page }) => {
  const { panel, instance } = await opened(page);
  const mod = await modKey(page);
  await panel.locator("#list .row", { hasText: "Coffee next week?" }).click();
  await panel.locator(".reply-box").click();
  const c = panel.locator(".compose.inline");
  const ai = c.getByRole("button", { name: /^Write with AI/ });
  await expect(ai.locator("img.gx")).toHaveAttribute("src", "galaxia.svg");
  await ai.click();
  await expect(ai).toHaveAttribute("aria-pressed", "true");
  const what = c.getByLabel("What to write");
  await expect(what).toBeFocused();
  const rid = await asked(page, "ai/write", async () => { await what.fill("yes to Tuesday at 9"); await what.press("Enter"); });
  await expect(c.locator(".ai-working")).toContainText("Writing in your voice");
  await tool(page, instance, "write", { request: rid, text: "Hi Sam,\n\nTuesday at 9 works. See you then!\n\nJordan" });
  await expect(c.locator(".editor")).toContainText("Tuesday at 9 works");
  await expect(c.locator(".ai-row .changes button")).toHaveText(["Shorter", "Friendlier", "More formal", "Fix grammar"]);
  for (const [name, text] of [["Shorter", "Tuesday 9 works!"], ["Friendlier", "Tuesday at 9 is perfect, can't wait!"],
    ["More formal", "Tuesday at 9:00 suits me well."], ["Fix grammar", "Tuesday at 9 works."]]) {
    const r = await asked(page, "ai/write", () => c.locator(".ai-row .changes button", { hasText: name }).click());
    await tool(page, instance, "write", { request: r, text });
    await expect(c.locator(".editor")).toHaveText(text);
  }
  // Cancel while it writes: the box as it was, nothing put in later
  const r2 = await asked(page, "ai/write", async () => { await c.getByLabel("What to write").fill("decline politely"); await c.getByLabel("What to write").press("Enter"); });
  await c.locator(".ai-working").getByRole("button", { name: "Cancel" }).click();
  await expect(c.locator(".ai-working")).toHaveCount(0);
  await tool(page, instance, "write", { request: r2, text: "Sorry, I can't." });
  await expect(c.locator(".editor")).toHaveText("Tuesday at 9 works.");
  // Cmd/Ctrl+J from the editor: the row shown (its field focused); Esc in it hides it; Cmd/Ctrl+J again: shown, hidden
  await expect(c.locator(".ai-row")).toHaveCount(0);
  await c.locator(".editor").click();
  await page.keyboard.press(`${mod}+j`);
  await expect(c.getByLabel("What to write")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(c.locator(".ai-row")).toHaveCount(0);
  await expect(c.locator(".editor")).toBeFocused();
  await page.keyboard.press(`${mod}+j`);
  await expect(c.locator(".ai-row")).toHaveCount(1);
  await c.locator(".editor").click();
  await page.keyboard.press(`${mod}+j`);
  await expect(c.locator(".ai-row")).toHaveCount(0);
  // off in settings: its button gone
  await panel.locator("#settings-btn").click();
  await panel.getByRole("switch", { name: "Write with AI" }).click();
  await panel.locator("#settings-btn").click();
  await focusList(panel);
  await page.keyboard.press("c");
  await expect(panel.locator("#compose").getByRole("button", { name: /^Write with AI/ })).toHaveCount(0);
});

test("Compose: a draft kept when closed, opened from Drafts and discarded; Esc from any field; a scheduled message taken back", async ({ page }) => {
  const { panel, instance } = await opened(page);
  await page.keyboard.press("c");
  const c = panel.locator("#compose");
  await c.getByLabel("To", { exact: true }).fill("leo@lumen-studio.example");
  await c.getByLabel("Subject").fill("Draft for later");
  await c.locator(".editor").click();
  await page.keyboard.type("A first line.");
  await expect(c.locator(".saved")).toHaveText("Saved to Drafts", { timeout: 10_000 });
  await c.getByRole("button", { name: "Close (Esc)" }).click();
  await expect(c).toBeHidden();
  await panel.locator("#nav .nav-item", { hasText: /^Drafts/ }).click();
  await panel.locator("#list .row", { hasText: "Draft for later" }).click();
  await expect(c).toBeVisible();
  await expect(c.locator(".editor")).toContainText("A first line.");
  await c.getByRole("button", { name: "Discard draft" }).click();
  await expect(panel.locator("#toasts")).toContainText("Draft discarded.");
  await panel.locator("#nav .nav-item", { hasText: /^Inbox/ }).click();
  await panel.locator("#nav .nav-item", { hasText: /^Drafts/ }).click();
  await expect(panel.locator("#list .row", { hasText: "Draft for later" })).toHaveCount(0);
  // Esc from the Subject field closes it
  await focusList(panel);
  await page.keyboard.press("c");
  await c.getByLabel("Subject").click();
  await page.keyboard.press("Escape");
  await expect(c).toBeHidden();
  // send later, then Scheduled: Edit takes it back into a compose box
  await focusList(panel);
  await page.keyboard.press("c");
  await c.getByLabel("To", { exact: true }).fill("leo@lumen-studio.example");
  await c.getByLabel("Subject").fill("Monday note");
  await c.locator(".editor").click();
  await page.keyboard.type("For Monday.");
  await c.getByRole("button", { name: "Send later" }).click();
  await page.keyboard.press("3");
  await c.locator(".c-foot .btn.primary").click();
  await expect(panel.locator("#toasts")).toContainText("Scheduled for");
  await panel.locator("#nav .nav-item", { hasText: /^Scheduled/ }).click();
  const row = panel.locator("#list .row", { hasText: "Monday note" });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: "Edit" }).click();
  await expect(c.locator(".editor")).toContainText("For Monday.");
  await expect(panel.locator("#toasts")).toContainText("Unscheduled");
  await expect(panel.locator("#list .row", { hasText: "Monday note" })).toHaveCount(0);
  expect((await appGet(panel, instance, "state")).counts.scheduled).toBe(0);
});

test("Compose: an address typed and Send pressed straight away -- the address is sent to", async ({ page }) => {
  const { panel, instance } = await opened(page, { undo_seconds: 0 });
  await page.keyboard.press("c");
  const c = panel.locator("#compose");
  await c.getByLabel("Subject").fill("Straight away");
  await c.locator(".editor").click();
  await page.keyboard.type("Hello.");
  await c.getByLabel("To", { exact: true }).fill("leo@lumen-studio.example");
  await c.locator(".c-foot .btn.primary").click();               // (from the To field, before it made a chip)
  await expect(panel.locator("#toasts")).toContainText("Sent", { timeout: 15_000 });
  const sent = (await appGet(panel, instance, "list?view=sent")).rows.find((r: { subject: string }) => r.subject === "Straight away");
  expect(sent).toBeTruthy();
});

test("Compose: focused as C, R, A or F opens it -- a key typed straight after is the box's, not a list key", async ({ page }) => {
  // (its focus was left to a timer, which a busy page runs after keys already typed: "leo" typed after C opened the
  // label picker, and Esc after R closed the thread instead of the reply. Here the key is sent and the focus read in
  // one turn, as a page too busy for the timer has it.)
  const { panel } = await opened(page);
  const press = (key: string) => panel.locator("body").evaluate((_, k) => {
    (document.activeElement || document.body).dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }));
    const now = document.activeElement;
    return now ? now.getAttribute("aria-label") || now.tagName : "";
  }, key);
  expect(await press("c")).toBe("To");
  await page.keyboard.press("Escape");
  await expect(panel.locator("#compose")).toBeHidden();
  await panel.locator("#list .row", { hasText: "Q3 budget" }).click();
  await expect(panel.locator(".reply-box")).toBeVisible();
  const inline = panel.locator(".compose.inline");
  for (const [key, mode] of [["r", "Reply"], ["a", "Reply all"], ["f", "Forward"]]) {
    await panel.locator(".t-title h1").click();
    expect(await press(key)).toBe("Message");
    await expect(inline.locator(".c-head")).toHaveText(new RegExp(`^${mode}`));
    await page.keyboard.press("Escape");
    await expect(inline).toHaveCount(0);
    await expect(panel.locator(".t-title h1")).toBeVisible();        // (the reply closed, its thread still open)
  }
});
