// Mail with two accounts (the sample's work and personal mailboxes): All inboxes and each account, switched by the
// folders, Ctrl+digits and the palette; each row's account; each account's labels; the From picker's defaults and a
// message sent from the other account; and the Accounts settings: a name, a colour, a signature, the default, an
// account added and removed.
import { expect, modKey, test } from "./galaxia/test";
import { alone } from "./galaxia/app-panels";
import { appGet, appPost, focusList, opened } from "./mail";

test.afterEach(async ({ page }) => {
  await alone(page, "mail", false);
});

test("Accounts: All inboxes and each account, by the folders, Ctrl+digits and the palette", async ({ page }) => {
  const { panel } = await opened(page);
  const nav = panel.locator("#nav");
  const list = panel.locator("#list");
  const acctItem = (key: string) => nav.locator(`.nav-item.acct[data-account="${key}"]`);
  await expect(nav.locator(".nav-item.acct")).toHaveText([/All inboxes/, /Work/, /Personal/]);
  await expect(acctItem("all")).toHaveAttribute("aria-current", "true");
  // All inboxes: both accounts' mail, each row with its account's dot; the splits across accounts
  await expect(list).toContainText("Sunday dinner at Mom's?");
  await expect(list.locator(".row", { hasText: "Sunday dinner" }).locator(".acct-ic")).toHaveAttribute("title", "Personal");
  await expect(list.locator(".row", { hasText: "Q3 budget" }).locator(".acct-ic")).toHaveAttribute("title", "Work");
  await expect(panel.getByRole("tab", { name: /Important/ })).toContainText("8");
  // each account's labels under it
  await expect(nav.locator(".nav-sub")).toHaveText(["Work", "Personal"]);

  // a click: one account
  await acctItem("a2").click();
  await expect(acctItem("a2")).toHaveAttribute("aria-current", "true");
  await expect(list).not.toContainText("Q3 budget");
  await expect(list).toContainText("Sunday dinner at Mom's?");
  await expect(list.locator(".acct-ic")).toHaveCount(0);
  await expect(panel.getByRole("tab", { name: /Important/ })).toContainText("2");
  await expect(nav.locator(".nav-sub")).toHaveText(["Personal"]);
  await nav.locator(".nav-item", { hasText: "Family" }).click();
  await expect(panel.locator(".list-head h2")).toHaveText("Family");
  await expect(list.locator(".row")).toHaveText([/Sunday dinner/]);

  // Ctrl+1: the first account; Ctrl+0: All inboxes
  await focusList(panel);
  await page.keyboard.press("Control+1");
  await expect(acctItem("a1")).toHaveAttribute("aria-current", "true");
  await expect(panel.locator(".list-head h2")).toHaveText("Important");
  await expect(list).toContainText("Q3 budget");
  await expect(list).not.toContainText("Sunday dinner");
  await page.keyboard.press("Control+0");
  await expect(acctItem("all")).toHaveAttribute("aria-current", "true");
  await expect(list).toContainText("Sunday dinner");

  // the palette: Switch to <account>, with its key
  await page.keyboard.press(`${await modKey(page)}+k`);
  await page.keyboard.type("switch to pers");
  await expect(panel.locator("#palette .cmd").first()).toContainText("Switch to Personal");
  await expect(panel.locator("#palette .cmd").first().locator("kbd")).toHaveText("Ctrl 2");
  await page.keyboard.press("Enter");
  await expect(acctItem("a2")).toHaveAttribute("aria-current", "true");
  // what is in view is kept: the panel drawn again (the page reloaded) is on the same account
  await page.reload();
  await expect(panel.locator('#nav .nav-item.acct[data-account="a2"]')).toHaveAttribute("aria-current", "true");
  await expect(panel.locator("#list")).toContainText("Sunday dinner");
});

test("Accounts: the From picker -- a reply from its thread's account and address, a new message from the account in view", async ({ page }) => {
  const { panel, instance } = await opened(page, { undo_seconds: 0 });
  const list = panel.locator("#list");
  // a reply to mail sent to hiring@: from that address
  await list.locator(".row", { hasText: "Following up on my application" }).click();
  await page.keyboard.press("r");
  const from = panel.locator(".compose .from-sel");
  await expect(from.locator("option:checked")).toHaveText("Northwind Hiring <hiring@northwind.example>");
  await expect(from.locator("optgroup")).toHaveCount(2);
  await page.keyboard.press("Escape");
  await page.keyboard.press("Escape");
  // a reply in the personal account: from it
  await list.locator(".row", { hasText: "Sunday dinner" }).click();
  await panel.locator(".reply-box").click();
  await expect(from.locator("option:checked")).toHaveText("Jordan Lee <jordan.lee@inbox.example>");
  await expect(panel.locator(".compose .c-field.from .adot")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.keyboard.press("Escape");
  // a new message: from the default (work) in All inboxes, from the account in view otherwise
  await focusList(panel);
  await page.keyboard.press("c");
  await expect(panel.locator("#compose .from-sel option:checked")).toHaveText("Jordan Lee <jordan@northwind.example>");
  await page.keyboard.press("Escape");
  await panel.locator('.nav-item.acct[data-account="a2"]').click();
  await focusList(panel);
  await page.keyboard.press("c");
  const compose = panel.locator("#compose");
  await expect(compose.locator(".from-sel option:checked")).toHaveText("Jordan Lee <jordan.lee@inbox.example>");
  // From changed to the work account's other address, and sent: in work's Sent, from that address
  await compose.locator(".from-sel").selectOption({ label: "Northwind Hiring <hiring@northwind.example>" });
  await compose.getByLabel("To", { exact: true }).fill("aiko.tanaka@example.net");
  await compose.getByLabel("Subject").fill("Next steps");
  await compose.locator(".editor").click();
  await page.keyboard.type("Thanks, Aiko!");
  await compose.getByRole("button", { name: "Send", exact: true }).click();
  await expect(panel.locator("#toasts")).toContainText("Sent", { timeout: 15_000 });
  const sent = await appGet(panel, instance, "list?view=sent&account=a1");
  const row = sent.rows.find((r: { subject: string }) => r.subject === "Next steps");
  expect(row && row.account).toBe("a1");
  const t = await appGet(panel, instance, `thread?id=${row.id}`);
  expect(t.thread.messages[0].from.address).toBe("hiring@northwind.example");
});

test("Accounts: settings -- a name, a colour, a signature, the default, an account added and removed", async ({ page }) => {
  const { panel, instance } = await opened(page);
  await panel.locator("#settings-btn").click();
  const card = panel.locator("#set-accounts");
  await expect(card.locator(".acct-row")).toHaveCount(2);
  const personal = card.locator('.acct-row[data-account="a2"]');
  // a name: in the folders
  await personal.locator(".acct-name").fill("Home");
  await personal.locator(".acct-name").press("Enter");
  await personal.locator(".acct-name").blur();
  await expect(panel.locator('#nav .nav-item.acct[data-account="a2"]')).toContainText("Home");
  // a colour
  await personal.getByRole("radio", { name: "Green" }).click();
  await expect(card.locator('.acct-row[data-account="a2"]').getByRole("radio", { name: "Green" })).toHaveAttribute("aria-checked", "true");
  await expect(panel.locator('#nav .nav-item.acct[data-account="a2"] .adot')).toHaveAttribute("style", /#188038/);
  // a signature: under what is written from it
  await card.locator('.acct-row[data-account="a2"] .sig-box').fill("Jordan, at home");
  await card.locator('.acct-row[data-account="a2"] .sig-box').blur();
  await expect(panel.locator("#toasts")).toContainText("Signature saved.");
  // the default
  await card.locator('.acct-row[data-account="a2"]').getByRole("radio", { name: "Make default" }).click();
  await expect(card.locator('.acct-row[data-account="a2"]').getByRole("radio", { name: "Default" })).toHaveAttribute("aria-checked", "true");
  expect((await appGet(panel, instance, "setup")).default).toBe("a2");
  await page.keyboard.press("Escape");
  await focusList(panel);
  await page.keyboard.press("c");
  await expect(panel.locator("#compose .from-sel option:checked")).toHaveText("Jordan Lee <jordan.lee@inbox.example>");
  await expect(panel.locator("#compose .sig")).toHaveText("Jordan, at home");
  await page.keyboard.press("Escape");

  // an account added (the sample's next made-up one), then removed -- asked first, and cancelled once
  await panel.locator("#settings-btn").click();
  await card.getByRole("button", { name: "Add a sample account" }).click();
  await expect(panel.locator("#toasts")).toContainText("Added Fernwood");
  await expect(card.locator(".acct-row")).toHaveCount(3);
  await expect(card.getByRole("button", { name: "Add a sample account" })).toHaveCount(0);
  await expect(panel.locator("#nav .nav-item.acct")).toHaveText([/All inboxes/, /Work/, /Home/, /Fernwood/]);
  const side = card.locator('.acct-row[data-account="a3"]');
  await side.getByRole("button", { name: "Remove jordan@fernwood.example" }).click();
  await expect(side.locator(".acct-confirm")).toContainText("Remove jordan@fernwood.example from Mail?");
  await side.locator(".acct-confirm").getByRole("button", { name: "Cancel" }).click();
  await expect(card.locator(".acct-confirm")).toHaveCount(0);
  await side.getByRole("button", { name: "Remove jordan@fernwood.example" }).click();
  await side.locator(".acct-confirm").getByRole("button", { name: "Remove" }).click();
  await expect(panel.locator("#toasts")).toContainText("Removed jordan@fernwood.example.");
  await expect(card.locator(".acct-row")).toHaveCount(2);
  await expect(panel.locator("#nav .nav-item.acct")).toHaveCount(3);
  const state = await appPost(panel, instance, "settings", {});
  expect(state.settings).toBeTruthy();
});
