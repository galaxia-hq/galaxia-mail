"""Mail's side of the Google sign-in it shares with Calendar (google_home.py: <home>/google/), against the tests' fake
Google (fake_google.py; never Google's servers) with "the other app" played by google_home.Shared as Calendar: one
sign-in asking for both apps' scopes; an account the other app signed in taken up with no click; one lacking Mail's
access offered and connected with one click (an incremental consent); removing one keeps it for the other app (and
Mail doesn't take it up again), the last app's removal revokes it; a client file found in the downloads used with one
click; "Set it up for me" with its agent's asks held (GALAXIA_MAIL_AGENT=hold); a lapsed sign-in notified."""
import json
import os
import shutil
import tempfile
import time
import unittest
import urllib.parse
import urllib.request
from unittest import mock

from galaxia_app.testing import FakeGalaxia

from fake_google import ME, FakeGoogle
from galaxia_mail import backend as be
from galaxia_mail import google_home as gh
from galaxia_mail.providers import google

FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAL = ["https://www.googleapis.com/auth/calendar"]
MAIL = list(google.SCOPES)


def visit(url: str) -> str:
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.read().decode()


@unittest.skipUnless(google.available(), "google-auth and google-auth-oauthlib aren't installed")
class SharedSignInTest(unittest.TestCase):
    hold = False

    def setUp(self):
        self.g = FakeGoogle().start()
        self.addCleanup(self.g.stop)
        self.g.deliver("Maya Chen <maya.chen@northwind.example>", "Q3 budget", "Can you confirm by Thursday?",
                       labels=("INBOX", "UNREAD", "IMPORTANT"))
        self.home = tempfile.mkdtemp(prefix="mail-home-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.data = os.path.join(self.home, "apps", "mail", "data")
        os.makedirs(self.data)
        self.downloads = tempfile.mkdtemp(prefix="mail-dl-")
        self.addCleanup(shutil.rmtree, self.downloads, True)
        env = {k: v for k, v in os.environ.items() if k not in (be.AGENT_ENV, "GALAXIA_MAIL_PROVIDER")}
        env.update({google.API_ENV: self.g.api, "OAUTHLIB_INSECURE_TRANSPORT": "1", gh.DOWNLOADS_ENV: self.downloads})
        if self.hold:
            env[be.AGENT_ENV] = "hold"
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cal = gh.Shared(self.home, "calendar", CAL)          # the other app, as Calendar uses the folder
        self.cal.register()

    def start(self):
        made = []
        self.fake = FakeGalaxia(lambda gx: made.append(be.setup(gx)), folder=FOLDER, data=self.data, home=self.home)
        self.app = made[0]
        self.app.triage_first = 1e9
        self.app.sync_every = 3600
        self.addCleanup(self.fake.close)
        self.addCleanup(self.app.stop)
        self.inst = self.fake.open()
        self.fake.platform.panels[self.inst.id] = 1

    def ask(self, method, path, body=None, query=None):
        status, got = self.fake.json(self.inst, method, path, body, query)
        self.assertLess(status, 400, got)
        return got

    def consent(self, auth_url, code="good-code", granted=None):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(auth_url).query))
        if granted:
            self.g.granting[code] = granted
        self.assertIn("Signed in to Mail", visit(q["redirect_uri"] + "?" + urllib.parse.urlencode(
            {"code": code, "state": q["state"]})))
        return q

    def accounts(self):
        return [(a["address"], a["status"]) for a in self.ask("GET", "setup")["accounts"]]

    def google_client(self, cid="123-abc.apps.googleusercontent.com"):
        c = self.g.client()
        c["installed"]["client_id"] = cid
        return c


class SignInTest(SharedSignInTest):
    def test_one_sign_in_asks_for_both_apps_and_the_other_app_takes_the_account_up(self):
        self.start()
        got = self.ask("POST", "connect", {"client_json": json.dumps(self.g.client())})
        q = self.consent(got["auth_url"], granted=MAIL + CAL)
        self.assertEqual(q["scope"].split(), MAIL + CAL)                    # Mail's scopes and Calendar's
        self.assertEqual(q["include_granted_scopes"], "true")
        self.app.sync()
        self.assertEqual(self.accounts(), [(ME, "connected")])
        f = self.cal.account(ME)
        self.assertEqual((f["apps"], f["refresh_token"]), (["mail"], "rt-good"))
        self.assertTrue(self.cal.covers(f))                                # Calendar has its access: no click there
        self.assertEqual(gh.client_id(self.cal.client()), "test-client.apps.example")
        self.cal.join(ME)                                                  # (Calendar takes it up)
        self.app.look_shared()
        self.assertEqual(self.ask("GET", "setup")["accounts"][0]["others"], ["Calendar"])

    def test_an_account_the_other_app_signed_in_is_taken_up_with_no_click(self):
        self.cal.set_client(self.g.client())
        self.start()
        self.assertEqual(self.accounts(), [])
        self.cal.save(ME, "rt-good", MAIL + CAL, self.cal.client())       # signed in from Calendar
        self.app.look_shared()
        self.app.sync()
        self.assertEqual(self.accounts(), [(ME, "connected")])
        self.assertEqual(self.cal.account(ME)["apps"], ["calendar", "mail"])
        self.assertEqual([r["subject"] for r in self.ask("GET", "list", query={"view": "inbox"})["rows"]], ["Q3 budget"])
        # a new refresh token the other app got (it signed in again) is taken up too
        self.g.refresh_tokens["rt-new"] = ME
        self.cal.save(ME, "rt-new", MAIL + CAL, self.cal.client())
        self.app.look_shared()
        self.assertEqual(self.app.accounts["a1"].rt, "rt-new")
        # its file gone (removed by hand): signed out here
        os.remove(os.path.join(self.home, "google", "accounts", f"{ME}.json"))
        self.app.look_shared()
        self.assertEqual(self.accounts(), [(ME, "expired")])

    def test_an_account_without_mails_access_is_offered_and_one_click_connects_it(self):
        self.cal.set_client(self.g.client())
        self.cal.save(ME, "rt-good", CAL, self.cal.client())              # signed in before Mail was installed
        self.start()
        setup = self.ask("GET", "setup")
        self.assertEqual((setup["accounts"], setup["google"]["offers"]), ([], [ME]))
        got = self.ask("POST", "connect", {"address": ME})
        q = self.consent(got["auth_url"], granted=MAIL + CAL)
        self.assertEqual((q["login_hint"], q["scope"].split()), (ME, MAIL + CAL))
        self.app.sync()
        setup = self.ask("GET", "setup")
        self.assertEqual(([(a["address"], a["status"]) for a in setup["accounts"]], setup["google"]["offers"]),
                         ([(ME, "connected")], []))
        f = self.cal.account(ME)
        self.assertEqual((f["apps"], sorted(f["scopes"])), (["calendar", "mail"], sorted(MAIL + CAL)))

    def test_removed_from_mail_it_stays_for_calendar_and_the_last_removal_revokes_it(self):
        self.start()
        self.consent(self.ask("POST", "connect", {"client_json": json.dumps(self.g.client())})["auth_url"],
                     granted=MAIL + CAL)
        self.cal.join(ME)
        self.app.look_shared()
        setup = self.ask("POST", "account/remove", {"account": ME})["setup"]
        self.assertEqual((setup["accounts"], setup["google"]["offers"]), ([], []))
        f = self.cal.account(ME)
        self.assertEqual((f["apps"], f["left"], self.g.revoked), (["calendar"], ["mail"], []))
        self.app.look_shared()                                            # (not taken up again by itself)
        self.assertEqual(self.accounts(), [])
        self.cal.save(ME, "rt-good", MAIL + CAL, self.cal.client())       # Calendar signs in to it again: still not
        self.app.look_shared()
        self.assertEqual(self.accounts(), [])
        self.assertEqual(self.cal.leave(ME), ([], True))
        self.assertEqual(self.g.revoked, ["rt-good"])
        # Mail's own account, not used by Calendar: removing it revokes it
        self.g.refresh_tokens["rt-good"] = ME
        self.consent(self.ask("POST", "connect", {})["auth_url"])
        self.ask("POST", "account/remove", {"account": ME})
        self.assertEqual(self.g.revoked, ["rt-good", "rt-good"])
        self.assertFalse(os.path.exists(os.path.join(self.home, "google", "accounts", f"{ME}.json")))

    def test_mails_own_sign_in_from_before_moves_in_for_calendar_to_use(self):
        # (the user's home today: Mail signed in with a client pasted by hand; Calendar not signed in)
        with open(os.path.join(self.data, be.CREDENTIALS), "w") as f:
            json.dump({"client": self.g.client(), "home": self.home,
                       "accounts": {"a1": self.g.account()}}, f)
        from galaxia_mail.store import Store
        s = Store(os.path.join(self.data, "mail.db"))
        s.set_setting("accounts", [{"key": "a1", "address": ME, "name": "", "label": "", "color": "#1a73e8",
                                    "signature": "", "box": ""}])
        s.close()
        self.start()
        self.app.sync()
        self.assertEqual(self.accounts(), [(ME, "connected")])
        self.assertEqual(gh.client_id(self.cal.client()), "test-client.apps.example")   # Calendar needs no client
        f = self.cal.account(ME)
        self.assertEqual((f["apps"], f["refresh_token"]), (["mail"], "rt-good"))
        self.assertFalse(self.cal.covers(f))                 # Calendar offers "Connect": one consent click
        self.assertEqual(sorted(os.listdir(self.data)), sorted(["credentials.moved.json", "mail.db", "mail.db-shm",
                                                                "mail.db-wal"]))
        self.app.stop()                                      # started again: nothing moves twice, nothing is lost
        self.start()
        self.app.sync()
        self.assertEqual(self.accounts(), [(ME, "connected")])

    def test_a_client_in_the_downloads_is_used_with_one_click(self):
        self.start()
        self.assertIsNone(self.ask("GET", "setup")["google"]["found"])
        mine = os.path.join(self.downloads, "galaxia-google-client.json")
        with open(mine, "w") as f:
            json.dump(self.google_client(), f)
        self.app._found_at = 0
        self.app.look_shared()
        told = [m for _, m in self.fake.platform.told if m.get("kind") == "status"]
        self.assertEqual(told[-1]["setup"]["google"]["found"], {"name": "galaxia-google-client.json", "where": "Downloads"})
        self.assertNotIn("test-secret", json.dumps(told))
        got = self.ask("POST", "google/use_found", {"name": "galaxia-google-client.json", "where": "Downloads"})
        self.assertIn("scope=", got["auth_url"])
        self.assertTrue(os.path.exists(mine))                          # (the user's Downloads: only read)
        self.assertEqual(gh.client_id(self.cal.client()), "123-abc.apps.googleusercontent.com")
        self.assertEqual(self.ask("GET", "setup")["google"]["found"], None)
        status, got = self.fake.json(self.inst, "POST", "google/use_found", {"name": "nope.json", "where": "Downloads"})
        self.assertEqual(status, 400)


class SetItUpTest(SharedSignInTest):
    hold = True

    def tool(self, args):
        got = self.fake.tool(self.inst, "setup", args, "mail-agent")
        return "\n".join(c.get("text", "") for c in got["content"] if c.get("type") == "text")

    def test_set_it_up_for_me_its_agent_reports_the_user_does_their_turns_and_the_client_lands(self):
        self.start()
        auto = self.ask("POST", "google/auto")["setup"]["google"]["auto"]
        self.assertTrue(auto["running"])
        text = self.app.held_asks[-1]["text"]
        self.assertTrue(text.startswith(f"(Mail · setup: Make a Google sign-in client in the Browser) request {auto['request']}"))
        self.assertEqual(self.app.held_asks[-1]["said"]["kind"], "setup")
        req = auto["request"]
        self.assertIn("Go on", self.tool({"request": req, "step": "browser", "state": "done"}))
        self.tool({"request": req, "step": "login", "state": "your_turn"})
        st = self.ask("GET", "setup")["google"]["auto"]
        self.assertEqual([s["state"] for s in st["steps"]][:3], ["done", "your_turn", "todo"])
        self.tool({"request": req, "step": "publish", "state": "your_turn", "need": "addresses"})
        status, got = self.fake.json(self.inst, "POST", "google/auto/answer", {"addresses": "not an address"})
        self.assertEqual(status, 400)
        self.ask("POST", "google/auto/answer", {"addresses": "dana@example.com, dana@home.example"})
        self.assertIn("dana@example.com, dana@home.example", self.app.held_asks[-1]["text"])
        self.tool({"request": req, "step": "client", "state": "done"})
        folder = os.path.join(self.home, "apps", "browser", "data", "downloads")
        os.makedirs(folder)
        path = os.path.join(folder, "client_secret_123-abc.apps.googleusercontent.com.json")
        with open(path, "w") as f:
            json.dump(self.google_client(), f)
        self.app.look_shared()                                        # (the loop's look: the download taken)
        st = self.ask("GET", "setup")
        self.assertEqual((st["google"]["auto"]["result"], st["client"][:8]), ("ready", "123-abc."))
        self.assertFalse(os.path.exists(path))                         # (the Browser's copy deleted)
        self.assertIn("has the client already", self.tool({"request": req, "step": "download", "state": "done"}))
        told = json.dumps([m for _, m in self.fake.platform.told]) + json.dumps(self.app.held_asks)
        self.assertNotIn("test-secret", told)
        # signing in goes on from there
        self.consent(self.ask("POST", "connect", {})["auth_url"])
        self.app.sync()
        self.assertEqual(self.accounts(), [(ME, "connected")])

    def test_cancel_stops_it_and_its_agent_is_told_to_stop(self):
        self.start()
        req = self.ask("POST", "google/auto")["setup"]["google"]["auto"]["request"]
        st = self.ask("POST", "google/auto/cancel")["setup"]["google"]["auto"]
        self.assertEqual((st["running"], st["result"]), (False, "cancelled"))
        self.assertIn("cancelled", self.tool({"request": req, "step": "login", "state": "done"}))
        self.assertIsNone(self.ask("POST", "google/auto/dismiss")["setup"]["google"]["auto"])


class LapsedTest(SharedSignInTest):
    def test_a_lapsed_sign_in_is_notified_once_and_signing_in_again_clears_it(self):
        self.start()
        self.consent(self.ask("POST", "connect", {"client_json": json.dumps(self.g.client())})["auth_url"])
        self.app.sync()
        self.g.revoke()
        self.app.sync()
        self.app.sync()
        notes = [n for n in self.fake.platform.notices if n["key"] == "signin:a1"]
        self.assertEqual(len(notes), 1)
        self.assertEqual((notes[0]["title"], notes[0]["where"]), ("Mail: sign in again", {"signin": "a1"}))
        self.g.refresh_tokens["rt-good"] = ME
        self.consent(self.ask("POST", "connect", {"address": ME})["auth_url"])
        self.app.sync()
        self.assertEqual(self.accounts(), [(ME, "connected")])
        self.assertIn("signin:a1", [k for _, k in self.fake.platform.cleared])


if __name__ == "__main__":
    unittest.main()
