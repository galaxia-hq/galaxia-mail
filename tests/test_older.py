"""The AI sorts new mail only, and older mail when the user asks ("Also sort older mail", sort_older): a period's
inbox listed, its unsorted threads sorted in the usual batches after new mail, each once, its progress said, Off
stopping it, and a restart going on where it left off. On the sample mailbox, its accounts set as connected "now"
(so its made-up inbox is older mail, as a Google account's inbox is at sign-in)."""
import os
import re
import shutil
import tempfile
import time
import unittest
from unittest import mock

from galaxia_app.testing import FakeGalaxia

import made_up_inbox
from galaxia_mail import backend as be
from galaxia_mail.providers.sample import ME, P, Sample
from galaxia_mail.store import Store
from test_mail import FOLDER

THREAD = re.compile(r"^### thread (\S+?)(?::| \()", re.M)


class OlderTest(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp(prefix="mail-o-")
        self.addCleanup(shutil.rmtree, self.data, True)
        env = {k: v for k, v in os.environ.items() if k not in (be.AGENT_ENV, "GALAXIA_MAIL_PROVIDER")}
        env[be.AGENT_ENV] = "hold"
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.sample = Sample(self.data)
        self.asked = []                                  # every thread asked, in order, across restarts

    def start(self, since=None):
        """Mail started on the data folder (again, for a restart): `since`, when its account was connected."""
        if since is not None:
            store = Store(os.path.join(self.data, "mail.db"))
            store.set_setting("sort_since:a1", since)
            store.close()
        made = []
        self.sample = Sample(self.data)                  # (as kept: a restart reads the mailbox again)
        self.fake = FakeGalaxia(lambda g: made.append(be.setup(g, self.sample)), folder=FOLDER, data=self.data,
                                home=self.data)
        self.app = made[0]
        self.app._stop.set()                             # (its loops stopped: the test turns its clock itself)
        self.app.triage_first = 0
        self.app.sync_every = 3600
        self.addCleanup(self.fake.close)
        self.addCleanup(self.app.stop)
        self.inst = self.fake.open()
        self.fake.platform.panels[self.inst.id] = 1
        self.app.sync()
        self.fake.attach(self.inst, "c1")
        self.held = 0
        self.at = time.time()

    def stop(self):
        self.app.stop()
        self.fake.close()

    def ask(self, method, path, body=None):
        status, got = self.fake.json(self.inst, method, path, body)
        self.assertLess(status, 400, got)
        return got

    def turn(self, answer=True):
        """One round: the older mail's step, a batch due -> the threads asked (and sorted, if `answer`)."""
        for _ in range(4):
            self.app._older_step()
        self.at += be.TRIAGE_EVERY + 1
        self.app._triage_due(self.at)
        new = self.app.held_asks[self.held:]
        self.held = len(self.app.held_asks)
        got = [t for h in new for t in THREAD.findall(h["text"])]
        self.asked += got
        if answer and got:
            text, err = self.fake.tool(self.inst, "triage", {"threads": [{"id": t, "split": "other"} for t in got]},
                                       "c1")["content"][0]["text"], False
            self.assertTrue(text.startswith("Sorted"), text)
        return got

    def drain(self, most=10):
        got = []
        for _ in range(most):
            batch = self.turn()
            if not batch:
                break
            got += batch
        return got

    def inbox(self, query=""):
        return {tid for tid, _ in self.sample.list_threads(query, ["INBOX"], 500)[0]}

    def test_by_default_only_new_mail_is_sorted(self):
        self.start(since=time.time())
        self.assertEqual(self.drain(), [])                 # (the inbox there when it was connected: not sorted)
        tid = self.sample.deliver(P["leo"], "Lunch?", "Free on Friday?")["thread_id"]
        self.app.sync()
        self.assertEqual(self.drain(), [tid])
        self.assertEqual(self.ask("GET", "state")["older"]["period"], "off")

    def test_each_period_sorts_its_unsorted_threads_once_and_says_how_far_it_is(self):
        self.start(since=time.time())
        self.ask("POST", "settings", {"sort_older": "week"})
        self.assertTrue(self.ask("GET", "state")["older"]["listing"])
        week = self.drain()
        self.assertEqual(set(week), self.inbox("newer_than:7d"))
        self.assertEqual(len(week), len(set(week)))
        o = self.ask("GET", "state")["older"]
        self.assertEqual((o["period"], o["listing"], o["done"], o["total"], o["requests"]),
                         ("week", False, len(week), len(week), 0))
        self.ask("POST", "settings", {"sort_older": "all"})              # (longer: on from where it was)
        more = self.drain()
        self.assertEqual(set(more), self.inbox() - set(week))
        self.assertEqual(len(self.asked), len(set(self.asked)))           # (none asked twice)
        told = [m for _, m in self.fake.platform.told if m.get("kind") == "older"]
        self.assertTrue(told and told[-1]["older"]["done"] == told[-1]["older"]["total"], told[-1:])
        self.assertEqual(self.fake.json(self.inst, "POST", "settings", {"sort_older": "never"})[0], 400)

    def test_new_mail_goes_first_and_off_stops_it(self):
        made_up_inbox.put(self.sample, ME)
        self.start(since=time.time() + 1)
        self.ask("POST", "settings", {"sort_older": "all"})
        first = self.turn()
        self.assertEqual(len(first), be.TRIAGE_MOST)
        tid = self.sample.deliver(P["leo"], "Lunch?", "Free on Friday?")["thread_id"]
        self.app.sync()
        second = self.turn(answer=False)
        self.assertEqual(second[0], tid)                                  # (new mail before older mail)
        self.assertFalse(set(first) & set(second))
        self.fake.tool(self.inst, "triage", {"threads": [{"id": t, "split": "other"} for t in second]}, "c1")
        self.ask("POST", "settings", {"sort_older": "off"})
        self.assertEqual(self.drain(), [])
        o = self.ask("GET", "state")["older"]
        self.assertEqual((o["period"], o["total"]), ("off", 0))

    def test_a_restart_goes_on_where_it_left_off(self):
        made_up_inbox.put(self.sample, ME)
        self.start(since=time.time() + 1)
        self.ask("POST", "settings", {"sort_older": "all"})
        first = self.turn()
        self.assertEqual(len(first), be.TRIAGE_MOST)
        self.stop()
        self.start()
        rest = self.drain()
        self.assertEqual(set(first) | set(rest), self.inbox())
        self.assertFalse(set(first) & set(rest))
        o = self.ask("GET", "state")["older"]
        self.assertEqual((o["done"], o["total"]), (len(self.inbox()), len(self.inbox())))


if __name__ == "__main__":
    unittest.main()
