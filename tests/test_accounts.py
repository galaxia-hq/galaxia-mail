"""Mail with several accounts: on the tests' fake Google (fake_google.py, two users) -- each account signed in with
the same OAuth client, syncing on its own (one signed out or offline while the other keeps going), a reply going from
the account (and the address) its thread came to, the agents' tools with and without `account`, an account removed,
and the mail of a Mail from before accounts carried over as its first account -- and on the sample's two mailboxes:
the unified inbox and one account at a time, actions across accounts, the AI's batches and what agents are told
naming the account."""
import json
import os
import shutil
import sqlite3
import tempfile
import time
import unittest
import urllib.parse
import urllib.request
from unittest import mock

from galaxia_app.testing import FakeGalaxia

from fake_google import ME, FakeGoogle
from galaxia_mail import backend as be
from galaxia_mail.providers import google
from galaxia_mail.providers.sample import Sample

FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = "jordan.lee@inbox.example"
ALIAS = "jordan@lee-family.example"


def visit(url: str) -> str:
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.read().decode()


class Helpers:
    def ask(self, method, path, body=None, query=None):
        status, got = self.fake.json(self.inst, method, path, body, query)
        self.assertLess(status, 400, got)
        return got

    def refused(self, method, path, body=None, query=None):
        status, got = self.fake.json(self.inst, method, path, body, query)
        self.assertGreaterEqual(status, 400, got)
        return got

    def tool(self, name, args, caller="c1"):
        got = self.fake.tool(self.inst, name, args, caller)
        text = "\n".join(c.get("text", "") for c in got["content"] if c.get("type") == "text")
        self.assertFalse(got["isError"], text)
        return text

    def subjects(self, view, account=None):
        q = {"view": view, **({"account": account} if account else {})}
        return [r["subject"] for r in self.ask("GET", "list", query=q)["rows"]]


@unittest.skipUnless(google.available(), "google-auth and google-auth-oauthlib aren't installed")
class GoogleAccountsTest(Helpers, unittest.TestCase):
    """Two Google accounts, both signed in through the panel's sign-in with one OAuth client."""

    def setUp(self):
        self.g = FakeGoogle().start()
        self.addCleanup(self.g.stop)
        self.g.add_user(HOME, send_as=[ALIAS])
        self.data = tempfile.mkdtemp(prefix="mail-a-")
        self.addCleanup(shutil.rmtree, self.data, True)
        env = {k: v for k, v in os.environ.items() if k not in (be.AGENT_ENV, "GALAXIA_MAIL_PROVIDER")}
        env[google.API_ENV] = self.g.api
        env["OAUTHLIB_INSECURE_TRANSPORT"] = "1"
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.g.deliver("Maya Chen <maya.chen@northwind.example>", "Q3 budget", "Can you confirm by Thursday?",
                       labels=("INBOX", "UNREAD", "IMPORTANT"))
        self.g.deliver("Ana Lee <ana.lee@inbox.example>", "Sunday dinner", "Coming Sunday?",
                       labels=("INBOX", "UNREAD", "IMPORTANT"), to=HOME)
        self.g.deliver("Sam Ortiz <sam.ortiz@example.org>", "Trail run", "Saturday?",
                       labels=("INBOX", "IMPORTANT"), to=ALIAS)
        self.start()

    def start(self):
        made = []
        self.fake = FakeGalaxia(lambda gx: made.append(be.setup(gx)), folder=FOLDER, data=self.data, home=self.data)
        self.app = made[0]
        self.app.triage_first = 1e9
        self.app.sync_every = 3600
        self.addCleanup(self.fake.close)
        self.addCleanup(self.app.stop)
        self.inst = self.fake.open()
        self.fake.platform.panels[self.inst.id] = 1
        self.fake.attach(self.inst, "c1")

    def sign_in(self, code, client_json=""):
        got = self.ask("POST", "connect", {"client_json": client_json})
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(got["auth_url"]).query))
        page = visit(q["redirect_uri"] + "?" + urllib.parse.urlencode({"code": code, "state": q["state"]}))
        self.assertIn("Signed in to Mail", page)

    def both(self):
        self.sign_in("good-code", json.dumps(self.g.client()))
        self.sign_in("code-jordan.lee")              # (the client kept: the second account needs no JSON)
        self.app.sync()

    def shared(self, name):
        with open(os.path.join(self.data, "google", name)) as f:
            return json.load(f)

    def test_two_accounts_signed_in_with_one_client_sync_into_one_inbox(self):
        self.both()
        setup = self.ask("GET", "setup")
        self.assertEqual([(a["key"], a["address"], a["status"]) for a in setup["accounts"]],
                         [("a1", ME, "connected"), ("a2", HOME, "connected")])
        self.assertEqual(setup["default"], "a1")
        self.assertEqual(self.shared("client.json")["installed"]["client_id"], "test-client.apps.example")  # (once)
        self.assertEqual({a: self.shared(f"accounts/{a}.json")["refresh_token"] for a in (ME, HOME)},
                         {ME: "rt-good", HOME: "rt-jordan.lee"})
        self.assertEqual(sorted(self.subjects("split:important")), ["Q3 budget", "Sunday dinner", "Trail run"])
        self.assertEqual(sorted(self.subjects("split:important", "a2")), ["Sunday dinner", "Trail run"])
        self.assertEqual(self.subjects("split:important", ME), ["Q3 budget"])
        counts = self.ask("GET", "state")["counts"]
        self.assertEqual(counts["splits"]["important"]["total"], 3)
        self.assertEqual({k: c["unread"] for k, c in counts["accounts"].items()}, {"a1": 1, "a2": 1})
        rows = self.ask("GET", "list", query={"view": "inbox"})["rows"]
        self.assertEqual({r["subject"]: r["account"] for r in rows},
                         {"Q3 budget": "a1", "Sunday dinner": "a2", "Trail run": "a2"})
        a2 = next(a for a in setup["accounts"] if a["key"] == "a2")
        self.assertEqual([x["address"] for x in a2["send_as"]], [HOME, ALIAS])
        # signing in again to an account Mail has: its tokens renewed, no third account
        self.sign_in("code-jordan.lee")
        self.assertEqual(len(self.ask("GET", "setup")["accounts"]), 2)

    def test_one_account_signed_out_or_offline_never_stops_the_other(self):
        self.both()
        self.g.revoke(ME)
        self.g.deliver("Ana Lee <ana.lee@inbox.example>", "Dessert?", "Pie or cake?", to=HOME)
        self.app.sync()
        st = {a["key"]: a["status"] for a in self.ask("GET", "setup")["accounts"]}
        self.assertEqual(st, {"a1": "expired", "a2": "connected"})
        self.assertIn("Dessert?", self.subjects("inbox"))
        self.assertIn("Q3 budget", self.subjects("inbox"))               # (a1's mail, as kept)
        told = [m for _, m in self.fake.platform.told if m.get("kind") == "status"]
        self.assertEqual({a["key"]: a["status"] for a in told[-1]["setup"]["accounts"]}["a1"], "expired")
        # its own actions refused, the other account's done
        tid1 = next(r["id"] for r in self.ask("GET", "list", query={"view": "inbox"})["rows"]
                    if r["subject"] == "Q3 budget")
        self.refused("POST", "act", {"action": "done", "threads": [tid1]})
        tid2 = next(r["id"] for r in self.ask("GET", "list", query={"view": "inbox"})["rows"]
                    if r["subject"] == "Dessert?")
        self.ask("POST", "act", {"action": "done", "threads": [tid2]})
        self.assertNotIn("INBOX", self.g.labels_of(tid2, HOME))

    def test_a_reply_goes_from_its_threads_account_and_the_address_it_came_to(self):
        self.both()
        self.ask("POST", "settings", {"undo_seconds": 0})
        rows = {r["subject"]: r for r in self.ask("GET", "list", query={"view": "inbox"})["rows"]}
        run = self.ask("GET", "thread", query={"id": rows["Trail run"]["id"]})["thread"]
        self.assertEqual((run["account"], run["reply_from"]), ("a2", ALIAS))
        # the panel's reply, with its From: sent in a2's mailbox, from the alias
        last = run["messages"][-1]
        self.ask("POST", "send", {"compose": {"account": "a2", "from": ALIAS, "to": [last["from"]],
                                              "subject": "Re: Trail run", "text": "Yes!", "thread": run["id"],
                                              "in_reply_to": last["message_id"]}})
        sent = [x for x in self.g.boxes[HOME].messages.values() if "SENT" in x["labelIds"]]
        self.assertEqual(len(sent), 1)
        heads = {h["name"]: h["value"] for h in sent[0]["payload"]["headers"]}
        self.assertIn(ALIAS, heads["From"])
        self.assertEqual(sent[0]["threadId"], run["id"])
        self.assertFalse([x for x in self.g.messages.values() if "SENT" in x["labelIds"]])   # (none from a1)
        # a From the account doesn't send from: refused
        self.refused("POST", "send", {"compose": {"account": "a1", "from": ALIAS, "to": ["x@example.org"],
                                                  "text": "Hi"}})
        # an agent's reply draft: from the thread's account and address, kept in its Gmail Drafts
        got = self.tool("draft", {"thread": rows["Sunday dinner"]["id"], "text": "I'll bring pie."})
        self.assertIn(f"It will go from {HOME}", got)
        (d,) = self.ask("GET", "state")["drafts"]
        self.assertEqual((d["data"]["account"], d["data"]["from"]), ("a2", HOME))
        self.assertEqual(len(self.g.boxes[HOME].drafts), 1)
        self.assertEqual(len(self.g.drafts), 0)
        # a new message: the default account, or the one named
        self.assertIn(f"from {ME}", self.tool("draft", {"to": ["sam.ortiz@example.org"], "subject": "Hi",
                                                         "text": "Hello"}))
        got = self.tool("draft", {"to": ["sam.ortiz@example.org"], "subject": "Hi", "text": "Hello",
                                  "account": ALIAS})
        self.assertIn(f"It will go from {ALIAS} (the account {HOME})", got)

    def test_the_tools_cover_every_account_unless_one_is_named(self):
        self.both()
        overview = self.tool("read", {})
        self.assertIn(f"The user's accounts: {ME}, the default; {HOME}.", overview)
        self.assertIn(f"(account {HOME})", overview)
        self.assertIn(f"(account {ME})", overview)
        mine = self.tool("read", {"account": HOME})
        self.assertIn("Sunday dinner", mine)
        self.assertNotIn("Q3 budget", mine)
        hits = self.tool("search", {"query": "in:inbox"})
        self.assertIn("3 threads match 'in:inbox' across every account", hits)
        hits = self.tool("search", {"query": "in:inbox", "account": ME})
        self.assertIn(f"1 thread match 'in:inbox' in {ME}", hits)
        self.assertNotIn("Sunday dinner", hits)
        tid = next(r["id"] for r in self.ask("GET", "list", query={"view": "inbox"})["rows"]
                   if r["subject"] == "Sunday dinner")
        self.assertIn(f"Account: {HOME}; a reply goes from {HOME}", self.tool("read", {"thread": tid}))
        text, err = self.fake.text(self.inst, "label", {"threads": [tid], "action": "star", "account": ME}, "c1"), None
        self.assertIn("isn't in", text)
        self.tool("label", {"threads": [tid], "action": "star", "account": HOME})
        self.assertIn("STARRED", self.g.labels_of(tid, HOME))
        bad = self.fake.text(self.inst, "search", {"query": "x", "account": "nobody@example.org"}, "c1")
        self.assertIn(f"the user's accounts are {ME}, {HOME}", bad)

    def test_an_account_removed_forgets_its_sign_in_and_its_mail(self):
        self.both()
        self.ask("POST", "account/update", {"account": "a2", "name": "Home", "color": "#188038",
                                            "signature": "Jordan"})
        self.ask("POST", "account/default", {"account": "a2"})
        setup = self.ask("GET", "setup")
        a2 = next(a for a in setup["accounts"] if a["key"] == "a2")
        self.assertEqual((a2["shown"], a2["color"], a2["signature"], setup["default"]),
                         ("Home", "#188038", "Jordan", "a2"))
        self.refused("POST", "account/update", {"account": "a2", "color": "blue"})
        setup = self.ask("POST", "account/remove", {"account": "a2"})["setup"]
        self.assertEqual([a["key"] for a in setup["accounts"]], ["a1"])
        self.assertEqual(setup["default"], "a1")
        self.assertEqual(sorted(os.listdir(os.path.join(self.data, "google", "accounts"))), [f"{ME}.json"])
        self.assertEqual(self.g.revoked, ["rt-jordan.lee"])
        self.assertEqual(self.subjects("inbox"), ["Q3 budget"])
        self.assertEqual(self.app.store.all_ids("a2"), [])
        self.ask("POST", "account/remove", {"account": ME})              # the last one: signed out of Mail
        self.assertEqual(os.listdir(os.path.join(self.data, "google", "accounts")), [])
        self.assertEqual(self.ask("GET", "setup")["status"], "off")


@unittest.skipUnless(google.available(), "google-auth and google-auth-oauthlib aren't installed")
class CarriedOverTest(Helpers, unittest.TestCase):
    """A Mail from before accounts: one mailbox in mail.db and credentials.json, carried over as the first."""

    def test_the_old_mailbox_becomes_the_first_account(self):
        g = FakeGoogle().start()
        self.addCleanup(g.stop)
        got = g.deliver("Maya Chen <maya.chen@northwind.example>", "Q3 budget", "Can you confirm?",
                        labels=("INBOX", "UNREAD", "IMPORTANT"))
        data = tempfile.mkdtemp(prefix="mail-old-")
        self.addCleanup(shutil.rmtree, data, True)
        with open(os.path.join(data, be.CREDENTIALS), "w") as f:
            json.dump(g.kept(), f)                       # (its old shape: one refresh token, at the top)
        db = sqlite3.connect(os.path.join(data, "mail.db"))
        db.executescript("""
            CREATE TABLE threads (id TEXT PRIMARY KEY, data TEXT NOT NULL, labels TEXT NOT NULL DEFAULT '',
                last REAL NOT NULL DEFAULT 0, unread INTEGER NOT NULL DEFAULT 0, history TEXT NOT NULL DEFAULT '',
                fetched REAL NOT NULL DEFAULT 0);
            CREATE TABLE ai (thread TEXT PRIMARY KEY, split TEXT NOT NULL DEFAULT '', marks TEXT NOT NULL DEFAULT
                '[]', summary TEXT NOT NULL DEFAULT '', replies TEXT NOT NULL DEFAULT '[]', upto TEXT NOT NULL
                DEFAULT '', at REAL NOT NULL DEFAULT 0);
            CREATE TABLE settings (k TEXT PRIMARY KEY, v TEXT NOT NULL);""")
        tid = got["threadId"]
        old = {"id": tid, "history": "1", "messages": [{
            "id": got["id"], "thread_id": tid, "labels": ["INBOX", "UNREAD", "IMPORTANT"],
            "from": {"name": "Maya Chen", "address": "maya.chen@northwind.example"},
            "to": [{"name": "", "address": ME}], "cc": [], "subject": "Q3 budget", "date": time.time() - 60,
            "text": "Can you confirm?", "snippet": "Can you confirm?", "attachments": []}]}
        db.execute("INSERT INTO threads VALUES (?, ?, ' INBOX UNREAD IMPORTANT ', ?, 1, '1', 0)",
                   (tid, json.dumps(old), time.time() - 60))
        db.execute("INSERT INTO ai (thread, split, summary) VALUES (?, 'important', 'Maya needs a yes by Thursday')",
                   (tid,))
        for k, v in (("account", {"address": ME, "name": ""}), ("cursor", "1001"),
                     ("settings", {"signature": "Jordan", "undo_seconds": 5})):
            db.execute("INSERT INTO settings VALUES (?, ?)", (k, json.dumps(v)))
        db.commit()
        db.close()
        env = {k: v for k, v in os.environ.items() if k not in (be.AGENT_ENV, "GALAXIA_MAIL_PROVIDER")}
        env[google.API_ENV] = g.api
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        made = []
        self.fake = FakeGalaxia(lambda gx: made.append(be.setup(gx)), folder=FOLDER, data=data, home=data)
        app = made[0]
        app.sync_every = 3600
        self.addCleanup(self.fake.close)
        self.addCleanup(app.stop)
        self.inst = self.fake.open()
        # before any sync: the old mail is there, as the first account's, with what the AI said of it
        setup = self.ask("GET", "setup")
        self.assertEqual([(a["key"], a["address"], a["signature"]) for a in setup["accounts"]],
                         [("a1", ME, "Jordan")])
        (row,) = self.ask("GET", "list", query={"view": "split:important"})["rows"]
        self.assertEqual((row["id"], row["account"], row["summary"]), (tid, "a1", "Maya needs a yes by Thursday"))
        self.assertEqual(self.ask("GET", "state")["settings"]["undo_seconds"], 5)
        with open(os.path.join(data, "google", "accounts", f"{ME}.json")) as f:     # (moved into the shared folder)
            kept = json.load(f)
        self.assertEqual((kept["refresh_token"], kept["apps"]), ("rt-good", ["mail"]))
        app.sync()
        self.assertEqual(app.status, "connected", app.error)
        self.assertEqual(app.store.setting("cursor:a1") != "", True)
        self.assertEqual(self.subjects("inbox"), ["Q3 budget"])


class SampleAccountsTest(Helpers, unittest.TestCase):
    """The sample's two mailboxes (work and personal), as two accounts."""

    def setUp(self):
        self.data = tempfile.mkdtemp(prefix="mail-s-")
        self.addCleanup(shutil.rmtree, self.data, True)
        env = {k: v for k, v in os.environ.items() if k not in (be.AGENT_ENV, "GALAXIA_MAIL_PROVIDER")}
        env[be.AGENT_ENV] = "hold"
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.work, self.home = Sample(self.data), Sample(self.data, box="personal")
        made = []
        self.fake = FakeGalaxia(lambda g: made.append(be.setup(g, [self.work, self.home])), folder=FOLDER,
                                data=self.data, home=self.data)
        self.app = made[0]
        self.app.triage_first = 1e9
        self.app.sync_every = 3600
        self.addCleanup(self.fake.close)
        self.addCleanup(self.app.stop)
        self.inst = self.fake.open()
        self.fake.platform.panels[self.inst.id] = 1
        self.app.sync()
        self.fake.attach(self.inst, "c1")

    def test_all_inboxes_and_each_account(self):
        everything = self.subjects("split:important")
        self.assertIn("Q3 budget: final numbers", everything)
        self.assertIn("Sunday dinner at Mom's?", everything)
        self.assertNotIn("Sunday dinner at Mom's?", self.subjects("split:important", "a1"))
        self.assertEqual(self.subjects("split:important", "a2"), ["Sunday dinner at Mom's?", "Saturday trail run"])
        self.assertEqual(self.subjects("sent", "a2"), ["Saturday trail run", "Photos from the hike"])
        state = self.ask("GET", "state")
        accts = state["accounts"]
        self.assertEqual([(a["shown"], a["address"]) for a in accts],
                         [("Work", "jordan@northwind.example"), ("Personal", "jordan.lee@inbox.example")])
        self.assertEqual([lb["name"] for lb in accts[1]["labels"]], ["Family", "Receipts"])
        c = state["counts"]
        self.assertEqual(c["splits"]["important"]["total"],
                         c["accounts"]["a1"]["splits"]["important"]["total"] +
                         c["accounts"]["a2"]["splits"]["important"]["total"])
        self.assertEqual(self.subjects("label:a2/Label_family"), ["Sunday dinner at Mom's?"])
        self.assertNotIn("Your order has shipped", self.subjects("label:a1/Label_receipts"))
        self.assertIn("Your order has shipped", self.subjects("label:a2/Label_receipts"))
        # a search: both accounts, or one
        both = {r["account"] for r in self.ask("GET", "list", query={"view": "search:trail"})["rows"]}
        self.assertEqual(both, {"a1", "a2"})
        one = {r["account"] for r in self.ask("GET", "list", query={"view": "search:trail", "account": "a2"})["rows"]}
        self.assertEqual(one, {"a2"})

    def test_actions_on_threads_of_two_accounts_and_a_label_by_its_name(self):
        self.ask("POST", "act", {"action": "label", "threads": ["t-budget", "p-shipped"], "label": "Receipts"})
        self.assertIn("Label_receipts", set().union(*[set(m["labels"]) for m in self.work.thread("t-budget")["messages"]]))
        self.ask("POST", "act", {"action": "label", "threads": ["t-review", "p-dinner"], "label": "Later"})
        lw = {lb["name"]: lb["id"] for lb in self.work.labels()}
        lh = {lb["name"]: lb["id"] for lb in self.home.labels()}
        self.assertIn(lw["Later"], set().union(*[set(m["labels"]) for m in self.work.thread("t-review")["messages"]]))
        self.assertIn(lh["Later"], set().union(*[set(m["labels"]) for m in self.home.thread("p-dinner")["messages"]]))
        got = self.ask("POST", "act", {"action": "done", "threads": ["t-budget", "p-dinner"]})
        self.assertNotIn("t-budget", [r["id"] for r in self.ask("GET", "list", query={"view": "inbox"})["rows"]])
        self.ask("POST", "act", got["undo"])
        inbox = [r["id"] for r in self.ask("GET", "list", query={"view": "inbox"})["rows"]]
        self.assertIn("t-budget", inbox)
        self.assertIn("p-dinner", inbox)

    def test_the_ai_sorts_every_accounts_mail_in_one_batch_and_new_mail_names_its_account(self):
        self.app.triage_first = 0
        self.app.tick()
        (held,) = self.app.held_asks
        self.assertIn("inboxes (Work: jordan@northwind.example, Personal: jordan.lee@inbox.example", held["text"])
        self.assertIn("### thread p-dinner (account jordan.lee@inbox.example)", held["text"])
        self.assertIn("### thread t-budget (account jordan@northwind.example)", held["text"])
        self.ask("POST", "settings", {"tell_agents": "all", "vips": ["ana.lee@inbox.example"]})
        from galaxia_mail.providers.sample import P
        self.home.deliver(P["ana"], "Dessert?", "Pie or cake?")
        self.app.sync()
        said = [r["payload"]["text"] for r in self.fake.platform.rows if r["type"] == "context_stream"]
        self.assertTrue(any(t.startswith("New mail to jordan.lee@inbox.example from Ana Lee") for t in said), said)
        notes = json.dumps(getattr(self.fake.platform, "notices", []), ensure_ascii=False)
        self.assertIn("Ana Lee · VIP · Personal", notes)

    def test_compose_from_either_account_and_a_sample_account_added_and_removed(self):
        self.ask("POST", "settings", {"undo_seconds": 0})
        self.ask("POST", "send", {"compose": {"from": "hiring@northwind.example", "to": ["aiko.tanaka@example.net"],
                                              "subject": "Next steps", "text": "Thanks!"}})
        sent = self.work.thread([t for t, _ in self.work.list_threads("", ["SENT"], 1)[0]][0])
        self.assertEqual(sent["messages"][-1]["from"]["address"], "hiring@northwind.example")
        aiko = self.ask("GET", "thread", query={"id": "t-aiko"})["thread"]
        self.assertEqual(aiko["reply_from"], "hiring@northwind.example")
        got = self.ask("POST", "connect", {})
        self.assertEqual([a["shown"] for a in got["setup"]["accounts"]], ["Work", "Personal", "Fernwood"])
        self.assertIn("Quote: 200 copies, saddle-stitched", self.subjects("split:important"))
        self.refused("POST", "connect", {})                             # (no more made-up accounts)
        self.ask("POST", "account/remove", {"account": "jordan@fernwood.example"})
        self.assertNotIn("Quote: 200 copies, saddle-stitched", self.subjects("split:important"))
        self.assertEqual(len(self.ask("GET", "setup")["accounts"]), 2)


if __name__ == "__main__":
    unittest.main()
