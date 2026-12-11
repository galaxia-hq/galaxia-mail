"""Mail's backend, in the test's own process: galaxia_app's FakeGalaxia (every call checked against app.toml) and the
sample mailbox (providers/sample.py) -- sync and splits, the lists and threads the panel reads, the user's actions and
their undo, snooze and reminders on the tick, undo send and send later, the agents' tools, the app's own agent's flows
(triage, write, ask, follow-up) with what the user and the drafting agent are told, new mail told and notified, and the
settings; and (Galaxia's apps protocol 1.19) its own work as jobs -- triage and follow-ups each on an agent of its own,
closed once its turn is over (JobsTest). The other tests run Mail as on a Galaxia that runs no jobs (before 1.19): its
own work sent to its agent. The pieces under it (mime.py, clean.py, the time words) are tested at the end."""
import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from galaxia_app import Busy
from galaxia_app.manifest import load
from galaxia_app.testing import FakeGalaxia

from galaxia_mail import backend as be
from galaxia_mail import mime
from galaxia_mail.clean import clean
from galaxia_mail.providers.sample import P, Sample

FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Base(unittest.TestCase):
    """The backend on a fake Galaxia, an instance open with a panel, the sample mailbox synced; agent c1 attached."""

    agent_env = None
    jobs = False

    def setUp(self):
        self.data = tempfile.mkdtemp(prefix="mail-test-")
        self.addCleanup(shutil.rmtree, self.data, True)
        env = {k: v for k, v in os.environ.items() if k not in (be.AGENT_ENV, "GALAXIA_MAIL_PROVIDER")}
        if self.agent_env:
            env[be.AGENT_ENV] = self.agent_env
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.sample = Sample(self.data)
        made = []
        self.fake = FakeGalaxia(lambda g: made.append(be.setup(g, self.sample)), folder=FOLDER, data=self.data,
                                home=self.data)
        self.app = made[0]
        self.app.jobs = self.jobs              # (its own work sent to its agent, as before 1.19: JobsTest's are jobs)
        self.app.triage_first = 1e9            # (the AI's first batch only when a test asks for it)
        self.app.sync_every = 3600
        self.addCleanup(self.fake.close)
        self.addCleanup(self.app.stop)
        self.inst = self.fake.open()
        self.fake.platform.panels[self.inst.id] = 1
        self.app.sync()
        self.fake.attach(self.inst, "c1")

    # -- helpers

    def told(self, kind):
        return [m for _, m in self.fake.platform.told if m.get("kind") == kind]

    def tool(self, name, args, caller="c1"):
        got = self.fake.tool(self.inst, name, args, caller)
        text = "\n".join(c.get("text", "") for c in got["content"] if c.get("type") == "text")
        return text, got["isError"]

    def ok(self, name, args, caller="c1"):
        text, err = self.tool(name, args, caller)
        self.assertFalse(err, text)
        return text

    def ask(self, method, path, body=None, query=None):
        status, got = self.fake.json(self.inst, method, path, body, query)
        self.assertLess(status, 400, got)
        return got

    def refused(self, method, path, body=None, query=None):
        status, got = self.fake.json(self.inst, method, path, body, query)
        self.assertGreaterEqual(status, 400, got)
        return got

    def contexts(self, channel=None):
        return [r for r in self.fake.platform.rows if r["type"] == "context_stream"
                and (channel is None or r["properties"].get("channel") == channel)]

    def labels(self, tid):
        return set().union(*[set(m["labels"]) for m in self.sample.thread(tid)["messages"]
                             if "DRAFT" not in m["labels"]])

    def ids(self, view):
        return [r["id"] for r in self.ask("GET", "list", query={"view": view})["rows"]]


class ManifestTest(unittest.TestCase):
    def test_it_loads_with_its_tools_links_messages_and_schedule(self):
        m = load(FOLDER)
        self.assertEqual((m.name, m.label, m.instances, m.access), ("mail", "Mail", "one", "task"))
        self.assertEqual([t.mcp("mail")["name"] for t in m.tools],
                         ["mail_read", "mail_search", "mail_draft", "mail_label", "mail_triage", "mail_write",
                          "mail_answer", "mail_setup"])
        self.assertEqual([(s.name, s.every) for s in m.schedules], [("sync", 60)])
        self.assertEqual(m.link("thread/t-1")[1], {"id": "t-1"})
        self.assertEqual(m.link("search/from:maya budget")[1], {"query": "from:maya budget"})
        self.assertEqual([x.kind for x in m.messages], ["triage", "write", "ask", "followup", "setup"])
        # (1.16) the user's requests shown to the group as their line; Mail's own work never; setup kept whole
        self.assertEqual([(x.kind, x.shared, x.kept) for x in m.messages],
                         [("triage", "none", "line"), ("write", "line", "line"), ("ask", "line", "line"),
                          ("followup", "none", "line"), ("setup", "line", "")])
        self.assertTrue(m.capabilities.message_agents and m.capabilities.notify and m.capabilities.context)
        self.assertIn("You never send mail", m.instructions)
        for f in ("panel/index.html", "panel/panel.js", "panel/panel.css", "panel/when.js", "panel/google-setup.js",
                  "panel/google-setup.css", "galaxia_mail/google_setup.md", m.mark):
            self.assertTrue(os.path.isfile(os.path.join(FOLDER, f)), f)


class SyncTest(Base):
    def test_it_syncs_the_sample_and_splits_the_inbox(self):
        self.assertEqual(self.app.status, "connected")
        self.assertEqual(self.app.account["address"], "jordan@northwind.example")
        counts = self.ask("GET", "state")["counts"]["splits"]
        self.assertEqual({k: v["total"] for k, v in counts.items()},
                         {"important": 6, "other": 3, "news": 4, "notifications": 8})
        self.assertIn("t-budget", self.ids("split:important"))
        self.assertIn("t-trail", self.ids("split:news"))
        self.assertIn("t-flight", self.ids("split:notifications"))
        self.assertEqual(self.ids("spam"), [])                      # (not kept until asked: the panel asks again)
        fresh = self.ask("GET", "list", query={"view": "spam", "fresh": "1"})["rows"]
        self.assertEqual([r["id"] for r in fresh], ["t-prize", "t-secure"])

    def test_new_mail_comes_by_changes_told_to_panels_and_agents(self):
        got = self.sample.deliver(P["sam"], "Lunch?", "Free at noon?")
        self.app.sync()
        self.assertIn(got["thread_id"], [m["thread"] for m in self.told("new")])
        self.assertIn(got["thread_id"], self.ids("inbox"))
        # tell_agents "important" by default: Sam's mail isn't (no IMPORTANT label, no AI yet): not told
        self.assertFalse([r for r in self.contexts("c1") if "Lunch?" in r["payload"].get("text", "")])
        self.ask("POST", "settings", {"tell_agents": "all"})
        self.sample.deliver(P["leo"], "Prints", "The prints are ready.")
        self.app.sync()
        said = [r["payload"]["text"] for r in self.contexts("c1")]
        self.assertTrue(any("New mail from Leo Park" in t and "[thread " in t for t in said), said)
        self.app.sync()                                           # (told once)
        self.assertEqual(len([t for t in said if "Prints" in t]), 1)

    def test_a_vip_is_notified_and_a_thread_opened_clears_it(self):
        self.ask("POST", "settings", {"vips": ["sam.ortiz@example.org"]})
        got = self.sample.deliver(P["sam"], "Landed", "Just landed!")
        self.app.sync()
        (n,) = [n for n in self.fake.platform.notices if n["key"] == f"thread:{got['thread_id']}"]
        self.assertEqual(n["title"], "Sam Ortiz · VIP")
        self.assertEqual(n["where"], {"thread": got["thread_id"]})
        self.ask("POST", "view", {"thread": got["thread_id"]})
        self.assertIn((self.inst.id, f"thread:{got['thread_id']}"), self.fake.platform.cleared)

    def test_a_custom_split_by_domain_comes_first(self):
        self.ask("POST", "settings", {"splits": [{"name": "Northwind", "kind": "domain", "value": "northwind.example"}]})
        state = self.ask("GET", "state")
        sid = state["splits"][-1]["id"]
        self.assertEqual(state["splits"][-1]["name"], "Northwind")
        self.assertEqual(set(self.ids(f"split:{sid}")), {"t-budget", "t-review", "t-limits", "t-onehalf", "t-hiring",
                                                         "t-lunch"})
        self.assertNotIn("t-budget", self.ids("split:important"))
        self.refused("POST", "settings", {"splits": [{"name": "X", "kind": "color", "value": "red"}]})


class PanelTest(Base):
    def test_a_thread_cleans_its_html_and_says_when_it_has_remote_pictures(self):
        got = self.ask("GET", "thread", query={"id": "t-byte0"})
        (m,) = got["thread"]["messages"]
        self.assertTrue(m["remote_images"])
        self.assertFalse(m["images_ok"])
        self.assertNotIn("<script", m["html"])
        self.ask("POST", "images", {"sender": "hello@weeklybyte.example"})
        self.assertTrue(self.ask("GET", "thread", query={"id": "t-byte0"})["thread"]["messages"][0]["images_ok"])
        by_message = self.ask("GET", "thread", query={"id": self.sample.thread("t-budget")["messages"][0]["id"]})
        self.assertEqual(by_message["thread"]["id"], "t-budget")

    def test_an_attachment_is_served_as_a_file(self):
        mid = self.sample.thread("t-photos")["messages"][0]["id"]
        r = self.fake.request(self.inst, "GET", "attachment", {"m": mid, "a": "a-lake"})
        self.assertEqual(r.status, 200)

    def test_search_contacts_and_a_contact(self):
        self.assertEqual(self.ids("search:denver"), ["t-hotel", "t-flight"])
        self.assertEqual(self.ask("GET", "searches")["searches"][0], "denver")
        names = [c["address"] for c in self.ask("GET", "contacts", query={"q": "maya"})["contacts"]]
        self.assertEqual(names, ["maya.chen@northwind.example"])
        c = self.ask("GET", "contact", query={"address": "maya.chen@northwind.example"})
        self.assertEqual(c["name"], "Maya Chen")
        self.assertIn("t-budget", [r["id"] for r in c["recent"]])

    def test_actions_change_gmail_and_their_undo_puts_them_back(self):
        got = self.ask("POST", "act", {"action": "done", "threads": ["t-coffee"]})
        self.assertNotIn("INBOX", self.labels("t-coffee"))
        self.assertNotIn("t-coffee", self.ids("split:important"))
        self.assertEqual(got["undo"]["action"], "inbox")
        self.ask("POST", "act", {"action": got["undo"]["action"], "threads": got["undo"]["threads"]})
        self.assertIn("t-coffee", self.ids("split:important"))
        self.ask("POST", "act", {"action": "star", "threads": ["t-coffee"]})
        self.assertIn("STARRED", self.labels("t-coffee"))
        self.ask("POST", "act", {"action": "label", "threads": ["t-coffee"], "label": "Friends"})   # made
        self.assertIn("Friends", [lb["name"] for lb in self.ask("GET", "state")["labels"]])
        self.ask("POST", "act", {"action": "trash", "threads": ["t-coffee"]})
        self.assertIn("t-coffee", self.ids("trash"))
        self.refused("POST", "act", {"action": "explode", "threads": ["t-coffee"]})

    def test_snooze_archives_now_and_the_tick_brings_it_back_with_a_notice(self):
        until = time.time() + 3600
        self.ask("POST", "act", {"action": "snooze", "threads": ["t-coffee"], "until": until})
        self.assertNotIn("INBOX", self.labels("t-coffee"))
        self.assertEqual(self.ids("snoozed"), ["t-coffee"])
        self.app.tick(now=until - 10)
        self.assertNotIn("INBOX", self.labels("t-coffee"))
        self.app.tick(now=until + 1)
        self.assertIn("INBOX", self.labels("t-coffee"))
        self.assertEqual(self.ids("snoozed"), [])
        self.assertTrue(any(n["key"] == "snooze:t-coffee" for n in self.fake.platform.notices))
        self.refused("POST", "act", {"action": "snooze", "threads": ["t-coffee"], "until": time.time() - 5})


class SendTest(Base):
    def compose(self, **more):
        return {"to": [{"name": "Sam Ortiz", "address": "sam.ortiz@example.org"}], "subject": "Hi", "text": "Hello!",
                **more}

    def sent_texts(self):
        return [m["text"] for t in self.sample.state["threads"].values() for m in t["messages"]
                if "SENT" in m["labels"]]

    def test_undo_send_holds_it_and_undo_gives_it_back(self):
        held = self.ask("POST", "send", {"compose": self.compose()})["held"]
        self.assertEqual((held["kind"], held["state"]), ("undo", "waiting"))
        self.assertGreater(held["at"], time.time() + 5)
        back = self.ask("POST", "unsend", {"id": held["id"]})
        self.assertEqual(back["compose"]["subject"], "Hi")
        self.assertNotIn("Hello!", self.sent_texts())
        self.refused("POST", "unsend", {"id": held["id"]})

    def test_sent_after_the_window_as_a_reply_in_its_thread_with_a_reminder(self):
        self.ask("POST", "settings", {"undo_seconds": 0})
        last = self.sample.thread("t-coffee")["messages"][-1]
        self.ask("POST", "send", {"compose": self.compose(thread="t-coffee", in_reply_to=last["message_id"],
                                                          subject="Re: Coffee next week?", text="Tuesday 9?"),
                                  "remind_days": 2})
        msgs = self.sample.thread("t-coffee")["messages"]
        self.assertEqual(msgs[-1]["text"].strip(), "Tuesday 9?")
        self.assertEqual(msgs[-1]["in_reply_to"], last["message_id"])
        self.assertTrue(self.told("sent"))
        self.assertIn("mail.sent", [r["type"] for r in self.fake.platform.rows])
        r = self.app.store.reminders()["t-coffee"]
        self.assertEqual(r["state"], "waiting")
        self.ask("POST", "act", {"action": "done", "threads": ["t-coffee"]})
        self.app.tick(now=r["due"] + 1)                       # no reply in 2 days: back, marked, notified
        self.assertIn("INBOX", self.labels("t-coffee"))
        row = [x for x in self.ask("GET", "list", query={"view": "reminders"})["rows"] if x["id"] == "t-coffee"][0]
        self.assertIn("no_reply", row["marks"])
        self.assertTrue(any(n["key"] == "noreply:t-coffee" for n in self.fake.platform.notices))

    def test_a_reply_before_the_reminder_drops_it(self):
        self.ask("POST", "settings", {"undo_seconds": 0})
        self.ask("POST", "send", {"compose": self.compose(thread="t-coffee"), "remind_days": 1})
        self.sample.deliver(P["sam"], "Re: Coffee next week?", "Great, see you!", thread_id="t-coffee")
        self.app.sync()
        self.assertNotIn("t-coffee", self.app.store.reminders())

    def test_send_later_waits_for_its_time(self):
        at = time.time() + 7200
        held = self.ask("POST", "send", {"compose": self.compose(text="Later!"), "at": at})["held"]
        self.assertEqual(held["kind"], "later")
        self.assertEqual(len(self.ask("GET", "list", query={"view": "scheduled"})["held"]), 1)
        self.app.tick(now=at - 60)
        self.assertNotIn("Later!", self.sent_texts())
        self.app.tick(now=at + 1)
        self.assertIn("Later!", [t.strip() for t in self.sent_texts()])
        self.refused("POST", "send", {"compose": self.compose(), "at": time.time() - 10})

    def test_bad_addresses_and_no_recipients_are_refused(self):
        self.refused("POST", "send", {"compose": {"to": ["not-an-address"], "text": "x"}})
        self.refused("POST", "send", {"compose": {"to": [], "text": "x"}})

    def test_a_draft_is_kept_in_gmail_drafts(self):
        got = self.ask("POST", "draft/save", {"compose": self.compose(text="Draft words")})
        self.assertIn(got["draft_id"], [d["id"] for d in self.sample.drafts()])
        again = self.ask("POST", "draft/save", {"compose": self.compose(text="Better words"),
                                               "draft_id": got["draft_id"]})
        self.assertEqual(again["draft_id"], got["draft_id"])
        self.ask("POST", "draft/delete", {"draft_id": got["draft_id"]})
        self.assertNotIn(got["draft_id"], [d["id"] for d in self.sample.drafts()])


class ToolsTest(Base):
    def test_read_with_no_thread_says_what_is_open_the_splits_and_drafts(self):
        text = self.ok("read", {})
        self.assertIn("Important (6):", text)
        self.assertIn("[thread t-budget]", text)
        self.ask("POST", "view", {"thread": "t-budget"})
        self.assertIn('the thread "Q3 budget: final numbers" [thread t-budget]', self.ok("read", {}))
        self.assertIn("Finance closed the Q3 numbers", self.ok("read", {"thread": "open"}))

    def test_read_a_thread_and_its_attachments(self):
        text = self.ok("read", {"thread": "t-contract"})
        self.assertIn("contract-v3.pdf", text)
        ref = [ln for ln in text.splitlines() if "contract-v3.pdf" in ln][0].split("[attachment ")[1].rstrip("]")
        self.assertIn("Liability: capped", self.ok("read", {"attachment": ref}))
        mid = self.sample.thread("t-photos")["messages"][0]["id"]
        got = self.fake.tool(self.inst, "read", {"attachment": f"{mid}/a-lake"}, "c1")
        self.assertEqual([c["type"] for c in got["content"]], ["text", "image"])

    def test_search_names_threads(self):
        text = self.ok("search", {"query": "from:maya"})
        self.assertIn("[thread t-budget]", text)
        self.assertIn("No mail matches", self.ok("search", {"query": "zebra-unicorn"}))

    def test_open_with_nothing_open_is_an_error(self):
        self.assertTrue(self.tool("read", {"thread": "open"})[1])

    def test_view_is_told_to_agents_after_it_settles_once(self):
        with mock.patch.object(be, "VIEW_SETTLE", 0.05):
            self.ask("POST", "view", {"thread": "t-review"})
            time.sleep(0.3)
            self.ask("POST", "view", {"thread": "t-review"})
            time.sleep(0.3)
        said = [r["payload"]["text"] for r in self.contexts("c1") if "opened the thread" in r["payload"]["text"]]
        self.assertEqual(len(said), 1)
        self.assertIn("[thread t-review]", said[0])


class DraftFlowTest(Base):
    def test_an_agents_reply_draft_waits_and_sending_it_tells_the_agent(self):
        self.ask("POST", "settings", {"undo_seconds": 0})
        text = self.ok("draft", {"thread": "t-coffee", "text": "Tuesday 9 works!"})
        self.assertIn("Nothing was sent", text)
        (d,) = self.ask("GET", "state")["drafts"]
        self.assertEqual((d["to"][0]["address"], d["subject"], d["thread"]),
                         ("sam.ortiz@example.org", "Re: Coffee next week?", "t-coffee"))
        self.assertIn(d["gmail_id"], [x["id"] for x in self.sample.drafts()])
        self.assertTrue(self.told("draft"))
        self.assertIn("mail.drafted", [r["type"] for r in self.fake.platform.rows])
        self.assertFalse(any("SENT" in m["labels"] and "Tuesday 9 works" in m["text"]
                             for m in self.sample.thread("t-coffee")["messages"]))
        self.ask("POST", "draft/settle", {"id": d["id"], "action": "send"})
        self.assertTrue(any("SENT" in m["labels"] and "Tuesday 9 works" in m["text"]
                            for m in self.sample.thread("t-coffee")["messages"]))
        self.assertNotIn(d["gmail_id"], [x["id"] for x in self.sample.drafts()])
        said = [r["payload"]["text"] for r in self.contexts("c1")]
        self.assertTrue(any(t.startswith(f"The user sent your draft {d['id']}") and "editing" not in t for t in said))

    def test_edited_then_sent_and_discarded_are_told_as_such(self):
        self.ask("POST", "settings", {"undo_seconds": 0})
        self.ok("draft", {"kind": "new", "to": ["Leo Park <leo@lumen-studio.example>"], "subject": "Prints",
                          "text": "Are the prints ready?"})
        self.ok("draft", {"thread": "t-review", "kind": "reply_all", "text": "Will do."})
        d1, d2 = self.ask("GET", "state")["drafts"]
        self.ask("POST", "draft/settle", {"id": d1["id"], "action": "send",
                                          "compose": {"text": "Are the prints ready yet?"}})
        self.ask("POST", "draft/settle", {"id": d2["id"], "action": "discard"})
        said = [r["payload"]["text"] for r in self.contexts("c1")]
        self.assertTrue(any(d1["id"] in t and "after editing it" in t for t in said), said)
        self.assertTrue(any(d2["id"] in t and "discarded" in t for t in said), said)
        self.assertEqual(self.ask("GET", "state")["drafts"], [])
        self.refused("POST", "draft/settle", {"id": d2["id"], "action": "send"})

    def test_a_draft_revised_by_its_id_and_forward_carries_the_attachments(self):
        self.ok("draft", {"thread": "t-contract", "kind": "forward", "to": ["nina.okafor@northwind.example"],
                          "text": "FYI, v3 below."})
        (d,) = self.ask("GET", "state")["drafts"]
        self.assertTrue(d["data"]["forward_of"])
        self.assertIn("Forwarded message", d["text"])
        self.ok("draft", {"draft": d["id"], "text": "FYI: v3 is attached."})
        self.assertEqual(self.ask("GET", "state")["drafts"][0]["text"], "FYI: v3 is attached.")
        self.ask("POST", "settings", {"undo_seconds": 0})
        self.ask("POST", "draft/settle", {"id": d["id"], "action": "send"})
        sent = [m for m in self.sample.thread("t-contract")["messages"] if "SENT" in m["labels"]][-1]
        self.assertEqual([a["name"] for a in sent["attachments"]], ["contract-v3.pdf"])

    def test_label_tool_archives_says_so_in_the_panel_and_is_undoable(self):
        text = self.ok("label", {"threads": ["t-trail", "t-brief"], "action": "archive"})
        self.assertIn("archived 2 threads", text)
        self.assertNotIn("INBOX", self.labels("t-trail"))
        (item,) = [m["item"] for m in self.told("activity")]
        self.assertIn("archived 2 threads", item["text"])
        self.ask("POST", "undo_agent", {"n": item["n"]})
        self.assertIn("INBOX", self.labels("t-trail"))
        self.assertIn("mail.agent_action", [r["type"] for r in self.fake.platform.rows])
        self.assertTrue(self.tool("label", {"threads": ["t-trail"], "action": "trash"})[1])   # not an agent's
        until = "2031-01-05T09:00"
        self.ok("label", {"threads": ["t-coffee"], "action": "snooze", "until": until})
        self.assertIn("t-coffee", self.app.store.snoozes())


class OwnAgentTest(Base):
    """Mail's own agent. The instance with no agent attached to it here (Base's c1 detached): since Galaxia's step 44
    only an app's own agents are attached, and one lone attached agent is taken for Mail's own."""

    def setUp(self):
        super().setUp()
        self.fake.detach(self.inst, "c1")

    def test_triage_starts_its_agent_then_sends_with_a_kind_and_the_tool_sorts(self):
        self.app.triage_first = 0
        self.app.tick()
        (started,) = self.fake.platform.started
        self.assertEqual(started["name"], "Mail")
        self.assertTrue(started["text"].startswith("(Mail · triage: "))
        self.assertIn("### thread t-budget", started["text"])
        self.assertEqual(started["kind"], "triage")                 # (1.16) its first message Mail's, not the user's
        self.assertGreater(started["fields"]["count"], 0)
        self.assertIn("t-budget", self.told("triaging")[-1]["threads"])
        ch = started["channel"]
        got = self.ok("triage", {"threads": [
            {"id": "t-budget", "split": "important", "marks": ["needs_reply"], "summary": "Keep the $18k?",
             "replies": ["Yes, keep it.", "Move it."]},
            {"id": "t-photos", "split": "news", "marks": ["fyi"], "summary": "Lake photos."}]}, caller=ch)
        self.assertEqual(got, "Sorted 2 threads.")
        row = [r for r in self.ask("GET", "list", query={"view": "split:important"})["rows"] if r["id"] == "t-budget"][0]
        self.assertEqual((row["summary"], row["marks"]), ("Keep the $18k?", ["needs_reply"]))
        self.assertIn("t-photos", self.ids("split:news"))
        self.assertEqual(self.ask("GET", "thread", query={"id": "t-budget"})["ai"]["replies"], ["Yes, keep it.", "Move it."])
        # later batches go to the same agent, as Mail's own kind of message
        self.sample.deliver(P["maya"], "One more thing", "The venue needs a deposit.")
        self.app.sync()
        self.app._triage_at = 0
        self.app._triaging.clear()
        self.app.tick()
        (ch2, text), = [(c, t) for c, t in self.fake.platform.sent]
        self.assertEqual(ch2, ch)
        self.assertTrue(text.startswith("(Mail · triage: 1 new thread"))
        sends = [a for c, a in self.fake.platform.calls if c == "agents.send"]
        self.assertEqual(sends[-1]["kind"], "triage")

    def ask_ai(self):
        return self.ask("POST", "ai/ask", {"question": "When is my flight to Denver?"})

    def test_an_instance_from_before_keeps_the_agent_it_started(self):
        """(Galaxia's step 44) An instance opened before it, its agent kept in the setting "agent": that agent asked
        still, none started, the one named "Mail" another instance's or none."""
        self.fake.attach(self.inst, "c1")
        self.app.store.set_setting("agent", {"instance": self.inst.id, "gatherer": self.inst.gatherer, "channel": "c1"})
        self.ask_ai()
        self.assertEqual(self.fake.platform.started, [])
        self.assertEqual([c for c, _ in self.fake.platform.sent], ["c1"])

    def older_galaxia(self):
        """A Galaxia before 1.18: its agents.list says no `own`."""
        listed = self.fake.platform._agents_list
        self.fake.platform._agents_list = lambda inst, args, incoming: [
            {k: v for k, v in r.items() if k != "own"} for r in listed(inst, args, incoming)]

    def test_one_kept_that_is_gone_gives_way_to_the_instances_own(self):
        """The agent kept gone (discarded: attached to no instance): the instance's own -- 1.17's [[agents]], which
        agents.list says is its own (1.18) -- asked and kept, none started, the gone one never sent to."""
        self.app.store.set_setting("agent", {"instance": self.inst.id, "gatherer": self.inst.gatherer, "channel": "gone"})
        self.fake.platform.states["own-1"] = {"name": "Mail"}
        self.fake.attach(self.inst, "own-1", own=True)
        self.ask_ai()
        self.assertEqual(self.fake.platform.started, [])
        self.assertEqual([c for c, _ in self.fake.platform.sent], ["own-1"])
        self.assertEqual(self.app.store.setting("agent")["channel"], "own-1")

    def test_one_kept_that_is_gone_and_no_own_one_starts_one(self):
        """The agent kept gone and the instance with no own one (opened before step 44): one started, the gone one
        never sent to."""
        self.app.store.set_setting("agent", {"instance": self.inst.id, "gatherer": self.inst.gatherer, "channel": "gone"})
        self.ask_ai()
        (started,) = self.fake.platform.started
        self.assertEqual(started["name"], "Mail")
        self.assertEqual(self.fake.platform.sent, [])
        self.assertEqual(self.app.store.setting("agent")["channel"], started["channel"])

    def test_a_new_instances_own_agent_is_asked_not_one_started(self):
        """A new instance's own agent (1.17's [[agents]], attached; 1.18: its own), with none kept: the first ask goes
        to it (agents.send), none started -- another attached agent (c1) not taken for it."""
        self.fake.attach(self.inst, "c1")
        self.fake.platform.states["own-1"] = {"name": "Mail"}
        self.fake.attach(self.inst, "own-1", own=True)
        self.ask_ai()
        self.assertEqual(self.fake.platform.started, [])
        self.assertEqual([c for c, _ in self.fake.platform.sent], ["own-1"])

    def test_its_own_agent_renamed_is_still_the_one_asked(self):
        """(1.18) The instance's own agent renamed by the user before Mail first asks it, another agent attached
        beside it: the one agents.list says is its own asked, kept; none started."""
        self.fake.attach(self.inst, "c1")
        self.fake.platform.states["own-1"] = {"name": "Inbox helper"}
        self.fake.attach(self.inst, "own-1", own=True)
        self.ask_ai()
        self.assertEqual(self.fake.platform.started, [])
        self.assertEqual([c for c, _ in self.fake.platform.sent], ["own-1"])
        self.assertEqual(self.app.store.setting("agent")["channel"], "own-1")

    def test_an_agent_not_its_own_is_never_taken_for_it_whatever_its_name(self):
        """(1.18) The instance's one attached agent, named "Mail" but not its own (attached by an app's agents.attach
        before Galaxia's step 44): never sent to; Mail's own started."""
        self.fake.platform.states["c1"] = {"name": "Mail"}
        self.fake.attach(self.inst, "c1")
        self.ask_ai()
        (started,) = self.fake.platform.started
        self.assertEqual(self.fake.platform.sent, [])
        self.assertEqual(self.app.store.setting("agent")["channel"], started["channel"])

    def test_on_an_older_galaxia_the_one_named_mail_is_its_own(self):
        """(1.17: no `own`) The attached agent named "Mail" taken for its own, another attached beside it not."""
        self.older_galaxia()
        self.fake.attach(self.inst, "c1")
        self.fake.platform.states["own-1"] = {"name": "Mail"}
        self.fake.attach(self.inst, "own-1")
        self.ask_ai()
        self.assertEqual(self.fake.platform.started, [])
        self.assertEqual([c for c, _ in self.fake.platform.sent], ["own-1"])

    def test_on_an_older_galaxia_its_own_renamed_is_the_lone_one(self):
        """(1.17: no `own`) Renamed by the user (no row named "Mail"): the instance's one attached agent taken for its
        own, asked, kept; none started."""
        self.older_galaxia()
        self.fake.platform.states["own-1"] = {"name": "Inbox helper"}
        self.fake.attach(self.inst, "own-1")
        self.ask_ai()
        self.assertEqual(self.fake.platform.started, [])
        self.assertEqual([c for c, _ in self.fake.platform.sent], ["own-1"])
        self.assertEqual(self.app.store.setting("agent")["channel"], "own-1")

    def test_turning_ai_off_hides_its_results(self):
        self.app.store.put_ai("t-budget", split="news", marks=["fyi"], summary="S")
        self.assertIn("t-budget", self.ids("split:news"))
        self.ask("POST", "settings", {"ai": {"labels": False, "summaries": False}})
        self.assertIn("t-budget", self.ids("split:important"))
        row = self.ask("GET", "thread", query={"id": "t-budget"})["thread"]
        self.assertEqual((row["summary"], row["marks"]), ("", []))

    def test_write_with_ai_goes_to_the_agent_and_comes_back_to_the_compose_box(self):
        got = self.ask("POST", "ai/write", {"compose": {"thread": "t-review", "to": ["priya@northwind.example"]},
                                            "instruction": "yes, I'll bring the numbers"})
        (started,) = self.fake.platform.started
        self.assertIn("(Mail · write: yes, I'll bring the numbers)", started["text"])
        self.assertIn("Could you bring the usage numbers", started["text"])
        self.assertIn(f'request "{got["request"]}"', started["text"])
        self.assertEqual((started["kind"], started["fields"]),
                         ("write", {"what": "yes, I'll bring the numbers", "words": "yes, I'll bring the numbers"}))
        self.ok("write", {"request": got["request"], "text": "Hi Priya, I'll bring them."}, caller=started["channel"])
        (w,) = self.told("written")
        self.assertEqual((w["request"], w["text"]), (got["request"], "Hi Priya, I'll bring them."))
        self.assertTrue(self.tool("write", {"request": "nope", "text": "x"})[1])
        self.refused("POST", "ai/write", {"compose": {}, "change": "louder"})

    def test_what_the_user_typed_goes_whole_as_words_and_a_button_has_none(self):
        typed = "tell Priya yes" + " and that the usage numbers come on Friday" * 4
        self.ask("POST", "ai/write", {"compose": {"thread": "t-review"}, "instruction": typed})
        (started,) = self.fake.platform.started
        self.assertEqual(started["fields"], {"what": typed[:80], "words": typed})
        self.ask("POST", "ai/write", {"compose": {"thread": "t-review", "text": "Yes. Numbers Friday."},
                                      "change": "friendlier"})
        sends = [a for c, a in self.fake.platform.calls if c == "agents.send"]
        self.assertEqual((sends[-1]["kind"], sends[-1]["fields"]), ("write", {"what": "make it friendlier"}))

    def test_ask_ai_answers_in_the_panel_with_its_threads(self):
        got = self.ask("POST", "ai/ask", {"question": "When is my flight to Denver?"})
        (started,) = self.fake.platform.started
        self.assertIn("(Mail · ask: When is my flight to Denver?)", started["text"])
        self.assertEqual((started["kind"], started["fields"]),
                         ("ask", {"question": "When is my flight to Denver?", "words": "When is my flight to Denver?"}))
        self.ok("answer", {"request": got["request"], "answer": "Saturday at 8:05 AM.", "threads": ["t-flight"]},
                caller=started["channel"])
        (a,) = self.told("answer")
        self.assertEqual((a["answer"], [r["id"] for r in a["rows"]]), ("Saturday at 8:05 AM.", ["t-flight"]))

    def test_a_reminder_due_asks_for_a_follow_up_draft(self):
        self.app.store.remind("t-slides", time.time() - 1, "", 3)
        self.app.store._do("UPDATE reminders SET at = ? WHERE thread = 't-slides'", (time.time() - 4 * 86400,))
        self.app.tick()
        (started,) = self.fake.platform.started
        self.assertTrue(started["text"].startswith("(Mail · follow-up: Slides for Monday)"))
        self.ok("draft", {"thread": "t-slides", "text": "Hi Priya, just checking on the slides."},
                caller=started["channel"])
        (d,) = self.ask("GET", "state")["drafts"]
        self.assertEqual((d["by_name"], d["why"], d["to"][0]["address"]), ("Mail's AI", "follow-up",
                                                                           "priya@northwind.example"))

    def test_a_busy_terminal_waits_and_is_tried_again(self):
        self.app._tell_agent("(Mail · ask: x)", {"kind": "ask", "fields": {"question": "x"}})
        ch = self.fake.platform.started[0]["channel"]
        with mock.patch.object(self.fake.platform, "_agents_send", side_effect=Busy("terminal busy")):
            self.assertTrue(self.app._tell_agent("(Mail · ask: y)", {"kind": "ask", "fields": {"question": "y"}}))
        self.assertEqual(len(self.app._outbox), 1)
        self.app._send_later()
        self.assertIn((ch, "(Mail · ask: y)"), self.fake.platform.sent)

    def test_a_question_goes_whole_as_words_beside_its_short_line(self):
        question = "Which of the invoices from Northwind this quarter are still unpaid, and who sent each of them?"
        self.ask("POST", "ai/ask", {"question": question})
        (started,) = self.fake.platform.started
        self.assertEqual(started["fields"], {"question": question[:80], "words": question})

    def test_a_message_kept_for_later_starts_its_agent_with_its_kind(self):
        said = {"kind": "followup", "fields": {"subject": "Slides for Monday"}}
        self.app._later("(Mail · follow-up: Slides for Monday)", said, "followup:t-slides")
        self.app._send_later()                                  # no agent yet: the resend starts it, as Mail's message
        (started,) = self.fake.platform.started
        self.assertEqual((started["text"], started["kind"], started["fields"]),
                         ("(Mail · follow-up: Slides for Monday)", "followup", {"subject": "Slides for Monday"}))

    def test_with_its_agent_off_the_ai_says_so(self):
        with mock.patch.dict(os.environ, {be.AGENT_ENV: "off"}):
            got = self.refused("POST", "ai/ask", {"question": "Anything?"})
        self.assertIn("AI is off", got["message"])


class JobsTest(Base):
    """(Galaxia's apps protocol 1.19) Mail's own work as jobs: a triage batch, a follow-up to draft -- each on a new agent
    of the instance's own (here.agents.job), its turn waited for, then closed; nothing sent to Mail's agent. Mail's own
    agent is never a job's. c1 attached, not Mail's own."""

    jobs = True

    def setUp(self):
        super().setUp()
        from galaxia_app import parts
        patcher = mock.patch.object(parts, "JOB_EVERY", 0.02)
        patcher.start()
        self.addCleanup(patcher.stop)

    def until(self, test, seconds=5.0):
        end = time.time() + seconds
        while not test() and time.time() < end:
            time.sleep(0.01)
        return test()

    def started(self, n=1):
        self.assertTrue(self.until(lambda: len(self.fake.platform.started) >= n), self.fake.platform.started)
        return self.fake.platform.started[n - 1]

    def end_turn(self, channel):
        """Its turn over -- after the job has seen it at work: a turn over before it was ever seen so is no end
        (agents.job's guard against a message not there yet)."""
        def looks():
            return sum(1 for c, a in list(self.fake.platform.calls) if c == "agents.state" and a.get("channel") == channel)
        self.fake.platform.set_state(channel, status="running", turn_over=False)
        seen = looks()
        self.assertTrue(self.until(lambda: looks() > seen), "the job looked at it at work")
        self.fake.platform.set_state(channel, status="idle", turn_over=True)
        self.assertTrue(self.until(lambda: channel in self.fake.platform.agents_closed), "its job's agent closed")
        self.assertTrue(self.until(lambda: not self.app._jobs_running))

    def test_triage_runs_on_an_agent_of_its_own_closed_once_its_turn_is_over(self):
        self.app.triage_first = 0
        self.app.tick()
        job = self.started()
        self.assertEqual((job["name"], job["kind"]), ("Mail · sorting", "triage"))
        self.assertTrue(job["text"].startswith("(Mail · triage: "))
        self.assertIn("### thread t-budget", job["text"])
        self.assertIn("t-budget", self.told("triaging")[-1]["threads"])
        got = self.ok("triage", {"threads": [{"id": "t-budget", "split": "important", "summary": "Keep the $18k?"}]},
                      caller=job["channel"])
        self.assertEqual(got, "Sorted 1 thread.")
        self.end_turn(job["channel"])
        self.assertEqual(self.fake.platform.sent, [])                       # nothing sent to an agent the user talks to
        self.assertIn(job["channel"], self.app.store.setting("job_agents"))
        self.assertNotEqual(self.app._agent_channel(), job["channel"])        # never kept as Mail's own agent

    def test_a_batch_it_left_unsorted_is_asked_again_at_once_then_no_more(self):
        self.app.triage_first = 0
        self.app.tick()
        first = self.started()
        asked = set(self.app._triaging)
        self.ok("triage", {"threads": [{"id": "t-budget", "split": "other"}]}, caller=first["channel"])
        self.end_turn(first["channel"])                                     # (the rest never sorted)
        self.assertEqual(self.app._triaging, {})                            # not shown as being sorted any more
        self.assertEqual(set(self.app._queue[:len(asked) - 1]), asked - {"t-budget"})
        self.app._triage_at = 0
        self.app.tick()
        second = self.started(2)
        self.assertNotIn("### thread t-budget", second["text"])
        self.end_turn(second["channel"])                                    # (unsorted again: each asked twice now)
        self.assertFalse(set(self.app._queue) & (asked - {"t-budget"}))     # not asked a third time

    def test_one_triage_job_at_a_time(self):
        self.app.triage_first = 0
        self.app.tick()
        job = self.started()
        self.app._triage_at = 0
        self.app._triaging.clear()                                          # (as if gone stale meanwhile)
        self.app._queue_untriaged()
        self.app.tick()
        time.sleep(0.1)
        self.assertEqual(len(self.fake.platform.started), 1)                # no second job while the first runs
        self.assertTrue(self.app._queue)                                    # its batch queued again, for after
        self.end_turn(job["channel"])

    def test_a_reminder_due_drafts_its_follow_up_on_a_job(self):
        self.app.store.remind("t-slides", time.time() - 1, "", 3)
        self.app.store._do("UPDATE reminders SET at = ? WHERE thread = 't-slides'", (time.time() - 4 * 86400,))
        self.app.tick()
        job = self.started()
        self.assertEqual((job["name"], job["kind"], job["fields"]),
                         ("Mail · follow-up", "followup", {"subject": "Slides for Monday"}))
        self.ok("draft", {"thread": "t-slides", "text": "Hi Priya, just checking on the slides."}, caller=job["channel"])
        self.end_turn(job["channel"])
        (d,) = self.ask("GET", "state")["drafts"]
        self.assertEqual((d["by_name"], d["why"]), ("Mail's AI", "follow-up"))

    def test_its_own_agent_is_found_first_and_never_a_job_s(self):
        self.app.store.set_setting("job_agents", ["j-old"])
        self.fake.attach(self.inst, "j-old", own=True)                       # (a job's agent from before: its own too)
        self.fake.attach(self.inst, "m1", own=True)                          # Mail's own
        self.app.triage_first = 0
        self.app.tick()
        job = self.started()
        self.assertEqual(self.app._agent_channel(), "m1")                    # found and kept before the job started
        self.end_turn(job["channel"])
        self.app.store.set_setting("agent", None)
        self.assertEqual(self.app._agent()[1], "m1")                         # never the job's, old or new

    def test_with_its_agent_held_a_job_is_kept_as_its_tests_hold_it(self):
        with mock.patch.dict(os.environ, {be.AGENT_ENV: "hold"}):
            self.app.triage_first = 0
            self.app.tick()
        (held,) = self.app.held_asks
        self.assertEqual(held["said"]["kind"], "triage")
        self.assertEqual(self.fake.platform.started, [])

    def test_a_galaxia_that_runs_no_jobs_gets_it_sent_to_its_agent(self):
        self.app.jobs = None
        with mock.patch.object(self.fake.galaxia, "has", lambda call: call != "agents.close"):
            self.app.triage_first = 0
            self.app.tick()
        (started,) = self.fake.platform.started                             # its agent started with it, as before
        self.assertEqual((started["name"], started["kind"]), ("Mail", "triage"))


class SettingsTest(Base):
    def test_settings_are_checked_kept_and_told(self):
        s = self.ask("POST", "settings", {"undo_seconds": 20, "signature": "Jordan\nNorthwind", "images": "always",
                                          "tell_agents": "none", "notify": False, "summary_in_list": False})["settings"]
        self.assertEqual((s["undo_seconds"], s["images"], s["tell_agents"]), (20, "always", "none"))
        self.assertEqual(self.ask("GET", "state")["settings"]["signature"], "Jordan\nNorthwind")
        self.assertTrue(self.told("settings"))
        for bad in ({"undo_seconds": 7}, {"tell_agents": "some"}, {"images": "never"}, {"vips": ["nope"]},
                    {"ai": {"magic": True}}):
            self.refused("POST", "settings", bad)

    def test_the_sample_is_made_again_on_reset(self):
        self.ask("POST", "act", {"action": "done", "threads": ["t-budget"]})
        self.ask("POST", "settings", {"undo_seconds": 30})
        self.ask("POST", "sample/reset")
        self.assertIn("t-budget", self.ids("split:important"))
        self.assertEqual(self.ask("GET", "state")["settings"]["undo_seconds"], 10)
        self.assertTrue(self.told("reset"))

    def test_the_sample_goes_offline_on_request_and_comes_back(self):
        self.ask("POST", "sample/offline", {"offline": True})
        self.app.sync()
        self.assertEqual(self.app.status, "offline")
        self.assertEqual(self.told("status")[-1]["setup"]["status"], "offline")
        self.assertIn("t-budget", self.ids("split:important"))            # (what is kept, still shown)
        self.ask("POST", "sample/offline", {"offline": False})
        self.app.sync()
        self.assertEqual(self.app.status, "connected")
        self.assertEqual(self.told("status")[-1]["setup"]["status"], "connected")
        self.refused("POST", "sample/offline", {"account": "nobody@example.org"})

    def test_sample_mail_can_be_delivered_and_sign_in_adds_a_made_up_account(self):
        self.ask("POST", "sample/deliver", {"from": "leo", "subject": "Hello"})
        got = self.ask("POST", "connect", {"client_json": "{}"})      # (no Google: the next sample account, at once)
        self.assertEqual(got["auth_url"], "")
        self.assertEqual([a["address"] for a in got["setup"]["accounts"]],
                         ["jordan@northwind.example", "jordan.lee@inbox.example"])
        self.assertEqual(got["setup"]["default"], "a1")
        self.refused("POST", "disconnect")


class PiecesTest(unittest.TestCase):
    def test_clean_takes_out_scripts_handlers_and_js_links_and_sees_remote_pictures(self):
        html, remote = clean('<p onclick="x()">Hi<script>alert(1)</script></p><a href="javascript:evil()">a</a>'
                             '<img src="https://t.example/p.gif"><iframe src="x"></iframe><meta http-equiv="refresh" '
                             'content="0;url=https://e.example"><style>b{background:url(https://e.example/x.png)}</style>')
        self.assertNotIn("script", html)
        self.assertNotIn("onclick", html)
        self.assertNotIn("javascript", html)
        self.assertNotIn("iframe", html)
        self.assertNotIn("refresh", html)
        self.assertTrue(remote)
        self.assertEqual(clean('<p style="color:red">plain</p>'), ('<p style="color:red">plain</p>', False))

    def test_build_a_reply_and_read_it_back_as_gmail_would(self):
        raw = mime.build({"to": ["Maya Chen <maya@example.com>"], "cc": "leo@example.com", "subject": "Re: Budget",
                          "text": "Yes.", "html": "<p>Yes.</p>", "in_reply_to": "<a@x>", "references": "<z@x>"},
                         {"name": "Jordan Lee", "address": "jordan@northwind.example"},
                         [("notes.txt", "text/plain", b"hello")])
        import email
        import email.policy
        m = email.message_from_bytes(raw, policy=email.policy.default)
        self.assertEqual(m["References"], "<z@x> <a@x>")
        self.assertEqual(m["In-Reply-To"], "<a@x>")
        self.assertEqual(m["To"], "Maya Chen <maya@example.com>")
        self.assertEqual([p.get_filename() for p in m.iter_attachments()], ["notes.txt"])

    def test_parse_a_gmail_resource(self):
        import base64
        def b(s):
            return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")
        got = mime.parse_gmail({"id": "m1", "threadId": "t1", "labelIds": ["INBOX", "UNREAD"], "snippet": "Hi &amp; bye",
                                "internalDate": "1790000000000", "payload": {
                                    "mimeType": "multipart/mixed", "headers": [
                                        {"name": "From", "value": "Maya Chen <Maya@Example.com>"},
                                        {"name": "Subject", "value": "Budget"}, {"name": "To", "value": "a@b.example"}],
                                    "parts": [{"mimeType": "multipart/alternative", "parts": [
                                        {"mimeType": "text/plain", "headers": [], "body": {"data": b("Hi there")}},
                                        {"mimeType": "text/html", "headers": [], "body": {"data": b("<p>Hi there</p>")}}]},
                                        {"mimeType": "application/pdf", "filename": "a.pdf", "headers": [],
                                         "body": {"attachmentId": "att1", "size": 9}}]}})
        self.assertEqual(got["from"], {"name": "Maya Chen", "address": "maya@example.com"})
        self.assertEqual((got["text"], got["html"], got["snippet"]), ("Hi there", "<p>Hi there</p>", "Hi & bye"))
        self.assertEqual(got["attachments"][0]["id"], "att1")
        self.assertEqual(got["date"], 1790000000.0)


if __name__ == "__main__":
    unittest.main()
