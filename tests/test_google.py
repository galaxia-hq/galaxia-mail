"""Mail on Gmail -- providers/google.py -- against the tests' fake Google (fake_google.py: Gmail's REST API and the
OAuth token endpoint on 127.0.0.1; never Google's servers): the loopback sign-in with PKCE, the tokens kept and
refreshed, an expired or revoked sign-in, the network gone and back, and the backend's sync, sending, drafts,
attachments and labels through it."""
import json
import os
import shutil
import stat
import tempfile
import time
import unittest
import urllib.parse
import urllib.request
from unittest import mock

from galaxia_app.testing import FakeGalaxia

from fake_google import FakeGoogle
from galaxia_mail import backend as be
from galaxia_mail.providers import google

FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def visit(url: str) -> str:
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.read().decode()


@unittest.skipUnless(google.available(), "google-auth and google-auth-oauthlib aren't installed")
class GoogleBase(unittest.TestCase):
    signed_in = True

    def setUp(self):
        self.g = FakeGoogle().start()
        self.addCleanup(self.g.stop)
        self.data = tempfile.mkdtemp(prefix="mail-g-")
        self.addCleanup(shutil.rmtree, self.data, True)
        env = {k: v for k, v in os.environ.items() if k not in (be.AGENT_ENV, "GALAXIA_MAIL_PROVIDER")}
        env[google.API_ENV] = self.g.api
        env["OAUTHLIB_INSECURE_TRANSPORT"] = "1"          # (the fake's token endpoint is plain http)
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.g.deliver("Maya Chen <maya.chen@northwind.example>", "Q3 budget", "Can you confirm by Thursday?",
                       labels=("INBOX", "UNREAD", "IMPORTANT"))
        self.g.deliver("The Weekly Byte <hello@weeklybyte.example>", "This week", "News.",
                       labels=("INBOX", "CATEGORY_PROMOTIONS"))
        self.more_mail()
        if self.signed_in:
            with open(os.path.join(self.data, be.CREDENTIALS), "w") as f:
                json.dump(self.g.kept(), f)
        made = []
        self.fake = FakeGalaxia(lambda gx: made.append(be.setup(gx)), folder=FOLDER, data=self.data, home=self.data)
        self.app = made[0]
        self.app.triage_first = 1e9
        self.app.sync_every = 3600
        self.addCleanup(self.fake.close)
        self.addCleanup(self.app.stop)
        self.inst = self.fake.open()
        self.fake.platform.panels[self.inst.id] = 1

    def more_mail(self):
        """The mailbox filled further before Mail starts (a test's own)."""

    def ask(self, method, path, body=None, query=None):
        status, got = self.fake.json(self.inst, method, path, body, query)
        self.assertLess(status, 400, got)
        return got

    def shared(self, name="accounts/jordan@example.com.json"):
        """A file of the sign-in Mail shares with the other apps (<home>/google/: google_home.py)."""
        with open(os.path.join(self.data, "google", name)) as f:
            return json.load(f)


class GmailTest(GoogleBase):
    def test_it_signs_in_with_the_refresh_token_syncs_and_keeps_the_new_token(self):
        self.app.sync()
        self.assertEqual(self.app.status, "connected", self.app.error)
        self.assertEqual(self.app.account["address"], "jordan@example.com")
        rows = self.ask("GET", "list", query={"view": "split:important"})["rows"]
        self.assertEqual([r["subject"] for r in rows], ["Q3 budget"])
        self.assertEqual([r["subject"] for r in self.ask("GET", "list", query={"view": "split:news"})["rows"]],
                         ["This week"])
        # what Mail kept itself before moved into the shared folder: the client and the account's refresh token, each
        # readable by the user only (access tokens stay in memory); the old file kept aside
        acct = self.shared()
        self.assertEqual((acct["refresh_token"], acct["apps"], acct["client_id"]),
                         ("rt-good", ["mail"], "test-client.apps.example"))
        self.assertNotIn("token", acct)
        for name in ("accounts/jordan@example.com.json", "client.json"):
            mode = stat.S_IMODE(os.stat(os.path.join(self.data, "google", name)).st_mode)
            self.assertEqual(mode, 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.data, "google")).st_mode), 0o700)
        self.assertFalse(os.path.exists(os.path.join(self.data, be.CREDENTIALS)))
        self.assertTrue(os.path.exists(os.path.join(self.data, be.MOVED)))

    def test_new_mail_arrives_by_history_and_is_told(self):
        self.app.sync()
        self.g.deliver("Sam Ortiz <sam.ortiz@example.org>", "Coffee?", "Tuesday?", labels=("INBOX", "UNREAD"))
        self.app.sync()
        self.assertIn(("GET", "history"), self.g.calls)
        subjects = [r["subject"] for r in self.ask("GET", "list", query={"view": "inbox"})["rows"]]
        self.assertIn("Coffee?", subjects)
        self.assertTrue([m for _, m in self.fake.platform.told if m.get("kind") == "new"])

    def test_a_reply_is_sent_in_its_thread_and_a_draft_is_kept(self):
        self.app.sync()
        self.ask("POST", "settings", {"undo_seconds": 0})
        (row,) = self.ask("GET", "list", query={"view": "split:important"})["rows"]
        t = self.ask("GET", "thread", query={"id": row["id"]})["thread"]
        last = t["messages"][-1]
        self.ask("POST", "send", {"compose": {"to": [last["from"]], "subject": "Re: Q3 budget", "text": "Confirmed.",
                                              "html": "<p>Confirmed.</p>", "thread": row["id"],
                                              "in_reply_to": last["message_id"]}})
        sent = [m for m in self.g.messages.values() if "SENT" in m["labelIds"]]
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]["threadId"], row["id"])
        heads = {h["name"]: h["value"] for h in sent[0]["payload"]["headers"]}
        self.assertEqual(heads["In-Reply-To"], last["message_id"])
        got = self.ask("POST", "draft/save", {"compose": {"to": ["leo@lumen-studio.example"], "subject": "Prints",
                                                           "text": "Ready?"}})
        self.assertIn(got["draft_id"], self.g.drafts)
        self.ask("POST", "draft/delete", {"draft_id": got["draft_id"]})
        self.assertNotIn(got["draft_id"], self.g.drafts)

    def test_labels_archive_and_trash_reach_gmail(self):
        self.app.sync()
        (row,) = self.ask("GET", "list", query={"view": "split:news"})["rows"]
        self.ask("POST", "act", {"action": "done", "threads": [row["id"]]})
        self.assertNotIn("INBOX", self.g.labels_of(row["id"]))
        self.ask("POST", "act", {"action": "label", "threads": [row["id"]], "label": "Reading"})
        self.assertIn("Reading", [lb["name"] for lb in self.g.labels])
        self.ask("POST", "act", {"action": "trash", "threads": [row["id"]]})
        self.assertIn("TRASH", self.g.labels_of(row["id"]))

    def test_an_attachment_is_fetched_from_gmail_and_read_by_an_agent(self):
        got = self.g.deliver("Leo Park <leo@lumen-studio.example>", "Notes", "Attached.", attach=(
            "notes.txt", "text/plain", b"Bring the funnel numbers."))
        self.app.sync()
        t = self.app.store.thread(got["threadId"])
        att = t["messages"][0]["attachments"][0]
        self.assertEqual(att["name"], "notes.txt")
        r = self.fake.request(self.inst, "GET", "attachment", {"m": t["messages"][0]["id"], "a": att["id"]})
        self.assertEqual(r.status, 200)
        self.fake.attach(self.inst, "c1")
        got = self.fake.text(self.inst, "read", {"attachment": f"{t['messages'][0]['id']}/{att['id']}"}, "c1")
        self.assertIn("Bring the funnel numbers.", got)

    def test_an_expired_access_token_is_refreshed_on_its_own(self):
        self.app.sync()
        before = self.app.provider.creds.token
        self.g.expire()                                     # Google refuses the access token now: 401
        self.g.deliver("Sam Ortiz <sam.ortiz@example.org>", "Hi", "Hello", labels=("INBOX",))
        self.app.sync()
        self.assertEqual(self.app.status, "connected", self.app.error)
        self.assertNotEqual(self.app.provider.creds.token, before)
        self.assertEqual(self.shared()["refresh_token"], "rt-good")

    def test_a_revoked_sign_in_says_sign_in_again(self):
        self.app.sync()
        self.g.revoke()
        self.app.sync()
        self.assertEqual(self.app.status, "expired")
        self.assertEqual(self.ask("GET", "setup")["status"], "expired")
        told = [m for _, m in self.fake.platform.told if m.get("kind") == "status"]
        self.assertEqual(told[-1]["setup"]["status"], "expired")

    def test_offline_then_back_on_its_own(self):
        self.app.sync()
        port = self.g.server.server_address[1]
        self.g.stop()
        self.app.sync()
        self.assertEqual(self.app.status, "offline")
        self.assertEqual(len(self.ask("GET", "list", query={"view": "inbox"})["rows"]), 2)   # (what's kept)
        self.g.start(port)
        self.app.sync()
        self.assertEqual(self.app.status, "connected")


class SignInTest(GoogleBase):
    signed_in = False

    def test_not_signed_in_says_so(self):
        self.app.sync()
        self.assertEqual(self.ask("GET", "setup")["status"], "off")

    def test_the_client_json_is_checked(self):
        for bad, said in (("not json", "client's JSON"), ('{"web": {"client_id": "x"}}', "Desktop app"),
                          ('{"installed": {}}', "client_id")):
            status, got = self.fake.json(self.inst, "POST", "connect", {"client_json": bad})
            self.assertEqual(status, 400)
            self.assertIn(said, got["message"])

    def test_loopback_sign_in_with_pkce_then_sync_then_disconnect(self):
        got = self.ask("POST", "connect", {"client_json": json.dumps(self.g.client())})
        url = urllib.parse.urlparse(got["auth_url"])
        q = dict(urllib.parse.parse_qsl(url.query))
        self.assertEqual(q["code_challenge_method"], "S256")
        self.assertEqual(q["access_type"], "offline")
        self.assertIn("gmail.send", q["scope"])
        self.assertTrue(q["redirect_uri"].startswith("http://127.0.0.1:"))
        # the pasted client kept as the shared one before the sign-in; no account yet
        self.assertEqual(self.shared("client.json")["installed"]["client_id"], "test-client.apps.example")
        self.assertFalse(os.listdir(os.path.join(self.data, "google", "accounts")))
        self.assertIn("didn't match", visit(q["redirect_uri"] + "?code=good-code&state=wrong"))
        page = visit(q["redirect_uri"] + "?" + urllib.parse.urlencode({"code": "good-code", "state": q["state"]}))
        self.assertIn("Signed in to Mail", page)
        self.assertEqual(self.shared()["refresh_token"], "rt-good")
        self.app.sync()
        self.assertEqual((self.app.status, self.app.account["address"]), ("connected", "jordan@example.com"))
        self.assertEqual(len(self.ask("GET", "list", query={"view": "inbox"})["rows"]), 2)
        setup = self.ask("POST", "disconnect")["setup"]
        self.assertEqual(setup["status"], "off")
        self.assertFalse(os.path.exists(os.path.join(self.data, "google", "accounts", "jordan@example.com.json")))
        self.assertFalse(os.path.exists(os.path.join(self.data, "google", "client.json")))   # (no app has an account)
        self.assertEqual(self.g.revoked, ["rt-good"])                  # (no other app used it: revoked at Google)
        self.assertEqual(self.app.store.all_ids(), [])

    def test_a_refused_consent_says_why(self):
        got = self.ask("POST", "connect", {"client_json": json.dumps(self.g.client())})
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(got["auth_url"]).query))
        page = visit(q["redirect_uri"] + "?" + urllib.parse.urlencode({"error": "access_denied", "state": q["state"]}))
        self.assertIn("couldn't sign in", page)
        self.assertEqual(self.app.status, "off")
        self.assertIn("access denied", self.app.error)


if __name__ == "__main__":
    unittest.main()
