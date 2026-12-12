import { expect, test } from "./galaxia/test";
import { appPost, kitLoaded } from "./galaxia/app-panels";
import { GATHERER, open } from "./galaxia/home";
import { sidebar } from "./galaxia/sidebar";

for (const title of ["Q3 budget: final numbers", "Actual Calendar event"]) {
  test(`Calendar RSVP identifies "${title}" before replying inline`, async ({ page, request }) => {
    const started = await request.post("/api/apps/open", { data: { app: "mail", gatherer: GATHERER } });
    expect(started.ok(), await started.text()).toBe(true);
    const { id } = await started.json();
    await open(page);
    await sidebar(page).getByRole("button", { name: "Open Mail", exact: true }).click();
    const panel = page.locator('.app-pane[data-app="mail"]:visible').frameLocator("iframe");
    await kitLoaded(panel);
    await appPost(panel, id, "sample/reset");
    await expect(panel.locator("#list .row").first()).toContainText("Q3 budget: final numbers");
    const eid = Buffer.from("fixtureevent001 organizer@example.test").toString("base64url");
    const external: string[] = [];
    await page.context().route("https://calendar.google.com/**", (route) => {
      external.push(route.request().url());
      return route.abort();
    });
    await page.route(/\/api\/thread\?/, async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      if (data.thread?.subject === "Q3 budget: final numbers") {
        data.thread.messages.at(-1).html = `<p>Going?
          <a href="https://calendar.google.com/calendar/event?action=RESPOND&amp;eid=${eid}&amp;rst=1">Yes</a>
          <a href="https://calendar.google.com/calendar/event?action=RESPOND&amp;eid=${eid}&amp;rst=3">Maybe</a>
          </p>`;
      }
      await route.fulfill({ response, json: data });
    });
    let event = { title, organizer: "host@example.test", response: "needsAction", etag: '"reviewed"' };
    let releasePreview!: () => void;
    const preview = new Promise<void>((resolve) => { releasePreview = resolve; });
    await page.route(/\/api\/invite\/preview\?/, async (route) => {
      await preview;
      await route.fulfill({ json: event });
    });
    const replies: object[] = [];
    await page.route(/\/api\/invite\/respond\?/, async (route) => {
      const body = route.request().postDataJSON();
      replies.push(body);
      if (body.choice === "1") await route.fulfill({ json: { ...event, response: "accepted", etag: '"updated"' } });
      else await route.fulfill({ status: 403, json: { error: "refused", message: "The invitation changed." } });
    });
    await panel.locator("#list .row", { hasText: "Q3 budget: final numbers" }).click();
    const invite = panel.getByRole("group", { name: "Respond to Calendar invitation" });
    const yes = invite.getByRole("button", { name: "Yes" });
    const mailUrl = page.url();
    const tabs = page.context().pages().length;
    try {
      await expect(panel.locator(".invite-status")).toHaveText("Checking Google Calendar…");
      await expect(yes).toBeHidden();
      expect(replies).toEqual([]);
    } finally {
      releasePreview();
    }
    await expect(panel.locator(".t-title h1")).toHaveText("Q3 budget: final numbers");
    await expect(panel.locator(".invite-event")).toHaveText(`${title}Organized by host@example.test · Google Calendar`);
    await expect(yes).toBeEnabled();
    expect(replies).toEqual([]);
    await yes.click();
    await expect(panel.locator(".invite-status")).toHaveText("RSVP sent · Yes");
    await expect(yes).toHaveAttribute("aria-pressed", "true");
    expect(replies).toEqual([{ message: expect.any(String), eid, choice: "1", etag: '"reviewed"' }]);
    expect(page.url()).toBe(mailUrl);
    expect(page.context().pages()).toHaveLength(tabs);

    await invite.getByRole("button", { name: "Maybe" }).click();
    await expect(panel.locator(".invite-reply").getByRole("button", { name: "Respond in Google Calendar" })).toBeVisible();
    await expect(yes).toBeHidden();
    expect(replies[1]).toEqual({ message: expect.any(String), eid, choice: "3", etag: '"updated"' });
    event = { ...event, title: "Rescheduled Calendar event", response: "accepted", etag: '"rescheduled"' };
    await panel.getByRole("button", { name: "Check invitation again" }).click();
    await expect(panel.locator(".invite-event strong")).toHaveText("Rescheduled Calendar event");
    await expect(yes).toBeEnabled();
    expect(replies).toHaveLength(2);
    await expect(panel.locator(".t-title h1")).toHaveText("Q3 budget: final numbers");
    expect(page.context().pages()).toHaveLength(tabs);
    expect(external).toEqual([]);
  });
}
