"""Mail's numbers are the mailbox's, not the cache's: on the tests' fake Google (fake_google.py), with a mailbox much
bigger than what the first sync keeps (FIRST_FILL), the split tabs count the whole inbox (the census: Gmail's lists of
ids, paged), and the inbox, the folders and the user's labels show Gmail's own numbers (labels.get) -- after the first
sync, after new mail, after what Mail does (at once, and after the next sync) and after changes made elsewhere; a split
list scrolled past what's kept fetches the next threads; and a quiet sync asks Gmail for nothing more than its
history."""
import time
import unittest
from unittest import mock

from fake_google import ME
from galaxia_mail import backend as be
from test_google import GoogleBase

NOW = time.time()
FILL = 20                     # (FIRST_FILL in these tests: the inbox is many times bigger)


def kind_of(i: int) -> tuple:
    """The made-up mailbox's i-th thread: its sender and labels -- a mix of categories, important, unread, and some
    archived, starred, spam, trash and labelled."""
    labels = ["INBOX"]
    sender = f"Sender {i} <person{i}@mail{i % 7}.example>"
    if i % 5 == 0:
        labels.append("CATEGORY_PROMOTIONS")
        sender = f"Shop {i} <deals@shop{i % 3}.example>"
    elif i % 7 == 0:
        labels.append(("CATEGORY_UPDATES", "CATEGORY_SOCIAL", "CATEGORY_FORUMS")[i % 3])
    if i % 4 == 0:
        labels.append("IMPORTANT")
    if i % 3 == 0:
        labels.append("UNREAD")
    if i % 11 == 0:
        sender = f"Pat Lee <pat.lee@northwind.example>"
    if i % 13 == 0:
        labels.remove("INBOX")                                  # (archived)
    if i % 17 == 0:
        labels.append("STARRED")
    if i % 19 == 0:
        labels = [x for x in labels if x != "INBOX"] + ["SPAM"]
    if i % 23 == 0:
        labels = [x for x in labels if x != "INBOX"] + ["TRASH"]
    return sender, labels


class CountsTest(GoogleBase):
    def setUp(self):
        p = mock.patch.object(be, "FIRST_FILL", FILL)
        p.start()
        self.addCleanup(p.stop)
        super().setUp()
        self.g.page_most = 37                                   # (every list of ids takes several pages)
        self.label = next(lb["id"] for lb in self.g.labels if lb["name"] == "Receipts")

    def more_mail(self):
        self.g.labels.append({"id": "Label_7", "name": "Receipts", "type": "user"})
        for i in range(1, 161):
            sender, labels = kind_of(i)
            if i % 9 == 0:
                labels.append("Label_7")
            self.g.deliver(sender, f"Subject {i}", f"Message {i}.", labels=tuple(labels), when=NOW - i * 3600)

    # -- the truth, read from the fake mailbox itself

    def truth(self, own=()):
        """Each split's {total, unread} over the whole inbox, as Mail splits a thread (its own splits first, then
        Gmail's categories); `own`: (split id, a sender's domain) of the user's own."""
        box = self.g.boxes[ME]
        out = {s: {"total": 0, "unread": 0} for s in ("important", "other", "news", "notifications")}
        for tid, msgs in self.g._by_thread(box).items():
            has = set().union(*[set(m["labelIds"]) for m in msgs])
            if "INBOX" not in has or has & {"SPAM", "TRASH"}:
                continue
            froms = " ".join(h["value"] for m in msgs for h in m["payload"]["headers"] if h["name"] == "From")
            mine = [sid for sid, dom in own if dom in froms]
            s = (mine[0] if mine else "news" if "CATEGORY_PROMOTIONS" in has else
                 "notifications" if has & {"CATEGORY_UPDATES", "CATEGORY_SOCIAL", "CATEGORY_FORUMS"} else
                 "important" if "IMPORTANT" in has else "other")
            x = out.setdefault(s, {"total": 0, "unread": 0})
            x["total"] += 1
            x["unread"] += "UNREAD" in has
        return out

    def gmail(self, label):
        c = self.g.count(label)
        return {"total": c["threadsTotal"], "unread": c["threadsUnread"]}

    def check(self, counts=None, own=()):
        c = counts or self.ask("GET", "state")["counts"]
        want = self.truth(own)
        self.assertEqual({k: v for k, v in c["splits"].items() if v["total"] or k in want}, want)
        for name, lid in be.COUNTED:
            if name != "drafts":
                self.assertEqual(c["folders"][name], self.gmail(lid), name)
        self.assertEqual(c["folders"]["inbox"]["total"], sum(x["total"] for x in want.values()))
        self.assertEqual(c["folders"]["inbox"]["unread"], sum(x["unread"] for x in want.values()))
        self.assertEqual(c["labels"][f"a1/{self.label}"], self.gmail(self.label))
        self.assertEqual(c["accounts"]["a1"]["unread"], self.gmail("INBOX")["unread"])
        return c

    def kept_inbox(self):
        return len(self.app.store.threads_with("INBOX", without=("SPAM", "TRASH"), most=10000))

    # -- the tests

    def test_the_first_sync_counts_the_whole_mailbox_from_lists_of_ids(self):
        self.g.calls.clear()
        self.app.sync()
        self.assertEqual(self.app.status, "connected", self.app.error)
        c = self.check()
        self.assertGreater(c["folders"]["inbox"]["total"], 4 * self.kept_inbox())        # (most of it not kept)
        # the census paged through Gmail's lists of ids (37 a call here); no thread fetched for it
        lists = [x for x in self.g.calls if x[:2] == ("GET", "threads")]
        self.assertGreaterEqual(len(lists), 8)
        fetched = [x for x in self.g.calls if x[0] == "GET" and x[1].startswith("threads/")]
        self.assertLessEqual(len(fetched), FILL + 3 * 30)
        self.assertEqual(sum(1 for x in self.g.calls if x[1].startswith("labels/")), len(be.COUNTED) + 1)

    def test_a_quiet_sync_asks_only_for_the_history(self):
        self.app.sync()
        self.g.calls.clear()
        self.app.sync()
        self.assertEqual({x[1] for x in self.g.calls}, {"history"})     # (the loop's own sync may come too)

    def test_new_mail_and_changes_made_elsewhere_are_counted(self):
        self.app.sync()
        self.g.deliver("Deals <deals@shop1.example>", "Sale", "Half off.", labels=("INBOX", "UNREAD",
                                                                                   "CATEGORY_PROMOTIONS"))
        self.g.deliver("Ana Ruiz <ana@mail2.example>", "Lunch?", "Tomorrow?", labels=("INBOX", "UNREAD", "IMPORTANT"))
        self.g.calls.clear()
        self.app.sync()
        self.check()
        self.assertFalse([x for x in self.g.calls if x[:2] == ("GET", "threads")])     # (no census: it adds up)
        # elsewhere: an old thread (not kept) archived, another read, another labelled, one moved to spam
        old = [t for t in self.g.thread_ids() if self.app.store.thread(t) is None and "INBOX" in self.g.labels_of(t)]
        unread_old = next(t for t in old if "UNREAD" in self.g.labels_of(t))
        self.g.relabel(old[0], remove=["INBOX"])
        self.g.relabel(unread_old, remove=["UNREAD"])
        self.g.relabel(old[2], add=[self.label])
        self.g.relabel(old[3], add=["SPAM"], remove=["INBOX"])
        self.app.sync()
        self.check()

    def test_what_mail_does_is_counted_at_once_and_after_the_next_sync(self):
        self.app.sync()
        rows = self.ask("GET", "list", query={"view": "split:important"})["rows"]
        unread = next(r for r in rows if r["unread"])
        read = next(r for r in rows if not r["unread"])
        for action, tid in (("read", unread["id"]), ("unread", read["id"]), ("done", read["id"]),
                            ("star", unread["id"]), ("label", unread["id"])):
            got = self.ask("POST", "act", {"action": action, "threads": [tid], "label": "Receipts"})
            told = [x for _, x in self.fake.platform.told if x.get("kind") == "threads"]
            self.check(told[-1]["counts"])                       # (at once, before Gmail is asked again)
            self.assertTrue(got["ok"])
        self.app.sync()
        self.check()

    def test_a_split_and_the_inbox_page_past_what_is_kept(self):
        self.app.sync()
        want = self.truth()
        got = self.ask("GET", "list", query={"view": "split:other", "most": 10})
        self.assertEqual(len(got["rows"]), 10)
        self.assertGreater(got["behind"], 0)
        kept = sum(1 for t in self.app.store.threads_with("INBOX", without=("SPAM", "TRASH"), most=10000)
                   if self.app.split_of(t) == "other")
        self.g.calls.clear()
        got = self.ask("GET", "list", query={"view": "split:other", "most": 500, "past": 1})
        self.assertEqual(len(got["rows"]), want["other"]["total"])
        self.assertEqual(got["behind"], 0)
        self.assertEqual(sum(1 for x in self.g.calls if x[1].startswith("threads/")), want["other"]["total"] - kept)
        lasts = [r["last"] for r in got["rows"]]
        self.assertEqual(lasts, sorted(lasts, reverse=True))                       # (newest first)
        self.assertTrue(all(r["split"] == "other" for r in got["rows"]))
        # the inbox: a page at a time
        got = self.ask("GET", "list", query={"view": "inbox", "most": 60, "past": 1})
        self.assertEqual(len(got["rows"]), 60)
        total = sum(x["total"] for x in want.values())
        self.assertEqual(got["behind"], total - len(self.app.store.threads_with("INBOX", without=("SPAM", "TRASH"),
                                                                                  most=10000)))
        self.check()                                             # (what's fetched counted once)

    def test_the_users_own_split_is_counted_over_the_whole_inbox(self):
        self.app.sync()
        self.ask("POST", "settings", {"splits": [{"name": "Northwind", "kind": "domain",
                                                  "value": "northwind.example"}]})
        sid = self.ask("GET", "state")["settings"]["splits"][0]["id"]
        self.app.sync()
        c = self.check(own=[(sid, "northwind.example")])
        self.assertGreater(c["splits"][sid]["total"], sum(1 for t in self.app.store.threads_with(
            "INBOX", most=10000) if self.app.split_of(t) == sid))                 # (more than the kept ones)


if __name__ == "__main__":
    unittest.main()
