// Every control of the settings, the command palette (Cmd/Ctrl+K), search and Ask AI, and the minimized form: each AI
// switch, "Also sort older mail" (a period, its progress as the AI sorts, Off), the summaries-in-the-list switch, undo
// send, telling agents, pictures, notifications, VIPs added and removed,
// a split added and removed, Back and Esc; the palette's keys, its mouse, its "Ask AI" line and every command it lists
// run once; search with its recent searches, Esc and Down; Ask AI's button, its suggestions, an answer with its sources
// (the app's agent answering with its tool), its close; and Mail minimized to its small form and back.
import { expect, modKey, test } from "./galaxia/test";
import { alone } from "./galaxia/app-panels";
import { appGet, asked, focusList, opened, tool } from "./mail";
import { CLAUDE, GATHERER, openActor } from "./galaxia/home";

test.afterEach(async ({ page }) => {
  await alone(page, "mail", false);
});

test("Settings: every switch and choice kept, VIPs, splits, Back and Esc", async ({ page }) => {
  const { panel, instance } = await opened(page);
  const set = async () => (await appGet(panel, instance, "state")).settings;
  await panel.locator("#settings-btn").click();
  const scr = panel.locator("#screen");
  // each AI switch: off, kept, on again
  for (const [name, key] of [["Sort into splits and mark", "labels"], ["Summaries", "summaries"], ["Instant replies", "replies"],
    ["Write with AI", "write"], ["Ask AI", "ask"], ["Follow-up drafts", "autodrafts"]]) {
    const sw = scr.getByRole("switch", { name, exact: true });
    await expect(sw).toHaveAttribute("aria-checked", "true");
    await sw.click();
    await expect(scr.getByRole("switch", { name, exact: true })).toHaveAttribute("aria-checked", "false");
    expect((await set()).ai[key]).toBe(false);
    if (key === "ask") await expect(panel.locator("#ask-btn")).toBeHidden();
    await scr.getByRole("switch", { name, exact: true }).click();
    await expect(scr.getByRole("switch", { name, exact: true })).toHaveAttribute("aria-checked", "true");
  }
  await expect(panel.locator("#ask-btn")).toBeVisible();
  for (const name of ["Summaries in the list", "Notifications"]) {
    await scr.getByRole("switch", { name }).click();
    await expect(scr.getByRole("switch", { name })).toHaveAttribute("aria-checked", "false");
  }
  expect([(await set()).summary_in_list, (await set()).notify]).toEqual([false, false]);
  // the choices
  await scr.getByLabel("Undo send").selectOption("30");
  await scr.getByLabel("Tell agents").selectOption("all");
  await scr.getByLabel("Pictures").selectOption("always");
  await expect.poll(async () => { const s = await set(); return [s.undo_seconds, s.tell_agents, s.images]; }).toEqual([30, "all", "always"]);
  // VIPs: added by Enter, taken off by their x
  await scr.getByLabel("Add a VIP").fill("sam.ortiz@example.org");
  await scr.getByLabel("Add a VIP").press("Enter");
  await expect(scr.locator(".vips .pchip")).toHaveText(["sam.ortiz@example.org"]);
  await scr.getByRole("button", { name: "Remove sam.ortiz@example.org" }).click();
  await expect(scr.locator(".vips .pchip")).toHaveCount(0);
  // a split: added (a tab), removed
  await scr.getByLabel("Split name").fill("Lumen");
  await scr.getByLabel("Takes mail by").selectOption("domain");
  await scr.getByLabel("Which mail").fill("lumen-studio.example");
  await scr.getByRole("button", { name: "Add", exact: true }).click();
  await expect(panel.getByRole("tab", { name: /Lumen/ })).toBeVisible();
  await scr.getByRole("button", { name: "Remove the split Lumen" }).click();
  await expect(panel.getByRole("tab", { name: /Lumen/ })).toHaveCount(0);
  // Back, and Esc; the settings button closes them too
  await scr.getByRole("button", { name: "Back (Esc)" }).click();
  await expect(scr).toBeHidden();
  await panel.locator("#settings-btn").click();
  await expect(scr).toBeVisible();
  await panel.locator("#settings-btn").click();
  await expect(scr).toBeHidden();
  await panel.locator("#settings-btn").click();
  await scr.locator("h2").click();
  await page.keyboard.press("Escape");
  await expect(scr).toBeHidden();
  await expect(panel.locator("#list")).toBeVisible();
});

test("Settings: Also sort older mail -- a period, how far it is as the AI sorts, Off", async ({ page }) => {
  test.setTimeout(60_000); // (the period's inbox is listed on the backend's tick, every 5 s)
  const { panel, instance } = await opened(page);
  await panel.locator("#settings-btn").click();
  const scr = panel.locator("#screen");
  const older = scr.getByLabel("Also sort older mail");
  const line = scr.locator("#older-progress");
  await expect(older).toHaveValue("off");
  await expect(line).toBeHidden();
  await expect(scr.getByText("one AI request per 25 conversations")).toBeVisible();
  await older.selectOption("2weeks");
  await expect.poll(async () => (await appGet(panel, instance, "state")).settings.sort_older).toBe("2weeks");
  // listed a page a tick (each account), then how far it is: none sorted yet (the agent's asks are held here)
  await expect(line).toHaveText(/^Sorting older mail: 0 of (\d+) · about \d+ AI requests? to go$/, { timeout: 30_000 });
  const total = Number((await line.textContent())!.match(/of (\d+)/)![1]);
  expect(total).toBeGreaterThan(1);
  // the AI sorts one (its tool, as the agent calls it): one more done
  await tool(page, instance, "triage", { threads: [{ id: "t-budget", split: "important" }] });
  await expect(line).toHaveText(new RegExp(`^Sorting older mail: 1 of ${total} `));
  // Off: stopped, nothing said
  await older.selectOption("off");
  await expect(line).toBeHidden();
  expect((await appGet(panel, instance, "state")).older).toMatchObject({ period: "off", total: 0 });
});

test("Palette: its keys and mouse, Ask AI from it, and every command it lists run once", async ({ page }) => {
  // (some 50 commands, each run from the palette after the list is put back as it was: about 1 s each on CI's Linux
  // runners, against 0.3 s on a Mac -- more than the 30 s a test has by default, which CI ran out of partway through)
  test.setTimeout(120_000);
  const { panel } = await opened(page);
  const mod = await modKey(page);
  const pal = panel.locator("#palette");
  await page.keyboard.press(`${mod}+k`);
  await expect(pal).toBeVisible();
  await expect(pal.getByLabel("Command")).toBeFocused();
  // Down/Up move, Enter runs; a click runs; Esc and Cmd/Ctrl+K close; a click beside it closes
  await page.keyboard.type("go to");
  await page.keyboard.press("ArrowDown");
  await expect(pal.locator(".cmd").nth(1)).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("ArrowUp");
  await expect(pal.locator(".cmd").nth(0)).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("Escape");
  await expect(pal).toBeHidden();
  await page.keyboard.press(`${mod}+k`);
  await page.keyboard.press(`${mod}+k`);
  await expect(pal).toBeHidden();
  await page.keyboard.press(`${mod}+k`);
  await pal.click({ position: { x: 5, y: 5 } });
  await expect(pal).toBeHidden();
  await page.keyboard.press(`${mod}+k`);
  await page.keyboard.type("starred");
  await pal.locator(".cmd", { hasText: "Go to Starred" }).click();
  await expect(panel.locator(".list-head h2")).toHaveText("Starred");
  // a question typed: its last line asks AI (with Galaxia's mark)
  await focusList(panel);
  await page.keyboard.press(`${mod}+k`);
  await page.keyboard.type("when is my flight");
  const askLine = pal.locator(".cmd.ask", { hasText: "Ask AI: “when is my flight”" });
  await expect(askLine.locator("img.gx")).toBeVisible();
  await askLine.click();
  await expect(panel.locator("#askpane .ask-q")).toHaveText("when is my flight");
  await panel.locator("#askpane").getByRole("button", { name: "Close (Esc)" }).click();
  // every command listed (with a thread under the cursor), each run once from the palette
  await panel.locator("#nav .nav-item", { hasText: /^Inbox/ }).click();
  await focusList(panel);
  await page.keyboard.press(`${mod}+k`);
  const names = await pal.locator(".cmd .nm").allTextContents();
  await page.keyboard.press("Escape");
  expect(names.length).toBeGreaterThan(40);
  const reset = async () => {      // (back to the inbox's list: whatever the last command opened, closed)
    for (let i = 0; i < 4; i++) {
      const open = panel.locator("#pop:not([hidden]) input, #compose:not([hidden]) .editor, #askpane:not([hidden]) input, #viewer:not([hidden]) button");
      if (!(await open.count())) break;
      await open.first().focus();
      await page.keyboard.press("Escape");
    }
    if (await panel.locator("#nav").isHidden()) await panel.locator("#nav-btn").click();
    await panel.locator("#nav .nav-item", { hasText: /^Inbox/ }).click();
    await expect(panel.locator(".list-head h2")).toHaveText("Inbox");
    await focusList(panel);
  };
  for (const name of names) {
    if (/^(Add an account)$/.test(name)) continue;               // (its own test: accounts.spec.ts)
    await reset();
    await page.keyboard.press(`${mod}+k`);
    await pal.getByLabel("Command").fill(name);
    const item = pal.locator(".cmd", { has: panel.locator(".nm", { hasText: new RegExp(`^${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}$`) }) }).first();
    if (!(await item.count())) { await page.keyboard.press("Escape"); continue; }   // (not offered here: it needs a thread open)
    await item.click();
    await expect(pal).toBeHidden();
  }
});

test("Search and Ask AI: recent searches, Esc and Down; suggestions, an answer and its sources, close", async ({ page }) => {
  const { panel, instance } = await opened(page);
  // search, by its button: run, then its recent searches
  await panel.locator("#search-btn").click();
  const box = panel.getByRole("searchbox", { name: "Search mail" });
  await expect(box).toBeFocused();
  await box.fill("budget");
  await box.press("Enter");
  await expect(panel.locator(".list-head h2")).toHaveText("“budget”");
  await expect(panel.locator("#list")).toContainText("Q3 budget");
  await page.keyboard.press("Escape");
  await expect(panel.locator(".list-head h2")).toHaveText("Important");
  await panel.locator("#search-btn").click();
  await panel.locator(".recent-q button", { hasText: "budget" }).click();
  await expect(panel.locator(".list-head h2")).toHaveText("“budget”");
  await panel.locator("#search-btn").click();
  await box.fill("denver");
  await box.press("ArrowDown");
  await expect(box).not.toBeFocused();
  await box.focus();
  await box.press("Escape");
  await expect(panel.locator(".list-head h2")).toHaveText("Important");
  // Ask AI by its button (Galaxia's mark), a suggestion asked, answered with its sources, a source opened
  const btn = panel.locator("#ask-btn");
  await expect(btn.locator("img.gx")).toHaveAttribute("src", "galaxia.svg");
  await btn.click();
  await expect(btn).toHaveAttribute("aria-pressed", "true");
  const pane = panel.locator("#askpane");
  await expect(pane.locator(".ask-head img.gx")).toBeVisible();
  const rid = await asked(page, "ai/ask", () => pane.locator(".ask-try button", { hasText: "What did Maya say about the budget?" }).click());
  await expect(pane.locator(".ask-a .shimmer").first()).toBeVisible();
  await tool(page, instance, "answer", { request: rid, answer: "She needs the offsite headcount by Wednesday.", threads: ["t-budget"] });
  await expect(pane.locator(".ask-a .tx")).toHaveText("She needs the offsite headcount by Wednesday.");
  await pane.locator(".ask-a .src button").click();
  await expect(panel.locator(".t-title h1")).toHaveText("Q3 budget: final numbers");
  // asked by its own field; closed by Esc in it, and by the button
  const q = pane.getByLabel("Ask AI about your mail");
  await q.fill("Which threads need a reply?");
  const rid2 = await asked(page, "ai/ask", () => q.press("Enter"));
  expect(rid2).toMatch(/^q/);
  await pane.getByLabel("Ask AI about your mail").press("Escape");
  await expect(pane).toBeHidden();
  await btn.click();
  await expect(pane).toBeVisible();
  await btn.click();
  await expect(pane).toBeHidden();
  await expect(btn).toHaveAttribute("aria-pressed", "false");
});

test("Minimized: Mail's small form -- unread in Important and who wrote -- and whole again", async ({ page }) => {
  // (minimized as an actor's pane is: Mail above the actor whose task it is in, its pane's Minimize)
  const { instance } = await opened(page);
  const home = await (await page.request.get("/api/home")).json();
  const find = (x: unknown): string => {
    if (!x || typeof x !== "object") return "";
    const o = x as { channel?: string; name?: { text?: string } };
    if (o.channel && o.name && o.name.text === CLAUDE) return o.channel;
    for (const v of Object.values(o)) { const got = find(v); if (got) return got; }
    return "";
  };
  const channel = find(home);
  const r = await page.request.post("/api/apps/open", { data: { app: "mail", gatherer: GATHERER, channel } });
  expect(r.ok(), await r.text()).toBe(true);
  await openActor(page, CLAUDE);
  await page.mouse.move(0, 0);
  const pane = page.locator(".app-pane[data-app=mail]").filter({ has: page.locator(`iframe[src*="${instance}"]`) }).first();
  const panel = pane.frameLocator("iframe");
  const min = pane.locator("button.app-min");
  await expect(min).toBeVisible();
  await min.click();
  await expect(pane).toHaveClass(/\bcompact\b/);
  await expect(panel.locator("#compact")).toBeVisible();
  await expect(panel.locator("#compact .n")).toHaveText(/unread/);
  await expect(panel.locator("#compact .who")).toContainText("in Important");
  await panel.locator("#compact").click();                 // (its small form pressed: whole again)
  await expect(pane).not.toHaveClass(/\bmini\b/);
  await expect(panel.locator("#list")).toBeVisible();
});
