"""Mail against a real platform (galaxia.testing): its backend a process of its own on the sample mailbox
(GALAXIA_MAIL_PROVIDER=sample, its own agent held: GALAXIA_MAIL_AGENT=hold) -- the panel's routes on the app's own
origin, an agent's draft kept and told to its panels and sent by the user, the app's events in the group, and the
platform's "sync" schedule running it with no panel open."""
import os
import unittest
import unittest.mock

from galaxia.testing import NOW, HomeBase, Panel, Platform, until

FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PlatformTest(HomeBase):
    def setUp(self):
        super().setUp()
        env = unittest.mock.patch.dict(os.environ, {"GALAXIA_MAIL_PROVIDER": "sample", "GALAXIA_MAIL_AGENT": "hold"})
        env.start()
        self.addCleanup(env.stop)
        self.d = Platform(apps=[FOLDER]).within(self)
        self.inst = self.d.open("mail", "g")

    def ask(self, method, path, body=None):
        status, got, _ = self.d.app_ask("mail", self.inst, method, path, body)
        self.assertLess(status, 400, got)
        return got

    def test_the_inbox_an_agents_draft_told_to_its_panels_and_sent_by_the_user(self):
        self.assertTrue(self.d.in_task(self.inst, "c2"))
        self.assertTrue(until(lambda: self.ask("GET", "state")["setup"]["status"] == "connected", 20))
        rows = self.ask("GET", "list?view=split:important")["rows"]
        self.assertIn("Q3 budget: final numbers", [r["subject"] for r in rows])
        panel = Panel(self.d, "mail", self.inst)
        self.addCleanup(panel.close)
        told_to = panel.call("ui.on_message")["stream"]
        made = self.d.tool("mail", self.inst, "draft", {"thread": "t-coffee", "text": "Tuesday 9 works!"}, caller="c2")
        self.assertFalse(made["isError"], made)
        (draft,) = self.ask("GET", "state")["drafts"]
        self.assertEqual(draft["subject"], "Re: Coffee next week?")
        told = []
        self.assertTrue(until(lambda: told.append(panel.item(told_to)) or any(
            v.get("kind") == "draft" for v in told), 10))
        self.ask("POST", "settings", {"undo_seconds": 0})
        self.ask("POST", "draft/settle", {"id": draft["id"], "action": "send"})
        thread = self.ask("GET", "thread?id=t-coffee")["thread"]
        self.assertEqual(thread["messages"][-1]["text"].strip(), "Tuesday 9 works!")

        def recorded():
            return [e["type"] for e in self.d.events("mail", self.inst, ["mail.drafted", "mail.sent"])]
        self.assertTrue(until(lambda: recorded() == ["mail.drafted", "mail.sent"], 10), recorded())

    def test_an_agent_reads_and_searches(self):
        self.assertTrue(self.d.in_task(self.inst, "c2"))
        got = self.d.tool("mail", self.inst, "search", {"query": "denver"}, caller="c2")
        self.assertIn("[thread t-flight]", got["content"][0]["text"])
        got = self.d.tool("mail", self.inst, "read", {"thread": "t-flight"}, caller="c2")
        self.assertIn("DL7Q2X", got["content"][0]["text"])

    def test_the_sync_schedule_runs_it_with_no_panel_open(self):
        s = self.d.schedules()
        s.tick(NOW)
        self.assertIn("mail/sync", s.tick(NOW + 61))
        self.assertTrue(s.state["mail/sync"]["last"]["ok"], s.state["mail/sync"])


if __name__ == "__main__":
    unittest.main()


class OwnAgentTest(HomeBase):
    """(1.17, Galaxia's DESIGN.md step 44) A new Mail on a real platform, its AI on (the stub in every harness's
    place): its own agent made as it opens -- named "Mail", attached to it -- and Mail's first ask sent to it, no
    other agent started."""

    def setUp(self):
        super().setUp()
        env = unittest.mock.patch.dict(os.environ, {"GALAXIA_MAIL_PROVIDER": "sample"})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("GALAXIA_MAIL_AGENT", None)
        self.d = Platform(apps=[FOLDER]).within(self)
        self.inst = self.d.open("mail", "g")

    def mails(self):
        """The group's agents named "Mail", as the page lists them."""
        home = self.d.get("/api/home")
        g = next(x for x in home["gatherers"] if x["name"] == "g")
        named = lambda a: a.get("name").get("text") if isinstance(a.get("name"), dict) else a.get("name")  # noqa: E731
        return [a["channel"] for a in g["agents"] if named(a) == "Mail"]

    def test_made_as_it_opens_and_asked_first(self):
        (own,) = self.d.agents_of(self.inst)
        self.assertEqual(self.mails(), [own])
        status, got, _ = self.d.app_ask("mail", self.inst, "POST", "ai/ask", {"question": "When is my flight to Denver?"})
        self.assertLess(status, 400, got)
        self.assertEqual(self.d.app_ask("mail", self.inst, "GET", "state")[1]["setup"]["ai_error"], "")   # sent
        self.assertEqual(self.d.agents_of(self.inst), [own])          # no other agent started for it
        self.assertEqual(self.mails(), [own])
