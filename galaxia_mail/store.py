"""What Mail keeps, in its data folder (mail.db): a cache of the mailboxes (threads, with their messages, each kept
with the account it came from -- an account's key, as the backend names it), and the app's own state, which Gmail has no place for: what the AI said of each thread, snoozes, reminders, messages
held to send (undo send, send later), agents' drafts, contacts seen, recent searches, senders whose pictures are
shown, what agents did (to undo), questions and writing asked of the AI, and the settings. And each account's census:
every thread in its inbox, kept or not -- its id, where Gmail lists it (rank: newest first), whether it's unread, its
split by Gmail's categories (cat) and the user's own splits it is in (own) -- from Gmail's lists of ids alone, so the
split tabs count the whole inbox.

Every method is safe from any thread (one connection, one lock)."""

import json
import sqlite3
import threading
import time
import uuid
from typing import Dict, Iterable, List, Optional, Tuple

SCHEMA = """
CREATE TABLE IF NOT EXISTS threads (
    id TEXT PRIMARY KEY, data TEXT NOT NULL, labels TEXT NOT NULL DEFAULT '', last REAL NOT NULL DEFAULT 0,
    unread INTEGER NOT NULL DEFAULT 0, history TEXT NOT NULL DEFAULT '', fetched REAL NOT NULL DEFAULT 0,
    account TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS threads_last ON threads (last);
CREATE TABLE IF NOT EXISTS ai (
    thread TEXT PRIMARY KEY, split TEXT NOT NULL DEFAULT '', marks TEXT NOT NULL DEFAULT '[]',
    summary TEXT NOT NULL DEFAULT '', replies TEXT NOT NULL DEFAULT '[]', upto TEXT NOT NULL DEFAULT '',
    at REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS snoozes (thread TEXT PRIMARY KEY, until REAL NOT NULL, at REAL NOT NULL,
    woke REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS reminders (thread TEXT PRIMARY KEY, due REAL NOT NULL, after TEXT NOT NULL DEFAULT '',
    days REAL NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'waiting', at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS outbox (id TEXT PRIMARY KEY, kind TEXT NOT NULL, at REAL NOT NULL, data TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'waiting', error TEXT NOT NULL DEFAULT '', made REAL NOT NULL, sent_id TEXT NOT NULL
    DEFAULT '');
CREATE TABLE IF NOT EXISTS drafts (id TEXT PRIMARY KEY, gmail_id TEXT NOT NULL DEFAULT '', thread TEXT NOT NULL
    DEFAULT '', kind TEXT NOT NULL DEFAULT 'new', data TEXT NOT NULL, by_channel TEXT NOT NULL DEFAULT '',
    by_name TEXT NOT NULL DEFAULT '', gatherer TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending',
    made REAL NOT NULL, done REAL, why TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS contacts (address TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '', seen INTEGER NOT NULL
    DEFAULT 0, wrote INTEGER NOT NULL DEFAULT 0, last REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS searches (q TEXT PRIMARY KEY, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS images_ok (sender TEXT PRIMARY KEY, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS activity (n INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, by_channel TEXT NOT NULL,
    by_name TEXT NOT NULL DEFAULT '', text TEXT NOT NULL, undo TEXT NOT NULL DEFAULT '{}', undone INTEGER NOT NULL
    DEFAULT 0);
CREATE TABLE IF NOT EXISTS asks (id TEXT PRIMARY KEY, kind TEXT NOT NULL, data TEXT NOT NULL, status TEXT NOT NULL
    DEFAULT 'waiting', answer TEXT NOT NULL DEFAULT '{}', made REAL NOT NULL, done REAL);
CREATE TABLE IF NOT EXISTS told (key TEXT PRIMARY KEY, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS settings (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS census (account TEXT NOT NULL, id TEXT NOT NULL, rank INTEGER NOT NULL,
    unread INTEGER NOT NULL DEFAULT 0, cat TEXT NOT NULL DEFAULT 'other', own TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (account, id));
"""


def _labels_of(thread: dict) -> List[str]:
    out: List[str] = []
    for m in thread.get("messages") or []:
        if "DRAFT" in m.get("labels", []):
            continue
        for lb in m.get("labels") or []:
            if lb not in out:
                out.append(lb)
    return out


def shown_messages(thread: dict) -> List[dict]:
    """A thread's messages, drafts aside."""
    return [m for m in thread.get("messages") or [] if "DRAFT" not in (m.get("labels") or [])]


def _in_account(sql: str, args: list, account) -> Tuple[str, list]:
    if account is None:
        return sql, args
    keys = [account] if isinstance(account, str) else list(account)
    if not keys:
        return sql + " AND 0", args
    return sql + f" AND account IN ({', '.join('?' for _ in keys)})", args + keys


class Store:
    def __init__(self, path: str):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        with self.lock:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript(SCHEMA)
            cols = {r["name"] for r in self.db.execute("PRAGMA table_info(threads)").fetchall()}
            if "account" not in cols:           # (a mail.db from before accounts: its threads are the first's)
                self.db.execute("ALTER TABLE threads ADD COLUMN account TEXT NOT NULL DEFAULT ''")
            self.db.execute("CREATE INDEX IF NOT EXISTS threads_account ON threads (account)")

    def close(self) -> None:
        with self.lock:
            try:
                self.db.close()
            except sqlite3.Error:
                pass

    def _all(self, sql: str, args: Iterable = ()) -> List[sqlite3.Row]:
        with self.lock:
            return self.db.execute(sql, tuple(args)).fetchall()

    def _one(self, sql: str, args: Iterable = ()) -> Optional[sqlite3.Row]:
        with self.lock:
            return self.db.execute(sql, tuple(args)).fetchone()

    def _do(self, sql: str, args: Iterable = ()) -> None:
        with self.lock:
            self.db.execute(sql, tuple(args))

    # -- the mailbox's threads

    def put_thread(self, t: dict, account: Optional[str] = None) -> None:
        """A thread kept (made or replaced), with its account: `account`, else the one the thread says, else the one
        it was kept with."""
        if account is None:
            account = t.get("account")
        if account is None:
            account = self.account_of(t["id"]) or ""
        t = {**t, "account": account}
        labels = _labels_of(t)
        if any("DRAFT" in (m.get("labels") or []) for m in t.get("messages") or []):
            labels.append("DRAFT")              # (a draft in it: listed in Drafts; its other labels are the mail's)
        msgs = shown_messages(t)
        last = max((m.get("date") or 0 for m in msgs or t.get("messages") or []), default=0)
        unread = int("UNREAD" in labels)
        self._do("INSERT OR REPLACE INTO threads (id, data, labels, last, unread, history, fetched, account) VALUES "
                 "(?, ?, ?, ?, ?, ?, ?, ?)", (t["id"], json.dumps(t), " " + " ".join(labels) + " ", last, unread,
                                              str(t.get("history") or ""), time.time(), account))

    @staticmethod
    def _of(r: sqlite3.Row) -> dict:
        t = json.loads(r["data"])
        t["account"] = r["account"]
        return t

    def thread(self, tid: str) -> Optional[dict]:
        r = self._one("SELECT data, account FROM threads WHERE id = ?", (tid,))
        return self._of(r) if r else None

    def account_of(self, tid: str) -> Optional[str]:
        r = self._one("SELECT account FROM threads WHERE id = ?", (tid,))
        return r["account"] if r else None

    def accounts_of(self) -> Dict[str, str]:
        """Every kept thread's account: {thread id: account}."""
        return {r["id"]: r["account"] for r in self._all("SELECT id, account FROM threads")}

    def give_account(self, account: str) -> None:
        """The threads kept before accounts were: `account`'s."""
        self._do("UPDATE threads SET account = ? WHERE account = ''", (account,))

    def drop_account(self, account: str) -> List[str]:
        """An account's cache forgotten: its threads, what the AI said of them, their snoozes and reminders -> their
        ids."""
        ids = self.all_ids(account)
        with self.lock:
            for tid in ids:
                for table, col in (("threads", "id"), ("ai", "thread"), ("snoozes", "thread"),
                                   ("reminders", "thread")):
                    self.db.execute(f"DELETE FROM {table} WHERE {col} = ?", (tid,))
            self.db.execute("DELETE FROM census WHERE account = ?", (account,))
        return ids

    def kept_ids(self) -> set:
        """Every kept thread's id."""
        return {r["id"] for r in self._all("SELECT id FROM threads")}

    # -- each account's census of its inbox

    def put_census(self, account: str, rows: Iterable[tuple]) -> None:
        """An account's census made again: rows of (id, rank, unread, cat, own)."""
        with self.lock:
            self.db.execute("BEGIN")
            try:
                self.db.execute("DELETE FROM census WHERE account = ?", (account,))
                self.db.executemany("INSERT OR REPLACE INTO census (account, id, rank, unread, cat, own) VALUES "
                                    "(?, ?, ?, ?, ?, ?)", [(account, *r) for r in rows])
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise

    def census(self, account=None) -> List[dict]:
        """The census's rows ({account, id, rank, unread, cat, own}) of `account` (a key, or a list) -- else every
        account's; each account's in Gmail's order."""
        sql, args = _in_account("SELECT account, id, rank, unread, cat, own FROM census WHERE 1=1", [], account)
        return [dict(r) for r in self._all(sql + " ORDER BY account, rank", args)]

    def has_census(self, account: str) -> bool:
        return self._one("SELECT 1 FROM census WHERE account = ? LIMIT 1", (account,)) is not None

    def drop_census(self, account: str, tid: Optional[str] = None) -> None:
        """A thread out of an account's census (gone from Gmail), or the whole census."""
        if tid is None:
            self._do("DELETE FROM census WHERE account = ?", (account,))
        else:
            self._do("DELETE FROM census WHERE account = ? AND id = ?", (account, tid))

    def history_of(self, tid: str) -> Optional[str]:
        r = self._one("SELECT history FROM threads WHERE id = ?", (tid,))
        return r["history"] if r else None

    def drop_thread(self, tid: str) -> None:
        self._do("DELETE FROM threads WHERE id = ?", (tid,))

    def threads_with(self, label: str = "", without: Iterable[str] = (), most: int = 500,
                     account=None) -> List[dict]:
        """The kept threads with `label` and none of `without`, newest first; `account`: an account's key (or a list
        of them) -- else every account's."""
        sql, args = "SELECT data, account FROM threads WHERE 1=1", []
        sql, args = _in_account(sql, args, account)
        if label:
            sql += " AND labels LIKE ?"
            args.append(f"% {label} %")
        for w in without:
            sql += " AND labels NOT LIKE ?"
            args.append(f"% {w} %")
        sql += " ORDER BY last DESC LIMIT ?"
        args.append(most)
        return [self._of(r) for r in self._all(sql, args)]

    def threads(self, ids: Iterable[str]) -> List[dict]:
        out = []
        for tid in ids:
            t = self.thread(tid)
            if t is not None:
                out.append(t)
        return out

    def all_ids(self, account=None) -> List[str]:
        sql, args = _in_account("SELECT id FROM threads WHERE 1=1", [], account)
        return [r["id"] for r in self._all(sql, args)]

    def message(self, mid: str) -> Optional[dict]:
        r = self._one("SELECT data, account FROM threads WHERE data LIKE ?", (f'%"id": "{mid}"%',))
        if not r:
            return None
        t = self._of(r)
        for m in t.get("messages") or []:
            if m.get("id") == mid:
                return {**m, "thread_id": m.get("thread_id") or t["id"]}
        return None

    def find_text(self, words: str, most: int = 20, account=None) -> List[dict]:
        sql, args = _in_account("SELECT data, account FROM threads WHERE data LIKE ?", [f"%{words}%"], account)
        rows = self._all(sql + " ORDER BY last DESC LIMIT ?", args + [most])
        return [self._of(r) for r in rows]

    # -- what the AI said of a thread

    def ai(self, tid: str) -> Optional[dict]:
        r = self._one("SELECT * FROM ai WHERE thread = ?", (tid,))
        if not r:
            return None
        return {"split": r["split"], "marks": json.loads(r["marks"]), "summary": r["summary"],
                "replies": json.loads(r["replies"]), "upto": r["upto"], "at": r["at"]}

    def ais(self) -> Dict[str, dict]:
        return {r["thread"]: {"split": r["split"], "marks": json.loads(r["marks"]), "summary": r["summary"],
                              "replies": json.loads(r["replies"]), "upto": r["upto"], "at": r["at"]}
                for r in self._all("SELECT * FROM ai")}

    def put_ai(self, tid: str, **fields) -> dict:
        had = self.ai(tid) or {"split": "", "marks": [], "summary": "", "replies": [], "upto": "", "at": 0}
        had.update({k: v for k, v in fields.items() if v is not None})
        had["at"] = time.time()
        self._do("INSERT OR REPLACE INTO ai (thread, split, marks, summary, replies, upto, at) VALUES "
                 "(?, ?, ?, ?, ?, ?, ?)", (tid, had["split"], json.dumps(had["marks"]), had["summary"],
                                           json.dumps(had["replies"]), had["upto"], had["at"]))
        return had

    # -- snoozes and reminders

    def snooze(self, tid: str, until: float) -> None:
        self._do("INSERT OR REPLACE INTO snoozes (thread, until, at, woke) VALUES (?, ?, ?, 0)",
                 (tid, until, time.time()))

    def unsnooze(self, tid: str) -> Optional[float]:
        r = self._one("SELECT until FROM snoozes WHERE thread = ?", (tid,))
        self._do("DELETE FROM snoozes WHERE thread = ?", (tid,))
        return r["until"] if r else None

    def snoozes(self) -> Dict[str, float]:
        return {r["thread"]: r["until"] for r in self._all("SELECT * FROM snoozes WHERE woke = 0")}

    def woke(self) -> Dict[str, float]:
        return {r["thread"]: r["woke"] for r in self._all("SELECT * FROM snoozes WHERE woke > 0")}

    def wake(self, tid: str) -> None:
        self._do("UPDATE snoozes SET woke = ? WHERE thread = ?", (time.time(), tid))

    def forget_woke(self, tid: str) -> None:
        self._do("DELETE FROM snoozes WHERE thread = ? AND woke > 0", (tid,))

    def remind(self, tid: str, due: float, after: str, days: float) -> None:
        self._do("INSERT OR REPLACE INTO reminders (thread, due, after, days, state, at) VALUES (?, ?, ?, ?, "
                 "'waiting', ?)", (tid, due, after, days, time.time()))

    def reminders(self, state: Optional[str] = None) -> Dict[str, dict]:
        rows = self._all("SELECT * FROM reminders" + (" WHERE state = ?" if state else ""), (state,) if state else ())
        return {r["thread"]: {"due": r["due"], "after": r["after"], "days": r["days"], "state": r["state"],
                              "at": r["at"]} for r in rows}

    def set_reminder(self, tid: str, state: str) -> None:
        self._do("UPDATE reminders SET state = ? WHERE thread = ?", (state, tid))

    def drop_reminder(self, tid: str) -> None:
        self._do("DELETE FROM reminders WHERE thread = ?", (tid,))

    # -- held to send

    def hold(self, kind: str, at: float, data: dict) -> dict:
        oid = uuid.uuid4().hex[:12]
        self._do("INSERT INTO outbox (id, kind, at, data, made) VALUES (?, ?, ?, ?, ?)",
                 (oid, kind, at, json.dumps(data), time.time()))
        return self.held(oid)

    def held(self, oid: str) -> Optional[dict]:
        r = self._one("SELECT * FROM outbox WHERE id = ?", (oid,))
        if not r:
            return None
        return {"id": r["id"], "kind": r["kind"], "at": r["at"], "data": json.loads(r["data"]), "state": r["state"],
                "error": r["error"], "made": r["made"], "sent_id": r["sent_id"]}

    def holding(self, kind: Optional[str] = None) -> List[dict]:
        rows = self._all("SELECT id FROM outbox WHERE state = 'waiting'" + (" AND kind = ?" if kind else "") +
                         " ORDER BY at", (kind,) if kind else ())
        return [self.held(r["id"]) for r in rows]

    def set_held(self, oid: str, **fields) -> Optional[dict]:
        for k, v in fields.items():
            if k == "data":
                v = json.dumps(v)
            self._do(f"UPDATE outbox SET {k} = ? WHERE id = ?", (v, oid))
        return self.held(oid)

    # -- agents' drafts

    def draft(self, data: dict, kind: str, thread: str, by_channel: str, by_name: str, gatherer: str,
              why: str = "") -> dict:
        did = "d" + uuid.uuid4().hex[:8]
        self._do("INSERT INTO drafts (id, thread, kind, data, by_channel, by_name, gatherer, made, why) VALUES "
                 "(?, ?, ?, ?, ?, ?, ?, ?, ?)", (did, thread, kind, json.dumps(data), by_channel, by_name, gatherer,
                                                 time.time(), why))
        return self.get_draft(did)

    def get_draft(self, did: str) -> Optional[dict]:
        r = self._one("SELECT * FROM drafts WHERE id = ?", (did,))
        if not r:
            return None
        return {"id": r["id"], "gmail_id": r["gmail_id"], "thread": r["thread"], "kind": r["kind"],
                "data": json.loads(r["data"]), "by_channel": r["by_channel"], "by_name": r["by_name"],
                "gatherer": r["gatherer"], "status": r["status"], "made": r["made"], "done": r["done"],
                "why": r["why"]}

    def drafts(self, status: str = "pending", thread: Optional[str] = None) -> List[dict]:
        sql, args = "SELECT id FROM drafts WHERE status = ?", [status]
        if thread is not None:
            sql += " AND thread = ?"
            args.append(thread)
        return [self.get_draft(r["id"]) for r in self._all(sql + " ORDER BY made", args)]

    def set_draft(self, did: str, **fields) -> dict:
        for k, v in fields.items():
            if k == "data":
                v = json.dumps(v)
            self._do(f"UPDATE drafts SET {k} = ? WHERE id = ?", (v, did))
        return self.get_draft(did)

    # -- contacts, searches, pictures

    def saw(self, who: dict, wrote: bool = False, at: Optional[float] = None) -> None:
        addr = (who.get("address") or "").lower()
        if not addr or "@" not in addr:
            return
        self._do("INSERT INTO contacts (address, name, seen, wrote, last) VALUES (?, ?, 1, ?, ?) ON CONFLICT(address) "
                 "DO UPDATE SET name = CASE WHEN excluded.name != '' THEN excluded.name ELSE contacts.name END, "
                 "seen = contacts.seen + 1, wrote = contacts.wrote + excluded.wrote, last = MAX(contacts.last, "
                 "excluded.last)", (addr, who.get("name") or "", int(wrote), at or time.time()))

    def contacts(self, q: str = "", most: int = 8) -> List[dict]:
        like = f"%{q.lower()}%"
        rows = self._all("SELECT * FROM contacts WHERE (address LIKE ? OR lower(name) LIKE ?) AND address NOT LIKE "
                         "'%no-reply%' AND address NOT LIKE '%noreply%' ORDER BY wrote * 3 + seen DESC, last DESC "
                         "LIMIT ?", (like, like, most))
        return [{"address": r["address"], "name": r["name"], "seen": r["seen"], "wrote": r["wrote"],
                 "last": r["last"]} for r in rows]

    def contact(self, address: str) -> Optional[dict]:
        r = self._one("SELECT * FROM contacts WHERE address = ?", (address.lower(),))
        return dict(r) if r else None

    def searched(self, q: str) -> None:
        self._do("INSERT OR REPLACE INTO searches (q, at) VALUES (?, ?)", (q, time.time()))
        self._do("DELETE FROM searches WHERE q NOT IN (SELECT q FROM searches ORDER BY at DESC LIMIT 12)")

    def searches(self) -> List[str]:
        return [r["q"] for r in self._all("SELECT q FROM searches ORDER BY at DESC LIMIT 8")]

    def images_ok(self, sender: str) -> bool:
        return self._one("SELECT 1 FROM images_ok WHERE sender = ?", (sender.lower(),)) is not None

    def allow_images(self, sender: str, on: bool = True) -> None:
        if on:
            self._do("INSERT OR REPLACE INTO images_ok (sender, at) VALUES (?, ?)", (sender.lower(), time.time()))
        else:
            self._do("DELETE FROM images_ok WHERE sender = ?", (sender.lower(),))

    # -- what agents did

    def did(self, by_channel: str, by_name: str, text: str, undo: dict) -> dict:
        with self.lock:
            cur = self.db.execute("INSERT INTO activity (at, by_channel, by_name, text, undo) VALUES (?, ?, ?, ?, ?)",
                                  (time.time(), by_channel, by_name, text, json.dumps(undo)))
            n = cur.lastrowid
        return self.activity_item(n)

    def activity_item(self, n: int) -> Optional[dict]:
        r = self._one("SELECT * FROM activity WHERE n = ?", (n,))
        if not r:
            return None
        return {"n": r["n"], "at": r["at"], "by_channel": r["by_channel"], "by_name": r["by_name"], "text": r["text"],
                "undo": json.loads(r["undo"]), "undone": bool(r["undone"])}

    def activity(self, most: int = 20) -> List[dict]:
        return [self.activity_item(r["n"]) for r in self._all("SELECT n FROM activity ORDER BY n DESC LIMIT ?",
                                                              (most,))]

    def undone(self, n: int) -> None:
        self._do("UPDATE activity SET undone = 1 WHERE n = ?", (n,))

    # -- asks of the AI

    def ask(self, kind: str, data: dict) -> dict:
        aid = "q" + uuid.uuid4().hex[:8]
        self._do("INSERT INTO asks (id, kind, data, made) VALUES (?, ?, ?, ?)", (aid, kind, json.dumps(data),
                                                                                time.time()))
        return self.get_ask(aid)

    def get_ask(self, aid: str) -> Optional[dict]:
        r = self._one("SELECT * FROM asks WHERE id = ?", (aid,))
        if not r:
            return None
        return {"id": r["id"], "kind": r["kind"], "data": json.loads(r["data"]), "status": r["status"],
                "answer": json.loads(r["answer"]), "made": r["made"], "done": r["done"]}

    def answer(self, aid: str, answer: dict, status: str = "done") -> Optional[dict]:
        self._do("UPDATE asks SET answer = ?, status = ?, done = ? WHERE id = ?", (json.dumps(answer), status,
                                                                                  time.time(), aid))
        return self.get_ask(aid)

    def asks(self, kind: str, status: Optional[str] = None, most: int = 20) -> List[dict]:
        sql, args = "SELECT id FROM asks WHERE kind = ?", [kind]
        if status:
            sql += " AND status = ?"
            args.append(status)
        return [self.get_ask(r["id"]) for r in self._all(sql + " ORDER BY made DESC LIMIT ?", args + [most])]

    # -- once only

    def first_time(self, key: str) -> bool:
        """Whether `key` is new (and now kept): an item told or notified once."""
        with self.lock:
            cur = self.db.execute("INSERT OR IGNORE INTO told (key, at) VALUES (?, ?)", (key, time.time()))
            return cur.rowcount == 1

    # -- settings

    def setting(self, k: str, default=None):
        r = self._one("SELECT v FROM settings WHERE k = ?", (k,))
        return json.loads(r["v"]) if r else default

    def set_setting(self, k: str, v) -> None:
        self._do("INSERT OR REPLACE INTO settings (k, v) VALUES (?, ?)", (k, json.dumps(v)))
