"""Mail's backend: a plain program, run as its manifest says (`python -m galaxia_mail.backend`, in the app's folder) --
`setup(galaxia)` registers what it answers on the `galaxia` object (connect()'s, or a test's FakeGalaxia's), then
`galaxia.run()` serves it: the user's Gmail in a panel, used in the style of Superhuman, with AI done by the app's own
agent, and tools for any agent attached to it.

Where the mail is: a provider (providers/): `google` (Gmail's REST API, signed in with the user's own OAuth client:
providers/google.py) or `sample` (a made-up mailbox: GALAXIA_MAIL_PROVIDER=sample). One provider serves every
gatherer, and one cache (store.py: mail.db in the app's data folder). Each gatherer has one instance -- its panel --
and the agents attached to it.

    sync              the mailbox read again by polling (Gmail's history.list) every SYNC_EVERY seconds while the
                      platform runs, and on the "sync" schedule (every minute; it also starts the backend)
    new mail          kept; told to the panels; told to attached agents as context (setting `tell_agents`:
                      important | all | none), each message once; the user notified of mail from a VIP, or that the
                      AI (or, without it, Gmail) marks important
    snooze            Gmail has none: the thread archived now, kept here with its wake time, put back in the inbox
                      at that time (the tick), and the user notified
    remind me         "if no reply in N days": the thread put back with a "No reply yet" mark when no one answered,
                      the user notified, and (setting) the AI asked to draft a follow-up
    undo send         a message the user sends is held UNDO seconds (setting) before it goes; Undo gives it back
    send later        held until its time, sent by the tick
    agents            draft (mail_draft: a draft waiting in the panel and in Gmail's Drafts, sent only by the
                      user's click; the agent told: sent, edited then sent, or discarded), label (mail_label:
                      archive, star, label, snooze -- each undoable in the panel, and said there), read and search
    the app's agent   started on demand (agents.start, named "Mail") and sent "(Mail · ...)" messages: a batch of new
                      threads to sort (mail_triage: split, marks, a one-line summary, suggested replies), at most
                      every TRIAGE_EVERY seconds; a draft to write in the user's voice (mail_write); a question about
                      the inbox (mail_answer); a follow-up to draft (mail_draft)

Mail never sends on an agent's behalf: only the user's Send in the panel sends.

Its panel's requests, each a route (the panel's galaxia.request): GET state, list, thread, contact, contacts,
attachment, searches, setup; POST act, view, send, unsend, upload, draft/save, draft/delete, draft/settle, ai/write,
ai/ask, settings, images, connect, disconnect, notified, undo_agent, scheduled/cancel, label/create, sync,
sample/deliver (the sample provider only). What the panels are told: {kind: status | threads | new | draft | held |
sent | written | answer | activity | settings | triaging | counts}."""

import json
import os
import re
import threading
import time
import uuid
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from galaxia_app import Busy, Caller, GalaxiaError, Here, Instance, Invalid, NotFound, Refused, Response, ToolResult, \
    connect

from galaxia_mail import mime
from galaxia_mail.clean import clean
from galaxia_mail.providers import AuthExpired, HistoryGone, Offline, ProviderError, chosen
from galaxia_mail.providers.base import NotFoundError
from galaxia_mail.store import Store, shown_messages

STREAM = "Mail"
AGENT_NAME = "Mail"
AGENT_ENV = "GALAXIA_MAIL_AGENT"          # "off": the app's own agent never started, the AI off; "hold": its messages
                                          # kept, not sent (its tests answer them with its tools)
CREDENTIALS = "credentials.json"
VIEW_SETTLE = 2.0
SYNC_EVERY = 30.0
TICK = 5.0
TRIAGE_FIRST = 8.0
TRIAGE_EVERY = 180.0
TRIAGE_MOST = 25
TRIAGE_STALE = 900.0
SEND_RETRY, SEND_TRIES = 60.0, 30
FIRST_FILL = 100
NOTIFY_FRESH = 1800.0          # seconds: mail older than this when the AI marks it important isn't notified
TEXT_FOR_AGENT = 6000
AGENT_TEXT = 60000
AGENT_IMAGE = 4 * 1024 * 1024
SPLITS = [("important", "Important"), ("other", "Other"), ("news", "News"), ("notifications", "Notifications")]
SPLIT_IDS = tuple(s for s, _ in SPLITS)
MARKS = ("needs_reply", "waiting", "meeting", "fyi")
MARK_WORDS = {"needs_reply": "Needs reply", "waiting": "Waiting", "meeting": "Meeting", "fyi": "FYI",
              "no_reply": "No reply yet"}
AI_FEATURES = ("summaries", "labels", "replies", "write", "ask", "autodrafts")
TELL = ("important", "all", "none")
UNDO_CHOICES = (0, 5, 10, 20, 30)
FOLDERS = ("inbox", "starred", "snoozed", "reminders", "sent", "drafts", "scheduled", "done", "spam", "trash")
DONE_QUERY = "-in:inbox -in:spam -in:trash -in:sent -in:draft"
ACTIONS = ("done", "inbox", "trash", "untrash", "star", "unstar", "read", "unread", "label", "unlabel", "move",
           "spam", "not_spam", "snooze", "unsnooze")
AGENT_ACTIONS = ("archive", "unarchive", "star", "unstar", "label", "unlabel", "snooze", "unsnooze", "read", "unread")
INVERSE = {"done": "inbox", "inbox": "done", "trash": "untrash", "untrash": "trash", "star": "unstar",
           "unstar": "star", "read": "unread", "unread": "read", "label": "unlabel", "unlabel": "label",
           "spam": "not_spam", "not_spam": "spam", "snooze": "unsnooze", "unsnooze": "snooze", "move": "unmove"}
SYSTEM_SHOWN = {"INBOX": "Inbox", "SENT": "Sent", "DRAFT": "Drafts", "SPAM": "Spam", "TRASH": "Trash",
                "STARRED": "Starred", "IMPORTANT": "Important", "UNREAD": "Unread"}
DEFAULTS = {"ai": {f: True for f in AI_FEATURES}, "summary_in_list": True, "tell_agents": "important",
            "undo_seconds": 10, "signature": "", "vips": [], "images": "ask", "splits": [], "notify": True}


def setup(galaxia, provider=None) -> "Mail":
    """Mail's handlers, registered on `galaxia` -> what it keeps (Mail), for its program to stop and a test to look
    into. `provider`: the mailbox, a test's own (else the environment's choice: providers.chosen)."""
    app = Mail(galaxia, provider)

    @galaxia.instances.on_open
    def opened(here, args):
        app.opened()
        return {"title": "Mail"}

    @galaxia.schedules.on("sync")
    def sync_schedule(due):
        app.kick()

    @galaxia.agents.on_attached
    @galaxia.agents.on_detached
    def agents_changed(here, channel):
        try:
            here.panels.tell({"kind": "agents", "attached": here.agents.attached()})
        except GalaxiaError:
            pass

    @galaxia.panels.on_close
    def panel_closed(here, panel):
        app.forget_view(here.instance)

    # -- tools: any attached agent's, and the app's own agent's

    @galaxia.tools.handle("read")
    def read(here, args, caller):
        app.used(caller)
        return app.tool(lambda: app.read_tool(here.instance, args))

    @galaxia.tools.handle("search")
    def search_tool(here, args, caller):
        app.used(caller)
        return app.tool(lambda: app.search_tool(args))

    @galaxia.tools.handle("draft")
    def draft_tool(here, args, caller):
        app.used(caller)
        return app.tool(lambda: app.draft_tool(here.instance, args, caller))

    @galaxia.tools.handle("label")
    def label_tool(here, args, caller):
        app.used(caller)
        return app.tool(lambda: app.label_tool(here.instance, args, caller))

    @galaxia.tools.handle("triage")
    def triage_tool(here, args, caller):
        app.used(caller)
        return app.tool(lambda: app.triage_tool(args))

    @galaxia.tools.handle("write")
    def write_tool(here, args, caller):
        app.used(caller)
        return app.tool(lambda: app.write_tool(args))

    @galaxia.tools.handle("answer")
    def answer_tool(here, args, caller):
        app.used(caller)
        return app.tool(lambda: app.answer_tool(args))

    # -- its panel's requests (module doc)

    @galaxia.requests.get("state")
    def state(here, q):
        return app.state(here.instance)

    @galaxia.requests.get("setup")
    def setup_route(here, q):
        return app.setup()

    @galaxia.requests.get("list")
    def list_route(here, q):
        return app.list_view(str(q.get("view") or "split:important"), fresh=bool(q.get("fresh")),
                             most=_int(q.get("most"), 100))

    @galaxia.requests.get("thread")
    def thread_route(here, q):
        return app.thread_view(str(q.get("id") or ""), fresh=bool(q.get("fresh")))

    @galaxia.requests.get("contact")
    def contact_route(here, q):
        return app.contact(str(q.get("address") or ""))

    @galaxia.requests.get("contacts")
    def contacts_route(here, q):
        return {"contacts": app.store.contacts(str(q.get("q") or ""), _int(q.get("most"), 8))}

    @galaxia.requests.get("searches")
    def searches_route(here, q):
        return {"searches": app.store.searches()}

    @galaxia.requests.get("attachment")
    def attachment_route(here, q):
        path, kind, name = app.attachment_file(str(q.get("m") or ""), str(q.get("a") or ""))
        return Response.file_at(path, kind, filename=name, download=bool(q.get("dl")))

    @galaxia.requests.post("act")
    def act_route(here, body):
        b = _object(body)
        return app.act(str(b.get("action") or ""), _ids(b.get("threads")), label=str(b.get("label") or ""),
                       until=b.get("until"))

    @galaxia.requests.post("view")
    def view_route(here, body):
        app.viewed(here.instance, _object(body))
        return {"ok": True}

    @galaxia.requests.post("send")
    def send_route(here, body):
        b = _object(body)
        return {"held": app.send(here.instance, _object(b.get("compose")), at=b.get("at"),
                                 remind_days=b.get("remind_days"), agent_draft=str(b.get("agent_draft") or ""))}

    @galaxia.requests.post("unsend")
    def unsend_route(here, body):
        return app.unsend(str(_object(body).get("id") or ""))

    @galaxia.requests.post("upload", raw=True)
    def upload_route(here, data, request):
        return app.stage(request.query.get("name", ""), request.query.get("type", ""), data or b"")

    @galaxia.requests.post("draft/save")
    def draft_save(here, body):
        b = _object(body)
        return app.save_draft(_object(b.get("compose")), str(b.get("draft_id") or ""))

    @galaxia.requests.post("draft/delete")
    def draft_delete(here, body):
        app.delete_draft(str(_object(body).get("draft_id") or ""))
        return {"ok": True}

    @galaxia.requests.post("draft/settle")
    def draft_settle(here, body):
        return {"draft": app.settle(here.instance, _object(body))}

    @galaxia.requests.post("ai/write")
    def ai_write(here, body):
        return app.ask_write(here.instance, _object(body))

    @galaxia.requests.post("ai/ask")
    def ai_ask(here, body):
        return app.ask_question(here.instance, str(_object(body).get("question") or ""))

    @galaxia.requests.post("settings")
    def settings_route(here, body):
        return {"settings": app.set_settings(_object(body))}

    @galaxia.requests.post("images")
    def images_route(here, body):
        b = _object(body)
        app.store.allow_images(str(b.get("sender") or ""), b.get("always") is not False)
        return {"ok": True}

    @galaxia.requests.post("connect")
    def connect_route(here, body):
        return app.sign_in(_object(body))

    @galaxia.requests.post("disconnect")
    def disconnect_route(here, body):
        return {"setup": app.disconnect()}

    @galaxia.requests.post("notified")
    def notified_route(here, body):
        app.seen(str(_object(body).get("thread") or ""))
        return {"ok": True}

    @galaxia.requests.post("undo_agent")
    def undo_agent(here, body):
        return {"item": app.undo_agent(_int(_object(body).get("n"), 0))}

    @galaxia.requests.post("scheduled/cancel")
    def cancel_scheduled(here, body):
        return app.unsend(str(_object(body).get("id") or ""))

    @galaxia.requests.post("label/create")
    def label_create(here, body):
        return {"label": app.create_label(str(_object(body).get("name") or ""))}

    @galaxia.requests.post("sync")
    def sync_now(here, body):
        app.kick()
        return {"ok": True}

    @galaxia.requests.post("sample/deliver")
    def sample_deliver(here, body):
        return app.sample_deliver(_object(body))

    @galaxia.requests.post("sample/reset")
    def sample_reset(here, body):
        app.sample_reset()
        return {"ok": True}

    app.start()
    return app


class Mail:
    """What the backend keeps (module doc): the provider and its state, the cache, what each panel has open, the
    AI's work in flight -- and the `galaxia` object, to reach its instances unasked."""

    def __init__(self, galaxia, provider=None):
        self.galaxia = galaxia
        self.folder = galaxia.data.folder()
        self.store = Store(os.path.join(self.folder, "mail.db"))
        self.kind = provider.name if provider is not None else chosen()
        self.provider = provider
        self.status = "off"          # off | connecting | connected | expired | offline | error
        self.error = ""
        self.account: Dict[str, str] = self.store.setting("account", {}) or {}
        self.labels: List[dict] = self.store.setting("labels", []) or []
        self.last_sync = 0.0
        self._lock = threading.RLock()
        self._sync_lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._signing = None
        self._views: Dict[str, dict] = {}
        self._view_timers: Dict[str, threading.Timer] = {}
        self._view_told: Dict[str, tuple] = {}
        self._send_timers: Dict[str, threading.Timer] = {}
        self._query_splits: Dict[str, set] = {}
        self._queue: List[str] = []                       # threads to sort, oldest ask first
        self._triaging: Dict[str, float] = {}             # threads in the batch out with the agent -> when asked
        self._triage_at = 0.0
        self._started_at = time.time()
        self._outbox: List[list] = []                     # messages to the agent its terminal couldn't take
        self._outbox_timer: Optional[threading.Timer] = None
        self._threads: List[threading.Thread] = []
        self.agent_error = ""
        self.held_asks: List[dict] = []
        self.triage_every = TRIAGE_EVERY
        self.triage_first = TRIAGE_FIRST
        self.sync_every = SYNC_EVERY

    # -- running

    def start(self) -> None:
        if self.provider is None:
            if self.kind == "sample":
                from galaxia_mail.providers.sample import Sample
                self.provider = Sample(self.folder)
            else:
                kept = self._kept()
                if kept and kept.get("refresh_token"):
                    self._open_google(kept)
        if self.provider is not None:
            self.status = "connecting"
        for target, name in ((self._sync_loop, "mail-sync"), (self._tick_loop, "mail-tick")):
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        with self._lock:
            for t in list(self._view_timers.values()) + list(self._send_timers.values()):
                t.cancel()
            if self._outbox_timer is not None:
                self._outbox_timer.cancel()
        if self._signing is not None:
            self._signing.stop()
        for t in self._threads:
            t.join(timeout=5)
        if self.provider is not None:
            self.provider.close()
        self.store.close()

    def kick(self) -> None:
        """A sync now (the schedule's, the panel's): the loop woken."""
        self._wake.set()

    def opened(self) -> None:
        self._wake.set()

    def instances(self) -> List[Here]:
        try:
            return [self.galaxia.at(i) for i in self.galaxia.instances.list()]
        except GalaxiaError:
            return []

    def tell_panels(self, message: dict) -> None:
        for here in self.instances():
            try:
                here.panels.tell(message)
            except GalaxiaError:
                pass

    def _sync_loop(self) -> None:
        wait = 0.0
        while not self._stop.is_set():
            self._wake.wait(wait)
            self._wake.clear()
            if self._stop.is_set():
                return
            try:
                self.sync()
            except Exception as exc:             # (never the loop's end)
                self._set_status("error", f"{exc.__class__.__name__}: {exc}")
            wait = self.sync_every if self.status in ("connected", "off") else min(self.sync_every * 2, 120.0)

    def _tick_loop(self) -> None:
        while not self._stop.wait(TICK):
            try:
                self.tick()
            except Exception:
                pass

    # -- the connection

    def _kept(self) -> Optional[dict]:
        try:
            with open(os.path.join(self.folder, CREDENTIALS)) as f:
                got = json.load(f)
            return got if isinstance(got, dict) else None
        except (OSError, ValueError):
            return None

    def _keep(self, kept: dict) -> None:
        path = os.path.join(self.folder, CREDENTIALS)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(kept, f)
        os.chmod(path, 0o600)

    def _open_google(self, kept: dict) -> None:
        from galaxia_mail.providers import google
        if not google.available():
            self._set_status("error", "Google's sign-in libraries (google-auth, google-auth-oauthlib) aren't "
                                      "installed for Mail.")
            return

        def refreshed(new: dict) -> None:
            had = self._kept() or {}
            self._keep({**had, **new})
        self.provider = google.Gmail(kept, on_refresh=refreshed)

    def _set_status(self, status: str, error: str = "") -> None:
        changed = (status, error) != (self.status, self.error)
        self.status, self.error = status, error
        if changed:
            self.tell_panels({"kind": "status", "setup": self.setup()})

    def setup(self) -> dict:
        kept = self._kept() or {}
        client = ((kept.get("client") or {}).get("installed") or {}).get("client_id", "")
        google_ready = True
        if self.kind == "google":
            from galaxia_mail.providers import google
            google_ready = google.available()
        return {"status": self.status, "error": self.error, "account": self.account, "provider": self.kind,
                "last_sync": self.last_sync, "signing_in": self._signing is not None and not self._signing.finished,
                "client": client[:12] + "…" if client else "", "google_ready": google_ready,
                "ai_error": self.agent_error}

    def sign_in(self, ask: dict) -> dict:
        """The user's OAuth client (pasted, or the one kept) and a sign-in started: the consent page's URL, for the
        panel to open in a browser tab; the backend's loopback listener takes Google's answer."""
        if self.kind == "sample":
            raise Refused("This Mail runs on the sample mailbox.")
        from galaxia_mail.providers import google
        if not google.available():
            raise Refused("Google's sign-in libraries (google-auth, google-auth-oauthlib) aren't installed for Mail. "
                          "Reinstall the app.")
        kept = self._kept() or {}
        text = str(ask.get("client_json") or "").strip()
        if text:
            try:
                client = google.client_config(text)
            except ValueError as exc:
                raise Invalid(str(exc)) from None
        elif kept.get("client"):
            client = kept["client"]
        else:
            raise Invalid("Paste your OAuth client's JSON first.")
        if self._signing is not None:
            self._signing.stop()
        home = ""
        try:
            home = os.path.realpath(self.galaxia.data.home())
        except GalaxiaError:
            pass

        def done(new: Optional[dict], error: str) -> None:
            if new is None:
                self._set_status("expired" if kept.get("refresh_token") else "off", error)
                return
            self._keep({**new, "home": home})
            if self.provider is not None:
                self.provider.close()
            self.provider = None
            self._open_google(new)
            self.store.set_setting("cursor", "")
            self.account = {}
            self._set_status("connecting")
            self.kick()

        if not kept.get("refresh_token"):
            self._keep({"client": client, "home": home})
        self._signing = google.SignIn(client, done)
        self.tell_panels({"kind": "status", "setup": self.setup()})
        return {"auth_url": self._signing.url, "setup": self.setup()}

    def disconnect(self) -> dict:
        """Signed out: the tokens and client forgotten (credentials.json deleted) and the cached mail with them."""
        if self.kind == "sample":
            raise Refused("This Mail runs on the sample mailbox.")
        if self._signing is not None:
            self._signing.stop()
            self._signing = None
        with self._sync_lock:
            if self.provider is not None:
                self.provider.close()
            self.provider = None
            try:
                os.remove(os.path.join(self.folder, CREDENTIALS))
            except OSError:
                pass
            for tid in self.store.all_ids():
                self.store.drop_thread(tid)
            self.store.set_setting("cursor", "")
            self.store.set_setting("account", {})
            self.account = {}
            self.last_sync = 0.0
        self._set_status("off", "")
        return self.setup()

    # -- sync

    def sync(self, full: bool = False) -> None:
        p = self.provider
        if p is None:
            if self.status not in ("off", "expired", "error"):
                self._set_status("off")
            return
        with self._sync_lock:
            try:
                if not self.account.get("address"):
                    self.account = p.account()
                    self.store.set_setting("account", self.account)
                if not self.labels or time.time() - (self.store.setting("labels_at", 0) or 0) > 600:
                    self.labels = p.labels()
                    self.store.set_setting("labels", self.labels)
                    self.store.set_setting("labels_at", time.time())
                cursor = self.store.setting("cursor", "")
                changed: List[str] = []
                first = not cursor or full
                if not first:
                    try:
                        tids, cursor = p.changes(cursor)
                        for tid in tids:
                            if self._refetch(tid, live=True):
                                changed.append(tid)
                    except HistoryGone:
                        first = True
                if first:
                    cursor = p.cursor()
                    for label, most in (("INBOX", FIRST_FILL), ("SENT", 30), ("STARRED", 30), ("DRAFT", 30)):
                        changed += self._fill(labels=[label], most=most)
                    self._seed_contacts()
                    self._queue_untriaged()
                self.store.set_setting("cursor", cursor)
                self._fill_query_splits()
                self.last_sync = time.time()
                self._set_status("connected")
            except Offline as exc:
                self._set_status("offline", str(exc))
                return
            except AuthExpired as exc:
                self._set_status("expired", str(exc))
                return
            except ProviderError as exc:
                self._set_status("error", str(exc))
                return
        if changed:
            self.tell_panels({"kind": "threads", "rows": [self.row(t) for t in self.store.threads(changed)],
                              "counts": self.counts()})
        else:
            self.tell_panels({"kind": "synced", "at": self.last_sync})

    def _fill(self, query: str = "", labels: Iterable[str] = (), most: int = 50) -> List[str]:
        """The threads a list holds, fetched where the cache's are out of date -> their ids, newest first."""
        got, _ = self.provider.list_threads(query, list(labels), most)
        for tid, hist in got:
            if self.store.history_of(tid) != hist or not hist:
                self._refetch(tid, live=False)
        return [tid for tid, _ in got]

    def _refetch(self, tid: str, live: bool) -> bool:
        """A thread read again into the cache; `live`: new messages in it are new mail (told, notified, sorted)."""
        old = self.store.thread(tid)
        try:
            t = self.provider.thread(tid)
        except NotFoundError:
            if old is not None:
                self.store.drop_thread(tid)
                return True
            return False
        self.store.put_thread(t)
        if not live:
            return True
        had = {m["id"] for m in (old or {}).get("messages", [])}
        me = (self.account.get("address") or "").lower()
        for m in shown_messages(t):
            if m["id"] in had:
                continue
            if (m.get("from") or {}).get("address", "").lower() == me:
                for p in (m.get("to") or []) + (m.get("cc") or []):
                    self.store.saw(p, wrote=True, at=m.get("date"))
                continue
            if "INBOX" in m.get("labels", []):
                self._arrived(t, m)
        return True

    def _seed_contacts(self) -> None:
        me = (self.account.get("address") or "").lower()
        for t in self.store.threads_with(most=400):
            for m in shown_messages(t):
                frm = m.get("from") or {}
                if frm.get("address", "").lower() == me:
                    for p in (m.get("to") or []) + (m.get("cc") or []):
                        self.store.saw(p, wrote=True, at=m.get("date"))
                else:
                    self.store.saw(frm, at=m.get("date"))

    def _fill_query_splits(self) -> None:
        out = {}
        for s in self._settings()["splits"]:
            if s.get("kind") == "query" and s.get("value"):
                try:
                    out[s["id"]] = set(self._fill(f"({s['value']}) in:inbox", most=100))
                except ProviderError:
                    out[s["id"]] = self._query_splits.get(s["id"], set())
        self._query_splits = out

    # -- a thread as the list shows it

    def _me(self) -> str:
        return (self.account.get("address") or "").lower()

    def _label_map(self) -> Dict[str, dict]:
        return {lb["id"]: lb for lb in self.labels}

    def split_of(self, t: dict, ai: Optional[dict] = None, labels: Optional[set] = None) -> str:
        labels = labels if labels is not None else set(_labels(t))
        msgs = shown_messages(t)
        senders = {(m.get("from") or {}).get("address", "").lower() for m in msgs}
        settings = self._settings()
        for s in settings["splits"]:
            v = str(s.get("value") or "").lower().strip()
            if not v:
                continue
            if s.get("kind") == "sender" and v in senders:
                return s["id"]
            if s.get("kind") == "domain" and any(a.endswith("@" + v.lstrip("@")) or a.endswith("." + v.lstrip("@"))
                                                 for a in senders):
                return s["id"]
            if s.get("kind") == "query" and t["id"] in self._query_splits.get(s["id"], ()):
                return s["id"]
        if settings["ai"].get("labels") and ai and ai.get("split") in SPLIT_IDS:
            return ai["split"]
        if "CATEGORY_PROMOTIONS" in labels:
            return "news"
        if labels & {"CATEGORY_UPDATES", "CATEGORY_SOCIAL", "CATEGORY_FORUMS"}:
            return "notifications"
        if "IMPORTANT" in labels:
            return "important"
        return "other"

    def row(self, t: dict, ai: Optional[dict] = None, snoozes: Optional[dict] = None,
            reminders: Optional[dict] = None) -> dict:
        msgs = shown_messages(t) or t.get("messages") or []
        labels = set(_labels(t))
        ai = ai if ai is not None else (self.store.ai(t["id"]) or {})
        snoozes = snoozes if snoozes is not None else self.store.snoozes()
        reminders = reminders if reminders is not None else self.store.reminders()
        me = self._me()
        last = msgs[-1] if msgs else {}
        inbound = [m for m in msgs if (m.get("from") or {}).get("address", "").lower() != me]
        names: List[str] = []
        for m in msgs:
            frm = m.get("from") or {}
            n = "me" if frm.get("address", "").lower() == me else mime.name_of(frm)
            if n and n not in names:
                names.append(n)
        if names == ["me"] and last:
            names = ["To: " + ", ".join(mime.name_of(p) for p in last.get("to") or [])]
        lm = self._label_map()
        user_labels = [{"id": x, "name": lm[x]["name"], "color": lm[x].get("color", "")} for x in sorted(labels)
                       if x in lm and lm[x].get("type") == "user"]
        marks = list(ai.get("marks") or []) if self._settings()["ai"].get("labels") else []
        rem = reminders.get(t["id"])
        if rem and rem["state"] == "due":
            marks = ["no_reply"] + [x for x in marks if x != "no_reply"]
        has_draft = any("DRAFT" in (m.get("labels") or []) for m in t.get("messages") or [])
        return {
            "id": t["id"], "subject": (msgs[0].get("subject") if msgs else "") or "(no subject)",
            "snippet": (last.get("snippet") or " ".join((last.get("text") or "").split())[:160]) if last else "",
            "who": names[:4], "from": (inbound[-1] if inbound else last).get("from") if last else {},
            "count": len(msgs), "unread": "UNREAD" in labels, "starred": "STARRED" in labels,
            "attachments": any(a for m in msgs for a in m.get("attachments") or [] if not a.get("inline")),
            "labels": user_labels, "last": max((m.get("date") or 0 for m in msgs), default=0),
            "split": self.split_of(t, ai, labels), "marks": marks,
            "summary": ai.get("summary", "") if self._settings()["ai"].get("summaries") else "",
            "inbox": "INBOX" in labels, "spam": "SPAM" in labels, "trash": "TRASH" in labels,
            "important": "IMPORTANT" in labels, "snoozed": snoozes.get(t["id"]), "draft": has_draft,
            "reminder": rem["due"] if rem and rem["state"] == "waiting" else None,
            "triaging": t["id"] in self._triaging,
        }

    def rows(self, threads: List[dict]) -> List[dict]:
        ais, snoozes, reminders = self.store.ais(), self.store.snoozes(), self.store.reminders()
        return [self.row(t, ais.get(t["id"], {}), snoozes, reminders) for t in threads]

    def counts(self) -> dict:
        ais = self.store.ais()
        out = {s: {"total": 0, "unread": 0} for s in self._split_ids()}
        for t in self.store.threads_with("INBOX", without=("SPAM", "TRASH"), most=2000):
            s = self.split_of(t, ais.get(t["id"]))
            c = out.setdefault(s, {"total": 0, "unread": 0})
            c["total"] += 1
            c["unread"] += int("UNREAD" in _labels(t))
        reminders = self.store.reminders()
        return {"splits": out, "drafts": len(self.store.threads_with("DRAFT", most=500)) +
                len([d for d in self.store.drafts() if not d.get("gmail_id")]),
                "scheduled": len(self.store.holding("later")), "snoozed": len(self.store.snoozes()),
                "reminders": len([r for r in reminders.values() if r["state"] == "due"]),
                "agent_drafts": len(self.store.drafts())}

    def _split_ids(self) -> List[str]:
        return [s for s, _ in SPLITS] + [s["id"] for s in self._settings()["splits"]]

    def splits(self) -> List[dict]:
        return [{"id": s, "name": n, "builtin": True} for s, n in SPLITS] + \
            [{**s, "builtin": False} for s in self._settings()["splits"]]

    # -- what the panel reads

    def state(self, instance: Optional[Instance] = None) -> dict:
        lm = [lb for lb in self.labels if lb.get("type") == "user"]
        return {"setup": self.setup(), "settings": self._settings(), "account": self.account, "labels": lm,
                "splits": self.splits(), "counts": self.counts(), "drafts": [self._shown(d) for d in
                                                                             self.store.drafts()],
                "activity": self.store.activity(10), "held": self.store.holding("undo"),
                "searches": self.store.searches(), "triaging": list(self._triaging)}

    def list_view(self, view: str, fresh: bool = False, most: int = 100) -> dict:
        """A list's rows: `split:<id>` (the inbox's split), a folder (FOLDERS), `label:<id>` or `search:<query>`.
        Drawn from the cache; `fresh`: the provider asked first."""
        kind, _, arg = view.partition(":")
        p = self.provider
        rows: List[dict] = []
        try:
            if kind == "split":
                ais = self.store.ais()
                threads = [t for t in self.store.threads_with("INBOX", without=("SPAM", "TRASH"), most=2000)
                           if self.split_of(t, ais.get(t["id"])) == arg]
                return {"view": view, "rows": self.rows(threads[:most])}
            if kind == "inbox":
                return {"view": view, "rows": self.rows(self.store.threads_with("INBOX", without=("SPAM", "TRASH"),
                                                                                 most=most))}
            if kind == "scheduled":
                return {"view": view, "held": self.store.holding("later")}
            if kind == "snoozed":
                ids = sorted(self.store.snoozes().items(), key=lambda x: x[1])
                if fresh and p is not None:
                    for tid, _ in ids:
                        if self.store.thread(tid) is None:
                            self._refetch(tid, live=False)
                return {"view": view, "rows": self.rows(self.store.threads([tid for tid, _ in ids]))}
            if kind == "reminders":
                rs = self.store.reminders()
                ids = sorted(rs, key=lambda k: (rs[k]["state"] != "due", rs[k]["due"]))
                return {"view": view, "rows": self.rows(self.store.threads(ids))}
            if kind == "search":
                q = arg.strip()
                if not q:
                    return {"view": view, "rows": []}
                self.store.searched(q)
                if p is None:
                    return {"view": view, "rows": self.rows(self.store.find_text(q, most))}
                ids = self._fill(q, most=min(most, 50))
                return {"view": view, "rows": self.rows(self.store.threads(ids))}
            label, query, without = {"starred": ("STARRED", "", ()), "sent": ("SENT", "", ("TRASH",)),
                                     "drafts": ("DRAFT", "", ()), "spam": ("SPAM", "", ()),
                                     "trash": ("TRASH", "", ()), "done": ("", DONE_QUERY, ()),
                                     }.get(kind, (arg if kind == "label" else "", "", ("SPAM", "TRASH")))
            if kind not in ("starred", "sent", "drafts", "spam", "trash", "done", "label"):
                raise Invalid(f"no such list: {view}")
            if fresh and p is not None:
                ids = self._fill(query, [label] if label else [], most=min(most, 100))
                threads = self.store.threads(ids)
            elif kind == "done":
                threads = [t for t in self.store.threads_with(most=600)
                           if not set(_labels(t)) & {"INBOX", "SPAM", "TRASH"} and
                           any((m.get("from") or {}).get("address", "").lower() != self._me()
                               for m in shown_messages(t))][:most]
            else:
                threads = self.store.threads_with(label, without=without, most=most)
            return {"view": view, "rows": self.rows(threads), "fresh": bool(fresh and p is not None)}
        except Offline as exc:
            self._set_status("offline", str(exc))
            raise Refused("Mail is offline: showing what's kept.") from None
        except AuthExpired as exc:
            self._set_status("expired", str(exc))
            raise Refused("Sign in to Google again.") from None
        except ProviderError as exc:
            raise Invalid(str(exc)) from None

    def thread_view(self, tid: str, fresh: bool = False) -> dict:
        t = self.store.thread(tid)
        if t is None:
            m = self.store.message(tid)                       # a message's id: its thread
            if m is not None:
                tid = m["thread_id"]
                t = self.store.thread(tid)
        if (t is None or fresh) and self.provider is not None:
            try:
                self._refetch(tid, live=t is not None)
            except ProviderError as exc:
                if t is None:
                    raise NotFound(f"no thread {tid}: {exc}") from None
            t = self.store.thread(tid)
        if t is None:
            raise NotFound(f"no thread {tid}")
        settings = self._settings()
        msgs = []
        own_draft = None
        for m in t.get("messages") or []:
            if "DRAFT" in (m.get("labels") or []):
                own_draft = self._draft_compose(m)
                continue
            html, remote = clean(m.get("html") or "") if m.get("html") else ("", False)
            sender = (m.get("from") or {}).get("address", "")
            msgs.append({**{k: m.get(k) for k in ("id", "from", "to", "cc", "subject", "date", "attachments",
                                                    "list_unsubscribe", "message_id")},
                         "text": m.get("text") or "", "html": html, "remote_images": remote,
                         "images_ok": settings["images"] == "always" or self.store.images_ok(sender),
                         "unread": "UNREAD" in (m.get("labels") or []), "mine": sender.lower() == self._me()})
        ai = self.store.ai(tid) or {}
        drafts = [self._shown(d) for d in self.store.drafts(thread=tid)]
        if own_draft:
            gids = {d.get("gmail_id") for d in self.store.drafts()}
            if own_draft.get("draft_id") in gids:
                own_draft = None
        return {"thread": {**self.row(t, ai), "messages": msgs}, "ai": {
            "summary": ai.get("summary", "") if settings["ai"].get("summaries") else "",
            "replies": ai.get("replies", []) if settings["ai"].get("replies") else [],
            "marks": ai.get("marks", []) if settings["ai"].get("labels") else []},
            "drafts": drafts, "own_draft": own_draft}

    def _draft_compose(self, m: dict) -> dict:
        """One of the user's Gmail drafts as the compose box takes it."""
        did = ""
        for d in self._drafts_index():
            if d.get("message_id") == m["id"]:
                did = d["id"]
        return {"to": m.get("to") or [], "cc": m.get("cc") or [], "bcc": m.get("bcc") or [],
                "subject": m.get("subject") or "", "text": m.get("text") or "", "html": m.get("html") or "",
                "thread": m.get("thread_id") or "", "in_reply_to": m.get("in_reply_to") or "",
                "references": m.get("references") or "", "draft_id": did, "message": m["id"]}

    def _drafts_index(self) -> List[dict]:
        if self.provider is None:
            return []
        now = time.time()
        got = getattr(self, "_drafts_cache", None)
        if got and now - got[0] < 20:
            return got[1]
        try:
            items = self.provider.drafts()
        except ProviderError:
            items = []
        self._drafts_cache = (now, items)
        return items

    def contact(self, address: str) -> dict:
        address = address.strip().lower()
        if not address:
            raise Invalid("whose address?")
        c = self.store.contact(address) or {"address": address, "name": ""}
        recent = []
        for t in self.store.threads_with(most=800):
            if any(address in ((m.get("from") or {}).get("address", "").lower(),
                               *[p.get("address", "").lower() for p in (m.get("to") or []) + (m.get("cc") or [])])
                   for m in shown_messages(t)):
                recent.append(t)
            if len(recent) >= 6:
                break
        return {"address": address, "name": c.get("name") or "", "seen": c.get("seen", 0),
                "wrote": c.get("wrote", 0), "vip": address in self._settings()["vips"],
                "recent": self.rows(recent), "domain": address.split("@")[-1]}

    def attachment_file(self, mid: str, aid: str) -> Tuple[str, str, str]:
        m = self.store.message(mid)
        if m is None:
            raise NotFound("no such message")
        att = next((a for a in m.get("attachments") or [] if a.get("id") == aid or a.get("cid") == aid), None)
        if att is None:
            raise NotFound("no such attachment")
        folder = os.path.join(self.folder, "files")
        os.makedirs(folder, exist_ok=True)
        safe = re.sub(r"[^\w.-]+", "_", f"{mid}-{att['id'] or att.get('cid')}")[:120]
        path = os.path.join(folder, safe)
        if not os.path.isfile(path):
            if att.get("data"):
                data = mime.b64url_decode(att["data"])
            else:
                if self.provider is None:
                    raise Refused("Mail isn't connected.")
                try:
                    data = self.provider.attachment(mid, att["id"])
                except ProviderError as exc:
                    raise Invalid(str(exc)) from None
            with open(path + ".part", "wb") as f:
                f.write(data)
            os.replace(path + ".part", path)
        return path, att.get("mime") or "application/octet-stream", att.get("name") or "attachment"

    # -- the user's actions (and agents'): optimistic in the cache, then the provider's

    def _relabel(self, tids: Iterable[str], add: Iterable[str] = (), remove: Iterable[str] = ()) -> Dict[str, dict]:
        """The cache's threads relabelled at once (the list is right before the provider answers) -> each one as it
        was, to put back if the provider refuses."""
        was = {}
        for tid in tids:
            t = self.store.thread(tid)
            if t is None:
                continue
            was[tid] = json.loads(json.dumps(t))
            for m in t.get("messages") or []:
                if "DRAFT" in (m.get("labels") or []):
                    continue
                ls = [x for x in m.get("labels") or [] if x not in set(remove)]
                for a in add:
                    if a not in ls:
                        ls.append(a)
                m["labels"] = ls
            self.store.put_thread({**t, "history": ""})
        return was

    def act(self, action: str, tids: List[str], label: str = "", until=None, by: Optional[Caller] = None,
            quiet: bool = False) -> dict:
        """One of ACTIONS on threads -> {ok, undo: the action that undoes it, rows}."""
        if action not in ACTIONS and action != "unmove":
            raise Invalid(f"action: one of {', '.join(ACTIONS)}")
        if not tids:
            raise Invalid("which threads?")
        p = self.provider
        if p is None:
            raise Refused("Mail isn't connected.")
        add: List[str] = []
        remove: List[str] = []
        undo = {"action": INVERSE.get(action, ""), "threads": tids}
        if action in ("label", "unlabel", "move", "unmove"):
            label = self._label_id(label, make=action in ("label", "move"))
            undo["label"] = label
        if action == "done":
            remove = ["INBOX"]
        elif action == "inbox":
            add = ["INBOX"]
        elif action == "star":
            add = ["STARRED"]
        elif action == "unstar":
            remove = ["STARRED"]
        elif action == "read":
            remove = ["UNREAD"]
        elif action == "unread":
            add = ["UNREAD"]
        elif action == "label":
            add = [label]
        elif action == "unlabel":
            remove = [label]
        elif action == "move":
            add, remove = [label], ["INBOX"]
        elif action == "unmove":
            add, remove = ["INBOX"], [label]
        elif action == "spam":
            add, remove = ["SPAM"], ["INBOX"]
        elif action == "not_spam":
            add, remove = ["INBOX"], ["SPAM"]
        elif action == "snooze":
            when = _num(until)
            if when <= time.time() + 30:
                raise Invalid("Pick a time in the future to snooze until.")
            remove = ["INBOX"]
            for tid in tids:
                self.store.snooze(tid, when)
            undo["until"] = when
        elif action == "unsnooze":
            add = ["INBOX"]
            for tid in tids:
                old = self.store.unsnooze(tid)
                if old:
                    undo["until"] = old
        if action in ("trash", "untrash"):
            was = self._relabel(tids, add=["TRASH"] if action == "trash" else [],
                                remove=["INBOX"] if action == "trash" else ["TRASH"])
            if action == "untrash":
                self._relabel(tids, add=["INBOX"])
        else:
            was = self._relabel(tids, add, remove)
        if action == "done":
            for tid in tids:
                if (self.store.reminders().get(tid) or {}).get("state") == "due":
                    self.store.drop_reminder(tid)
                self.store.forget_woke(tid)
        try:
            if action == "trash":
                p.trash(tids)
            elif action == "untrash":
                p.untrash(tids)
                p.modify(tids, add=["INBOX"])
            else:
                p.modify(tids, add, remove)
        except ProviderError as exc:
            for tid, t in was.items():
                self.store.put_thread(t)
            if action == "snooze":
                for tid in tids:
                    self.store.unsnooze(tid)
            self._fail(exc)
            raise Invalid(f"Gmail didn't take it: {exc}") from None
        rows = self.rows(self.store.threads(tids))
        if not quiet:
            self.tell_panels({"kind": "threads", "rows": rows, "counts": self.counts()})
        return {"ok": True, "undo": undo, "rows": rows}

    def _fail(self, exc: ProviderError) -> None:
        if isinstance(exc, Offline):
            self._set_status("offline", str(exc))
        elif isinstance(exc, AuthExpired):
            self._set_status("expired", str(exc))

    def _label_id(self, label: str, make: bool = False) -> str:
        label = (label or "").strip()
        if not label:
            raise Invalid("which label?")
        for lb in self.labels:
            if label in (lb["id"],) or lb["name"].lower() == label.lower():
                return lb["id"]
        if not make:
            raise Invalid(f"no label {label!r}")
        return self.create_label(label)["id"]

    def create_label(self, name: str) -> dict:
        name = name.strip()
        if not name:
            raise Invalid("A label needs a name.")
        if self.provider is None:
            raise Refused("Mail isn't connected.")
        for lb in self.labels:
            if lb["name"].lower() == name.lower():
                return lb
        try:
            lb = self.provider.create_label(name)
        except ProviderError as exc:
            raise Invalid(str(exc)) from None
        self.labels = self.labels + [lb]
        self.store.set_setting("labels", self.labels)
        self.tell_panels({"kind": "labels", "labels": [x for x in self.labels if x.get("type") == "user"]})
        return lb

    # -- what the user has open, told to the attached agents

    def viewed(self, instance: Instance, ask: dict) -> None:
        tid = str(ask.get("thread") or "")
        self._views[instance.id] = {"thread": tid, "view": str(ask.get("view") or ""), "at": time.time()}
        if tid:
            self.seen(tid)
        old = self._view_timers.pop(instance.id, None)
        if old is not None:
            old.cancel()
        t = threading.Timer(VIEW_SETTLE, self._tell_view, args=(instance,))
        t.daemon = True
        self._view_timers[instance.id] = t
        t.start()

    def forget_view(self, instance: Instance) -> None:
        try:
            if self.galaxia.at(instance).panels.count():
                return
        except GalaxiaError:
            pass
        self._views.pop(instance.id, None)

    def view(self, instance: Optional[Instance]) -> Optional[dict]:
        if instance is None:
            return None
        try:
            if not self.galaxia.at(instance).panels.count():
                return None
        except GalaxiaError:
            return None
        return self._views.get(instance.id) or {"thread": "", "view": ""}

    def _tell_view(self, instance: Instance) -> None:
        v = self._views.get(instance.id) or {}
        key = (v.get("thread") or "", v.get("view") or "")
        if self._view_told.get(instance.id) == key or not key[0]:
            return
        t = self.store.thread(key[0])
        if t is None:
            return
        self._view_told[instance.id] = key
        r = self.row(t)
        text = f"The user opened the thread \"{r['subject']}\" ({', '.join(r['who'])}) in the Mail panel  " \
               f"[thread {t['id']}]"
        here, now = self.galaxia.at(instance), time.time()
        try:
            chans = here.agents.attached()
        except GalaxiaError:
            return
        for chan in chans:
            if chan == self._agent_channel():
                continue
            try:
                here.agents.tell(text, channel=chan, source=STREAM, author="the user", timestamp=now,
                                 id=f"mail-view:{instance.id}:{now:.6f}:{chan}")
            except GalaxiaError:
                pass

    def seen(self, tid: str) -> None:
        """A thread opened (or its notification clicked): its notifications cleared, a woken snooze no longer new."""
        for key in (f"thread:{tid}", f"snooze:{tid}", f"noreply:{tid}"):
            for here in self.instances():
                try:
                    here.notices.clear(key)
                except GalaxiaError:
                    pass

    # -- new mail

    def _arrived(self, t: dict, m: dict) -> None:
        tid = t["id"]
        self.store.saw(m.get("from") or {}, at=m.get("date"))
        if self.store.snoozes().get(tid):
            self.store.unsnooze(tid)                      # a reply wakes a snoozed thread: it's in the inbox again
        rem = self.store.reminders().get(tid)
        if rem and rem["state"] == "waiting":
            self.store.drop_reminder(tid)                 # someone answered
        settings = self._settings()
        if any(settings["ai"].get(f) for f in ("summaries", "labels", "replies")):
            if tid in self._queue:
                self._queue.remove(tid)
            self._queue.append(tid)
        ai = self.store.ai(tid)
        split = self.split_of(t, ai)
        vip = (m.get("from") or {}).get("address", "").lower() in settings["vips"]
        how = settings["tell_agents"]
        if how == "all" or (how == "important" and (split == "important" or vip)):
            self._tell_new(t, m)
        ai_sorts = settings["ai"].get("labels")
        if vip or (not ai_sorts and split == "important"):
            self._notify_new(t, m, vip)
        self.tell_panels({"kind": "new", "thread": tid})

    def _tell_new(self, t: dict, m: dict) -> None:
        if not self.store.first_time(f"told:{m['id']}"):
            return
        frm = m.get("from") or {}
        snippet = " ".join((m.get("text") or m.get("snippet") or "").split())[:300]
        text = f"New mail from {mime.said(frm)}: \"{m.get('subject') or '(no subject)'}\" -- {snippet}  " \
               f"[thread {t['id']}]"
        mine = self._agent_channel()
        for here in self.instances():
            try:
                chans = here.agents.attached()
            except GalaxiaError:
                continue
            for chan in chans:
                if chan == mine:
                    continue
                try:
                    here.agents.tell(text, channel=chan, source=STREAM, author=mime.name_of(frm),
                                     timestamp=m.get("date") or time.time(), id=f"mail:{m['id']}:{chan}")
                except GalaxiaError:
                    pass

    def _notify_new(self, t: dict, m: dict, vip: bool = False) -> None:
        if not self._settings()["notify"] or not self.store.first_time(f"notified:{m['id']}"):
            return
        frm = m.get("from") or {}
        title = f"{mime.name_of(frm)}" + (" · VIP" if vip else "")
        text = f"{m.get('subject') or '(no subject)'} -- {' '.join((m.get('snippet') or '').split())[:160]}"
        self._notice(title, text, f"thread:{t['id']}", {"thread": t["id"]})

    def _notice(self, title: str, text: str, key: str, where: dict, pop: bool = True) -> None:
        for here in self.instances():
            try:
                here.notices.send(title, text, key, ["ag", "system"] if pop else [], where)
            except GalaxiaError:
                pass

    # -- the tick: snoozes waking, reminders due, messages held to send, the AI's batches

    def tick(self, now: Optional[float] = None) -> None:
        now = now or time.time()
        if self.provider is None:
            return
        for tid, until in self.store.snoozes().items():
            if until <= now:
                self._wake_snooze(tid)
        for tid, r in self.store.reminders("waiting").items():
            if r["due"] <= now:
                self._reminder_due(tid, r)
        for h in self.store.holding():
            if h["at"] <= now and h["id"] not in self._send_timers:
                self._send_held(h["id"])
        self._triage_due(now)

    def _wake_snooze(self, tid: str) -> None:
        try:
            self.provider.modify([tid], add=["INBOX", "UNREAD"])
        except ProviderError as exc:
            self._fail(exc)
            return
        self.store.wake(tid)
        self._relabel([tid], add=["INBOX", "UNREAD"])
        t = self.store.thread(tid)
        r = self.row(t) if t else {"subject": "a thread"}
        self._notice(f"Snooze ended: {r['subject']}", ", ".join(r.get("who") or []), f"snooze:{tid}",
                     {"thread": tid})
        self.tell_panels({"kind": "threads", "rows": [r] if t else [], "counts": self.counts(),
                          "toast": f"Back from snooze: {r['subject']}"})

    def _reminder_due(self, tid: str, r: dict) -> None:
        t = self.store.thread(tid)
        if t is None:
            self.store.drop_reminder(tid)
            return
        me = self._me()
        msgs = shown_messages(t)
        after = [m for m in msgs if m.get("date", 0) > r["at"] - 1 and
                 (m.get("from") or {}).get("address", "").lower() != me]
        if after:
            self.store.drop_reminder(tid)
            return
        try:
            self.provider.modify([tid], add=["INBOX"])
        except ProviderError as exc:
            self._fail(exc)
            return
        self.store.set_reminder(tid, "due")
        self._relabel([tid], add=["INBOX"])
        row = self.row(self.store.thread(tid))
        self._notice(f"No reply yet: {row['subject']}", "No one has answered in "
                     f"{_days(r['days'])}.", f"noreply:{tid}", {"thread": tid})
        self.tell_panels({"kind": "threads", "rows": [row], "counts": self.counts()})
        if self._settings()["ai"].get("autodrafts"):
            self._ask_followup(tid, r)

    # -- sending: held for undo, or until later

    def _compose(self, c: dict) -> dict:
        """What the panel (or a draft) gives to send, checked: recipients real addresses, something to say."""
        out = {k: c.get(k) for k in ("subject", "text", "html", "thread", "in_reply_to", "references", "draft_id",
                                     "forward_of")}
        for k in ("to", "cc", "bcc"):
            out[k] = mime.addresses(c.get(k))
            bad = [p["address"] for p in out[k] if not mime.VALID.match(p["address"])]
            if bad:
                raise Invalid(f"Not an email address: {', '.join(bad)}")
        if not (out["to"] or out["cc"] or out["bcc"]):
            raise Invalid("Add someone to send it to.")
        out["attachments"] = [a for a in (c.get("attachments") or []) if isinstance(a, dict) and a.get("id")]
        out["html"] = clean(out["html"])[0] if out.get("html") else ""
        out["subject"] = str(out.get("subject") or "")
        out["text"] = str(out.get("text") or "") or mime.html_to_text(out["html"])
        return out

    def send(self, instance: Optional[Instance], compose: dict, at=None, remind_days=None,
             agent_draft: str = "") -> dict:
        if self.provider is None:
            raise Refused("Mail isn't connected.")
        c = self._compose(compose)
        when = _num(at) if at else 0.0
        now = time.time()
        if at and when < now + 30:
            raise Invalid("Pick a time in the future to send it.")
        undo = int(self._settings()["undo_seconds"])
        data = {"compose": c, "remind_days": _num(remind_days) if remind_days else 0, "agent_draft": agent_draft,
                "gatherer": instance.gatherer if instance else ""}
        h = self.store.hold("later" if at else "undo", when if at else now + undo, data)
        if agent_draft:
            d = self.store.get_draft(agent_draft)
            if d and d["status"] == "pending":
                self.store.set_draft(agent_draft, status="sending")
                self.tell_panels({"kind": "draft", "draft": self._shown(self.store.get_draft(agent_draft))})
        if not at:
            if undo <= 0:
                self._send_held(h["id"])
                return self.store.held(h["id"])
            t = threading.Timer(undo, self._send_held, args=(h["id"],))
            t.daemon = True
            with self._lock:
                self._send_timers[h["id"]] = t
            t.start()
        else:
            self.tell_panels({"kind": "held", "held": h, "counts": self.counts()})
        return h

    def unsend(self, hid: str) -> dict:
        """A message held (undo send, or send later) taken back -> its compose, to open again."""
        with self._lock:
            h = self.store.held(hid)
            if h is None or h["state"] != "waiting":
                raise Refused("It has already been sent.")
            t = self._send_timers.pop(hid, None)
            if t is not None:
                t.cancel()
            self.store.set_held(hid, state="cancelled")
        did = h["data"].get("agent_draft")
        if did:
            d = self.store.get_draft(did)
            if d and d["status"] == "sending":
                self.store.set_draft(did, status="pending")
                self.tell_panels({"kind": "draft", "draft": self._shown(self.store.get_draft(did))})
        self.tell_panels({"kind": "held", "held": self.store.held(hid), "counts": self.counts()})
        return {"compose": h["data"]["compose"], "agent_draft": did or "", "held": self.store.held(hid)}

    def _send_held(self, hid: str) -> None:
        with self._lock:
            self._send_timers.pop(hid, None)
            h = self.store.held(hid)
            if h is None or h["state"] != "waiting":
                return
            self.store.set_held(hid, state="sending")
        c = h["data"]["compose"]
        try:
            raw = mime.build(c, {"name": self.account.get("name") or "", "address": self._me()},
                             self._attachments_of(c))
            got = self.provider.send(raw, c.get("thread") or "")
        except (ProviderError, OSError, ValueError) as exc:
            if isinstance(exc, ProviderError):
                self._fail(exc)
            self.store.set_held(hid, state="failed", error=str(exc))
            self.tell_panels({"kind": "held", "held": self.store.held(hid), "counts": self.counts(),
                              "toast": f"Couldn't send \"{c.get('subject') or '(no subject)'}\": {exc}"})
            self._notice("Mail couldn't send a message", f"{c.get('subject') or '(no subject)'}: {exc}",
                         f"failed:{hid}", {"held": hid})
            return
        self.store.set_held(hid, state="sent", sent_id=got.get("id", ""))
        if c.get("draft_id"):
            try:
                self.provider.delete_draft(c["draft_id"])
            except ProviderError:
                pass
        for k in ("to", "cc", "bcc"):
            for p in c.get(k) or []:
                self.store.saw(p, wrote=True)
        tid = got.get("thread_id") or c.get("thread") or ""
        if tid:
            try:
                self._refetch(tid, live=False)
            except ProviderError:
                pass
            if h["data"].get("remind_days"):
                days = h["data"]["remind_days"]
                self.store.remind(tid, time.time() + days * 86400, got.get("id", ""), days)
            if (self.store.reminders().get(tid) or {}).get("state") == "due":
                self.store.drop_reminder(tid)
        self._record("mail.sent", {"thread": tid, "message": got.get("id", ""), "subject": c.get("subject") or "",
                                   "draft": h["data"].get("agent_draft") or None}, h["data"].get("gatherer"))
        did = h["data"].get("agent_draft")
        if did:
            d = self.store.get_draft(did)
            if d:
                edited = _changed(d["data"], c)
                self.store.set_draft(did, status="sent", done=time.time())
                self._tell_drafter(d, f"The user sent your draft {did} (\"{c.get('subject') or ''}\")" +
                                   (", after editing it" if edited else "") + ".")
                self.tell_panels({"kind": "draft", "draft": self._shown(self.store.get_draft(did))})
        rows = self.rows(self.store.threads([tid])) if tid else []
        self.tell_panels({"kind": "sent", "held": self.store.held(hid), "rows": rows, "counts": self.counts()})

    def _attachments_of(self, c: dict) -> List[Tuple[str, str, bytes]]:
        out = []
        if c.get("forward_of"):
            m = self.store.message(c["forward_of"])
            for a in (m or {}).get("attachments") or []:
                if a.get("inline"):
                    continue
                path, kind, name = self.attachment_file(m["id"], a["id"] or a.get("cid"))
                with open(path, "rb") as f:
                    out.append((name, kind, f.read()))
        for a in c.get("attachments") or []:
            path = os.path.join(self.folder, "staged", re.sub(r"[^\w-]", "", str(a["id"])))
            if os.path.isfile(path):
                with open(path, "rb") as f:
                    out.append((a.get("name") or "file", a.get("mime") or "application/octet-stream", f.read()))
        return out

    def stage(self, name: str, kind: str, data: bytes) -> dict:
        if len(data) > 25 * 1024 * 1024:
            raise Invalid("Gmail takes attachments up to 25 MB.")
        folder = os.path.join(self.folder, "staged")
        os.makedirs(folder, exist_ok=True)
        sid = uuid.uuid4().hex[:16]
        with open(os.path.join(folder, sid), "wb") as f:
            f.write(data)
        return {"id": sid, "name": os.path.basename(name or "file")[:200], "mime": kind or "application/octet-stream",
                "size": len(data)}

    # -- the user's own drafts, kept in Gmail's Drafts

    def save_draft(self, compose: dict, draft_id: str = "") -> dict:
        if self.provider is None:
            raise Refused("Mail isn't connected.")
        c = {k: compose.get(k) for k in ("subject", "text", "html", "thread", "in_reply_to", "references")}
        for k in ("to", "cc", "bcc"):
            c[k] = [p for p in mime.addresses(compose.get(k)) if mime.VALID.match(p["address"])]
        c["html"] = clean(c["html"])[0] if c.get("html") else ""
        try:
            raw = mime.build(c, {"name": self.account.get("name") or "", "address": self._me()})
            got = self.provider.save_draft(raw, c.get("thread") or "", draft_id)
        except ProviderError as exc:
            self._fail(exc)
            raise Invalid(f"Gmail didn't keep the draft: {exc}") from None
        self._drafts_cache = None
        return {"draft_id": got["id"], "thread": got.get("thread_id", "")}

    def delete_draft(self, draft_id: str) -> None:
        if self.provider is None or not draft_id:
            return
        try:
            self.provider.delete_draft(draft_id)
        except ProviderError as exc:
            raise Invalid(str(exc)) from None
        self._drafts_cache = None

    # -- agents' drafts: waiting for the user's Send, Edit or Discard

    def _shown(self, d: dict) -> dict:
        c = d["data"]
        return {**d, "to": c.get("to") or [], "subject": c.get("subject") or "", "text": c.get("text") or ""}

    def settle(self, instance: Optional[Instance], ask: dict) -> dict:
        d = self.store.get_draft(str(ask.get("id") or ""))
        if d is None or d["status"] not in ("pending",):
            raise NotFound("no draft waiting with that id")
        action = ask.get("action")
        if action == "discard":
            if d.get("gmail_id"):
                try:
                    self.provider.delete_draft(d["gmail_id"])
                except (ProviderError, AttributeError):
                    pass
            d = self.store.set_draft(d["id"], status="discarded", done=time.time())
            self._record("mail.discarded", {"draft": d["id"], "thread": d["thread"] or None},
                         instance.gatherer if instance else "")
            self._tell_drafter(d, f"The user discarded your draft {d['id']} (\"{d['data'].get('subject') or ''}\"); "
                                  "nothing was sent.")
            self.tell_panels({"kind": "draft", "draft": self._shown(d), "counts": self.counts()})
            return self._shown(d)
        if action == "edit":
            c = {**d["data"], **{k: v for k, v in _object(ask.get("compose") or {}).items()}}
            d = self.store.set_draft(d["id"], data=c)
            self.tell_panels({"kind": "draft", "draft": self._shown(d)})
            return self._shown(d)
        if action == "send":
            c = {**d["data"], **{k: v for k, v in _object(ask.get("compose") or {}).items()}}
            if d.get("gmail_id"):
                c["draft_id"] = d["gmail_id"]
            h = self.send(instance, c, agent_draft=d["id"])
            return {**self._shown(self.store.get_draft(d["id"])), "held": h}
        raise Invalid("action: send, edit or discard")

    def _tell_drafter(self, d: dict, text: str) -> None:
        if not d.get("by_channel"):
            return
        for here in self.instances():
            if not d.get("gatherer") or here.instance.gatherer == d.get("gatherer"):
                try:
                    here.agents.tell(text, channel=d["by_channel"], source=STREAM, author="the user")
                except GalaxiaError:
                    continue
                return

    def _record(self, type_: str, payload: dict, gatherer: str = "", channel: Optional[str] = None) -> None:
        heres = [h for h in self.instances() if not gatherer or h.instance.gatherer == gatherer][:1]
        for here in heres:
            try:
                here.events.insert([{"type": type_, "payload": payload}], channel=channel)
            except GalaxiaError:
                pass

    # -- the app's own agent

    def _agent_channel(self) -> str:
        return (self.store.setting("agent") or {}).get("channel", "")

    def _agent(self) -> Optional[Tuple[Here, str]]:
        a = self.store.setting("agent")
        if not a:
            return None
        found = []
        for i in self.instances():
            try:
                if a.get("channel") in i.agents.attached():
                    found.append(i)
            except GalaxiaError:
                pass
        inst = next((i for i in found if i.instance.id == a.get("instance")), found[0] if found else None)
        return (inst, a["channel"]) if inst is not None else None

    def _tell_agent(self, text: str, said: Optional[dict] = None, key: Optional[str] = None,
                    instance: Optional[Here] = None) -> bool:
        """`text` to the app's agent -- started with it if it has none -- or kept and sent again while its terminal
        can't take it (Busy). -> whether it went, or waits to."""
        mode = os.environ.get(AGENT_ENV, "").lower()
        if mode == "off":
            self.agent_error = "The AI is off here (its agent isn't started on this platform)."
            return False
        if mode == "hold":                                  # (its tests': kept, for them to answer with its tools)
            self.held_asks.append({"text": text, "said": said})
            return True
        got = self._agent()
        try:
            if got is not None:
                got[0].agents.send(got[1], text, **(said or {}))
                self.agent_error = ""
                return True
            inst = instance or next(iter(self.instances()), None)
            if inst is None:
                self.agent_error = "Open the Mail panel so its AI can start."
                return False
            ch = inst.agents.start(text, name=AGENT_NAME)
            self.store.set_setting("agent", {"instance": inst.instance.id, "gatherer": inst.instance.gatherer,
                                             "channel": ch})
            self.agent_error = ""
            return True
        except Busy:
            self._later(text, said, key)
            return True
        except GalaxiaError as exc:
            self.agent_error = f"Mail's AI couldn't be reached: {exc}"
            self.tell_panels({"kind": "status", "setup": self.setup()})
            return False

    def _later(self, text: str, said: Optional[dict], key: Optional[str]) -> None:
        with self._lock:
            self._outbox = [m for m in self._outbox if key is None or m[2] != key] + [[text, said, key, 0]]
            if self._outbox_timer is None and not self._stop.is_set():
                self._outbox_timer = threading.Timer(SEND_RETRY, self._send_later)
                self._outbox_timer.daemon = True
                self._outbox_timer.start()

    def _send_later(self) -> None:
        with self._lock:
            self._outbox_timer = None
            waiting, self._outbox = self._outbox, []
        for text, said, key, tries in waiting:
            got = self._agent()
            try:
                if got is None:
                    self._tell_agent(text, said, key)
                else:
                    got[0].agents.send(got[1], text, **(said or {}))
            except Busy:
                if tries + 1 < SEND_TRIES:
                    with self._lock:
                        self._outbox.append([text, said, key, tries + 1])
            except GalaxiaError as exc:
                self.agent_error = f"Mail's AI couldn't be reached: {exc}"
        with self._lock:
            if self._outbox and self._outbox_timer is None and not self._stop.is_set():
                self._outbox_timer = threading.Timer(SEND_RETRY, self._send_later)
                self._outbox_timer.daemon = True
                self._outbox_timer.start()

    def used(self, caller: Caller) -> None:
        pass

    def _queue_untriaged(self) -> None:
        if not any(self._settings()["ai"].get(f) for f in ("summaries", "labels", "replies")):
            return
        ais = self.store.ais()
        for t in self.store.threads_with("INBOX", without=("SPAM", "TRASH"), most=TRIAGE_MOST):
            msgs = shown_messages(t)
            upto = msgs[-1]["id"] if msgs else ""
            if (ais.get(t["id"]) or {}).get("upto") != upto and t["id"] not in self._queue:
                self._queue.append(t["id"])

    def _triage_due(self, now: float) -> None:
        settings = self._settings()
        if not any(settings["ai"].get(f) for f in ("summaries", "labels", "replies")) or not self._queue:
            return
        if self._triaging and now - min(self._triaging.values()) < TRIAGE_STALE:
            return
        if self._triage_at and now - self._triage_at < self.triage_every:
            return
        if not self._triage_at and now - self._started_at < self.triage_first:
            return
        batch = []
        while self._queue and len(batch) < TRIAGE_MOST:
            tid = self._queue.pop(0)
            t = self.store.thread(tid)
            if t is not None and "INBOX" in _labels(t):
                batch.append(t)
        if not batch:
            return
        text = self._triage_message(batch)
        self._triage_at = now
        if self._tell_agent(text, {"kind": "triage", "fields": {"count": len(batch)}}, key="triage"):
            self._triaging = {t["id"]: now for t in batch}
            self.tell_panels({"kind": "triaging", "threads": list(self._triaging)})
        else:
            self._queue = [t["id"] for t in batch] + self._queue

    def _triage_message(self, batch: List[dict]) -> str:
        s = self._settings()
        want = [w for w, on in (("split", s["ai"].get("labels")), ("marks", s["ai"].get("labels")),
                                ("summary", s["ai"].get("summaries")), ("replies", s["ai"].get("replies"))) if on]
        custom = ", ".join(f"{x['id']} ({x['name']})" for x in s["splits"])
        parts = [f"(Mail · triage: {len(batch)} new thread{'s' if len(batch) != 1 else ''} to sort)", "",
                 f"Sort these threads from the user's inbox ({self._me() or 'their address'}). For each, decide:"]
        if "split" in want:
            parts.append("- split: important (people writing to the user that they'd want to see now), other "
                         "(everything else from people), news (newsletters, marketing), notifications (automated: "
                         "receipts, alerts, reviews requested, bookings)" + (f". The user's own splits ({custom}) "
                                                                            "are decided by their rules, not by you."
                                                                            if custom else "."))
        if "marks" in want:
            parts.append("- marks: any of needs_reply (they expect an answer from the user), waiting (the user is "
                         "waiting on someone), meeting (it's about a meeting or its time), fyi (just to read).")
        if "summary" in want:
            parts.append("- summary: one line, at most 90 characters, of what matters in the thread now (not "
                         "\"Maya asks...\" filler: say the point).")
        if "replies" in want:
            parts.append("- replies: for a thread that needs a reply, 2 or 3 short replies in the user's voice (each "
                         "under 140 characters, ready to send, different in intent: yes / no / later). Otherwise none.")
        parts += ["", "The threads (newest message last; quoted text left out):", ""]
        me = self._me()
        for t in batch:
            msgs = shown_messages(t)
            parts.append(f"### thread {t['id']}: {msgs[0].get('subject') if msgs else ''}")
            for m in msgs[-3:]:
                frm = m.get("from") or {}
                who = "the user" if frm.get("address", "").lower() == me else mime.said(frm)
                body = _unquoted(m.get("text") or "")[:900]
                parts.append(f"From {who}, {_when(m.get('date'))}:\n{body}")
            parts.append("")
        parts.append("Then call mail_triage once, with every thread above: its id and " + ", ".join(want) +
                     ". Don't read or change anything else. Then say in a sentence how many you sorted.")
        return "\n".join(parts)

    def triage_tool(self, args: dict) -> str:
        items = args.get("threads")
        if not isinstance(items, list) or not items:
            raise Invalid("mail_triage: `threads`, a list of {id, split, marks, summary, replies}")
        settings = self._settings()
        done, unknown = [], []
        for it in items:
            if not isinstance(it, dict):
                raise Invalid("mail_triage: each thread is {id, split, marks, summary, replies}")
            tid = str(it.get("id") or "")
            t = self.store.thread(tid)
            if t is None:
                unknown.append(tid)
                continue
            split = str(it.get("split") or "").lower()
            if split and split not in SPLIT_IDS:
                raise Invalid(f"mail_triage: {tid}'s split is one of {', '.join(SPLIT_IDS)}")
            marks = [str(x).lower() for x in it.get("marks") or [] if str(x).lower() in MARKS]
            summary = " ".join(str(it.get("summary") or "").split())[:160]
            replies = [" ".join(str(r).split())[:300] for r in it.get("replies") or [] if str(r).strip()][:3]
            msgs = shown_messages(t)
            was = self.store.ai(tid) or {}
            self.store.put_ai(tid, split=split or None, marks=marks, summary=summary or None, replies=replies,
                              upto=msgs[-1]["id"] if msgs else "")
            self._triaging.pop(tid, None)
            done.append(tid)
            if settings["ai"].get("labels") and split == "important" and was.get("split") != "important" and msgs:
                last = msgs[-1]
                if (last.get("from") or {}).get("address", "").lower() != self._me() and \
                        time.time() - (last.get("date") or 0) < NOTIFY_FRESH:
                    self._notify_new(t, last)
                if settings["tell_agents"] == "important":
                    self._tell_new(t, last)
        if unknown and not done:
            raise Invalid(f"mail_triage: no thread {', '.join(unknown)}")
        self.tell_panels({"kind": "threads", "rows": self.rows(self.store.threads(done)), "counts": self.counts(),
                          "triaged": done})
        return f"Sorted {len(done)} thread{'s' if len(done) != 1 else ''}." + \
            (f" Not found: {', '.join(unknown)}." if unknown else "")

    def _voice(self) -> str:
        """A few of the user's own messages, for the agent to write as they do."""
        me, out = self._me(), []
        for t in self.store.threads_with("SENT", most=20):
            for m in shown_messages(t):
                if (m.get("from") or {}).get("address", "").lower() == me:
                    body = _unquoted(m.get("text") or "").strip()
                    if 40 < len(body) < 900:
                        out.append(body)
            if len(out) >= 3:
                break
        return "\n---\n".join(out[:3])

    def ask_write(self, instance: Optional[Instance], ask: dict) -> dict:
        if not self._settings()["ai"].get("write"):
            raise Refused("Write with AI is off in Mail's settings.")
        compose = _object(ask.get("compose") or {})
        instruction = " ".join(str(ask.get("instruction") or "").split())[:1000]
        change = str(ask.get("change") or "")
        if change and change not in ("shorter", "friendlier", "formal", "grammar"):
            raise Invalid("change: shorter, friendlier, formal or grammar")
        if not instruction and not change:
            raise Invalid("Say what to write.")
        a = self.store.ask("write", {"compose": compose, "instruction": instruction, "change": change})
        what = instruction or {"shorter": "make it shorter", "friendlier": "make it friendlier",
                               "formal": "make it more formal", "grammar": "fix the grammar"}[change]
        text = self._write_message(a["id"], compose, instruction, change)
        here = self.galaxia.at(instance) if instance else None
        if not self._tell_agent(text, {"kind": "write", "fields": {"what": what[:80]}}, instance=here):
            self.store.answer(a["id"], {"error": self.agent_error}, status="failed")
            raise Refused(self.agent_error or "Mail's AI couldn't be reached.")
        return {"request": a["id"]}

    def _write_message(self, rid: str, compose: dict, instruction: str, change: str) -> str:
        what = instruction or change
        parts = [f"(Mail · write: {what[:80]})", "",
                 f"Write an email for the user ({self.account.get('name') or self._me()}), in their voice."]
        tid = str(compose.get("thread") or "")
        t = self.store.thread(tid) if tid else None
        if t is not None:
            parts += ["", "It answers this thread (newest last):"]
            for m in shown_messages(t)[-4:]:
                parts.append(f"From {mime.said(m.get('from') or {})}, {_when(m.get('date'))}:\n"
                             f"{_unquoted(m.get('text') or '')[:1500]}")
        to = ", ".join(mime.said(p) for p in mime.addresses(compose.get("to")))
        if to:
            parts.append(f"\nTo: {to}")
        if compose.get("subject"):
            parts.append(f"Subject: {compose['subject']}")
        draft = str(compose.get("text") or "").strip()
        if change:
            how = {"shorter": "Make it shorter: keep every point, drop the padding.",
                   "friendlier": "Make it friendlier and warmer, without gushing.",
                   "formal": "Make it more formal and polished.",
                   "grammar": "Fix spelling, grammar and punctuation only; change nothing else."}[change]
            parts += ["", how, "The draft as it is:", draft or "(empty)"]
        else:
            parts += ["", f"What the user wants to say: {instruction}"]
            if draft:
                parts += ["What they've written so far (keep what fits):", draft]
        voice = self._voice()
        if voice:
            parts += ["", "How the user writes (a few of their sent messages):", voice]
        parts += ["", f"Call mail_write once with request \"{rid}\" and the email's body as `text` (plain text, with "
                  "a greeting and sign-off as the user would, no subject line, no signature block: Mail adds it). "
                  "Don't send or draft anything else. Then say \"Written.\""]
        return "\n".join(parts)

    def write_tool(self, args: dict) -> str:
        rid = str(args.get("request") or "")
        a = self.store.get_ask(rid)
        if a is None or a["kind"] != "write":
            raise Invalid(f"mail_write: no writing request {rid!r}; it is in the message that asked you")
        text = str(args.get("text") or "").strip()
        if not text:
            raise Invalid("mail_write: the email's `text`")
        got = {"text": text, **({"subject": str(args["subject"])} if args.get("subject") else {})}
        self.store.answer(rid, got)
        self.tell_panels({"kind": "written", "request": rid, **got})
        return "Written: it is in the user's compose box for them to edit and send. Nothing was sent."

    def ask_question(self, instance: Optional[Instance], question: str) -> dict:
        if not self._settings()["ai"].get("ask"):
            raise Refused("Ask AI is off in Mail's settings.")
        question = " ".join(question.split())[:1000]
        if not question:
            raise Invalid("Ask a question.")
        a = self.store.ask("ask", {"question": question})
        text = (f"(Mail · ask: {question[:80]})\n\nThe user asks about their mail: {question}\n\n"
                "Find the answer with mail_search (Gmail's search syntax) and mail_read. Then call mail_answer once "
                f"with request \"{a['id']}\", the answer in a few sentences (plain, concrete: dates, times, amounts, "
                "who), and `threads`: the ids of the threads it comes from. If the mail doesn't say, answer that. "
                "Don't change, label or draft anything.")
        here = self.galaxia.at(instance) if instance else None
        if not self._tell_agent(text, {"kind": "ask", "fields": {"question": question[:80]}}, instance=here):
            self.store.answer(a["id"], {"error": self.agent_error}, status="failed")
            raise Refused(self.agent_error or "Mail's AI couldn't be reached.")
        return {"request": a["id"]}

    def answer_tool(self, args: dict) -> str:
        rid = str(args.get("request") or "")
        a = self.store.get_ask(rid)
        if a is None or a["kind"] != "ask":
            raise Invalid(f"mail_answer: no question {rid!r}; it is in the message that asked you")
        answer = str(args.get("answer") or "").strip()
        if not answer:
            raise Invalid("mail_answer: the `answer`")
        tids = [str(x) for x in args.get("threads") or [] if self.store.thread(str(x))]
        self.store.answer(rid, {"answer": answer, "threads": tids})
        self.tell_panels({"kind": "answer", "request": rid, "question": a["data"]["question"], "answer": answer,
                          "rows": self.rows(self.store.threads(tids))})
        return "Answered: the user sees it in the Mail panel."

    def _ask_followup(self, tid: str, r: dict) -> None:
        t = self.store.thread(tid)
        if t is None:
            return
        msgs = shown_messages(t)
        last = msgs[-1] if msgs else {}
        subject = (msgs[0].get("subject") if msgs else "") or "(no subject)"
        text = (f"(Mail · follow-up: {subject[:80]})\n\nThe user wrote in thread {tid} and no one has replied in "
                f"{_days(r['days'])}. Their last message, to {', '.join(mime.said(p) for p in last.get('to') or [])}:"
                f"\n{_unquoted(last.get('text') or '')[:1500]}\n\nDraft a short, friendly follow-up in the user's "
                f"voice with mail_draft (kind \"reply\", thread \"{tid}\"). It waits for the user to send. Don't send "
                "or change anything else.")
        voice = self._voice()
        if voice:
            text += "\n\nHow the user writes (a few of their sent messages):\n" + voice
        self._tell_agent(text, {"kind": "followup", "fields": {"subject": subject[:80]}}, key=f"followup:{tid}")

    # -- agents' tools

    def tool(self, answer: Callable[[], object]) -> ToolResult:
        try:
            got = answer()
        except GalaxiaError as exc:
            return ToolResult.error(str(exc))
        except ProviderError as exc:
            self._fail(exc)
            return ToolResult.error(f"Gmail: {exc}")
        return got if isinstance(got, ToolResult) else ToolResult.text(str(got))

    def _ready(self) -> None:
        if self.provider is None and not self.store.all_ids():
            raise Invalid("Mail isn't connected yet: ask the user to sign in to Google in the Mail panel.")

    def _thread_ref(self, ref: str, instance: Optional[Instance]) -> str:
        ref = str(ref or "").strip()
        if ref.lower() in ("open", "this", "here"):
            v = self.view(instance) or {}
            if not v.get("thread"):
                raise Invalid("The user has no thread open in the Mail panel.")
            return v["thread"]
        if self.store.thread(ref) is not None:
            return ref
        m = self.store.message(ref)
        if m is not None:
            return m["thread_id"]
        if self.provider is not None:
            try:
                self._refetch(ref, live=False)
            except ProviderError:
                pass
            if self.store.thread(ref) is not None:
                return ref
        raise Invalid(f"No thread {ref!r}: use a thread id from mail_read or mail_search, or \"open\".")

    def _view_line(self, instance: Optional[Instance]) -> str:
        v = self.view(instance)
        if v is None:
            return "The user's Mail panel isn't open."
        if v.get("thread"):
            t = self.store.thread(v["thread"])
            if t is not None:
                r = self.row(t)
                return f"Open in the user's Mail panel: the thread \"{r['subject']}\" [thread {t['id']}] " \
                       "(thread \"open\" names it)."
        return f"Open in the user's Mail panel: the list {v.get('view') or 'Important'}, no thread."

    def read_tool(self, instance: Optional[Instance], args: dict):
        self._ready()
        if args.get("attachment"):
            return self.attachment_tool(str(args["attachment"]))
        ref = args.get("thread") or args.get("id")
        if not ref:
            lines = [self._view_line(instance), f"The user's inbox ({self._me()}), by split, newest first:"]
            ais = self.store.ais()
            inbox = self.store.threads_with("INBOX", without=("SPAM", "TRASH"), most=400)
            for sid, name in [(s["id"], s["name"]) for s in self.splits()]:
                these = [t for t in inbox if self.split_of(t, ais.get(t["id"])) == sid]
                if not these:
                    continue
                lines.append(f"\n{name} ({len(these)}):")
                for r in self.rows(these[:8]):
                    lines.append(self._row_line(r))
            drafts = self.store.drafts()
            if drafts:
                lines.append("\nDrafts waiting for the user to send:")
                lines += [f"- {d['id']}: \"{d['data'].get('subject') or ''}\" to "
                          f"{', '.join(mime.said(p) for p in d['data'].get('to') or [])}" for d in drafts]
            return "\n".join(lines)
        tid = self._thread_ref(str(ref), instance)
        t = self.store.thread(tid)
        return self._thread_text(t, focus=str(ref) if str(ref) != tid else "")

    def _row_line(self, r: dict) -> str:
        bits = [f"- [thread {r['id']}] {_when(r['last'])} · {', '.join(r['who'])} · \"{r['subject']}\""]
        if r["unread"]:
            bits.append("(unread)")
        if r["marks"]:
            bits.append("[" + ", ".join(MARK_WORDS.get(x, x) for x in r["marks"]) + "]")
        bits.append(f"-- {r['summary'] or r['snippet'][:120]}")
        return " ".join(bits)

    def _thread_text(self, t: dict, focus: str = "") -> str:
        r = self.row(t)
        labels = [SYSTEM_SHOWN[x] for x in _labels(t) if x in SYSTEM_SHOWN] + [lb["name"] for lb in r["labels"]]
        head = f"Thread {t['id']}: \"{r['subject']}\" ({r['count']} message{'s' if r['count'] != 1 else ''}; " \
               f"{', '.join(labels) or 'archived'}"
        if r["marks"]:
            head += "; " + ", ".join(MARK_WORDS.get(x, x) for x in r["marks"])
        head += ")"
        if r["summary"]:
            head += f"\nAI summary: {r['summary']}"
        out = [head]
        for m in shown_messages(t):
            star = " <- this message" if focus and m["id"] == focus else ""
            to = ", ".join(mime.said(p) for p in m.get("to") or [])
            cc = ", ".join(mime.said(p) for p in m.get("cc") or [])
            out.append(f"\n[message {m['id']}]{star} From {mime.said(m.get('from') or {})} to {to}" +
                       (f", cc {cc}" if cc else "") + f", {_when(m.get('date'))}:")
            body = _unquoted(m.get("text") or "")
            out.append(body[:TEXT_FOR_AGENT] + (" …(cut)" if len(body) > TEXT_FOR_AGENT else ""))
            for a in m.get("attachments") or []:
                if a.get("inline") and not a.get("name"):
                    continue
                out.append(f"  Attachment: {a.get('name')} ({a.get('mime')}, {_size(a.get('size') or 0)}) "
                           f"[attachment {m['id']}/{a.get('id') or a.get('cid')}]")
        drafts = self.store.drafts(thread=t["id"])
        for d in drafts:
            out.append(f"\nA draft waits for the user to send: {d['id']}, by {d['by_name'] or 'an agent'}.")
        return "\n".join(out)

    def attachment_tool(self, ref: str):
        mid, _, aid = ref.partition("/")
        if not aid:
            raise Invalid("attachment: \"<message id>/<attachment id>\", as mail_read shows it")
        path, kind, name = self.attachment_file(mid, aid)
        size = os.path.getsize(path)
        what = f"{name} ({kind}, {_size(size)})"
        if kind.startswith("image/") and kind.split("/")[1] in ("png", "jpeg", "gif", "webp"):
            if size > AGENT_IMAGE:
                return ToolResult.text(f"{what}: a picture too large to give you; ask the user to look at it.")
            with open(path, "rb") as f:
                got = ToolResult.image(f.read(), kind)
            return ToolResult([{"type": "text", "text": f"The picture {what}:"}] + got.content)
        if kind == "application/pdf" or name.lower().endswith(".pdf"):
            text = _pdf_text(path)
            if text is None:
                return ToolResult.text(f"{what}: a PDF Mail couldn't read here (no pdftotext); ask the user.")
            return ToolResult.text(_cut(f"The text of the PDF {what}:", text))
        if kind.startswith("text/") or kind in ("application/json", "application/xml", "text/csv"):
            with open(path, "rb") as f:
                return ToolResult.text(_cut(f"The text of {what}:", f.read(AGENT_TEXT * 4).decode("utf-8", "replace")))
        return ToolResult.text(f"{what}: not a kind Mail can read (text, PDFs and pictures only).")

    def search_tool(self, args: dict) -> str:
        self._ready()
        q = str(args.get("query") or "").strip()
        if not q:
            raise Invalid("mail_search: a `query` (Gmail's search syntax)")
        most = max(1, min(int(args.get("limit") or 20), 50))
        if self.provider is not None:
            ids = self._fill(q, most=most)
            threads = self.store.threads(ids)
        else:
            threads = self.store.find_text(q, most)
        if not threads:
            return f"No mail matches {q!r}."
        return f"{len(threads)} thread{'s' if len(threads) != 1 else ''} match {q!r}, newest first (read one with " \
               "mail_read):\n" + "\n".join(self._row_line(r) for r in self.rows(threads))

    def draft_tool(self, instance: Instance, args: dict, caller: Caller) -> str:
        self._ready()
        text = args.get("text")
        if not isinstance(text, str) or not text.strip():
            raise Invalid("mail_draft: the email's `text`")
        if self.provider is None:
            raise Invalid("Mail isn't connected: the user needs to sign in first.")
        name = self._caller_name(instance, caller)
        if args.get("draft"):
            d = self.store.get_draft(str(args["draft"]))
            if d is None or d["status"] != "pending":
                raise Invalid(f"No draft {args['draft']} waiting: make a new one.")
            c = {**d["data"], "text": text, "html": ""}
            for k in ("to", "cc", "bcc", "subject"):
                if args.get(k):
                    c[k] = mime.addresses(args[k]) if k != "subject" else str(args[k])
            d = self.store.set_draft(d["id"], data=c)
            self._gmail_draft(d)
        else:
            kind = str(args.get("kind") or ("reply" if args.get("thread") else "new"))
            if kind not in ("new", "reply", "reply_all", "forward"):
                raise Invalid("kind: new, reply, reply_all or forward")
            c = self._draft_compose_for(kind, args, instance, text)
            why = "follow-up" if self._agent_channel() == caller.channel and kind == "reply" else ""
            d = self.store.draft(c, kind, c.get("thread") or "", caller.channel or "", name,
                                 instance.gatherer if instance else "", why)
            self._gmail_draft(d)
        d = self.store.get_draft(d["id"])
        self._record("mail.drafted", {"draft": d["id"], "thread": d["thread"] or None,
                                      "subject": d["data"].get("subject") or ""},
                     instance.gatherer if instance else "", caller.channel)
        self.tell_panels({"kind": "draft", "draft": self._shown(d), "counts": self.counts()})
        return (f"Draft {d['id']} (\"{d['data'].get('subject') or ''}\", to "
                f"{', '.join(mime.said(p) for p in d['data'].get('to') or []) or 'no one yet'}) is waiting in the "
                "Mail panel and in Gmail's Drafts. Nothing was sent: the user sends it, edits it or discards it, and "
                "you will be told which.")

    def _caller_name(self, instance: Optional[Instance], caller: Caller) -> str:
        if caller.channel and caller.channel == self._agent_channel():
            return "Mail's AI"
        try:
            for a in self.galaxia.at(instance).agents.list():
                if a.get("channel") == caller.channel:
                    return a.get("name") or "an agent"
        except (GalaxiaError, AttributeError):
            pass
        return "an agent"

    def _draft_compose_for(self, kind: str, args: dict, instance: Optional[Instance], text: str) -> dict:
        c: Dict[str, object] = {"to": mime.addresses(args.get("to")), "cc": mime.addresses(args.get("cc")),
                                "bcc": mime.addresses(args.get("bcc")), "subject": str(args.get("subject") or ""),
                                "text": text.strip(), "html": ""}
        if kind == "new":
            return c
        tid = self._thread_ref(str(args.get("thread") or ""), instance)
        t = self.store.thread(tid)
        msgs = shown_messages(t)
        me = self._me()
        inbound = [m for m in msgs if (m.get("from") or {}).get("address", "").lower() != me]
        last = (inbound or msgs)[-1]
        c["thread"] = tid
        if kind == "forward":
            c["subject"] = c["subject"] or mime.reply_subject(last.get("subject") or "", forward=True)
            c["text"] = f"{c['text']}\n\n{mime.forward_text(last)}"
            c["forward_of"] = last["id"]
            return c
        c["subject"] = c["subject"] or mime.reply_subject(msgs[0].get("subject") or "")
        c["in_reply_to"] = msgs[-1].get("message_id") or ""
        c["references"] = (msgs[-1].get("references") or "")
        if not c["to"]:
            if inbound:
                c["to"] = last.get("reply_to") or [last.get("from")]
            else:
                c["to"] = msgs[-1].get("to") or []
        if kind == "reply_all" and not args.get("cc"):
            seen = {p["address"] for p in c["to"]} | {me}
            extra = []
            for p in (last.get("to") or []) + (last.get("cc") or []):
                if p["address"] not in seen:
                    seen.add(p["address"])
                    extra.append(p)
            c["cc"] = extra
        return c

    def _gmail_draft(self, d: dict) -> None:
        """An agent's draft kept in Gmail's Drafts too (made, or replaced)."""
        c = d["data"]
        try:
            raw = mime.build({**c, "to": [p for p in mime.addresses(c.get("to")) if mime.VALID.match(p["address"])]},
                             {"name": self.account.get("name") or "", "address": self._me()})
            got = self.provider.save_draft(raw, c.get("thread") or "", d.get("gmail_id") or "")
            self.store.set_draft(d["id"], gmail_id=got["id"])
        except ProviderError as exc:
            self._fail(exc)

    def label_tool(self, instance: Instance, args: dict, caller: Caller) -> str:
        self._ready()
        action = str(args.get("action") or "")
        if action not in AGENT_ACTIONS:
            raise Invalid(f"mail_label: action is one of {', '.join(AGENT_ACTIONS)}")
        refs = args.get("threads")
        if isinstance(refs, str):
            refs = [refs]
        if not isinstance(refs, list) or not refs:
            raise Invalid("mail_label: `threads`, thread ids (or \"open\")")
        tids = []
        for r in refs:
            tid = self._thread_ref(str(r), instance)
            if tid not in tids:
                tids.append(tid)
        mapped = {"archive": "done", "unarchive": "inbox"}.get(action, action)
        until = None
        if action == "snooze":
            until = _when_from(args.get("until"))
            if until is None:
                raise Invalid("mail_label: snooze needs `until`: an ISO time (2026-12-09T09:00) or seconds since "
                              "1970")
        got = self.act(mapped, tids, label=str(args.get("label") or ""), until=until, quiet=True)
        name = self._caller_name(instance, caller)
        subjects = [r["subject"] for r in got["rows"]]
        verb = {"done": "archived", "inbox": "moved to the inbox", "star": "starred", "unstar": "unstarred",
                "label": f"labelled {args.get('label')}", "unlabel": f"took the label {args.get('label')} off",
                "snooze": f"snoozed until {_when(until)}", "unsnooze": "unsnoozed", "read": "marked read",
                "unread": "marked unread"}[mapped]
        what = f"\"{subjects[0]}\"" if len(subjects) == 1 else f"{len(subjects)} threads"
        item = self.store.did(caller.channel or "", name, f"{name} {verb} {what}", got["undo"])
        self._record("mail.agent_action", {"action": action, "threads": tids, "label": args.get("label") or None},
                     instance.gatherer if instance else "", caller.channel)
        self.tell_panels({"kind": "activity", "item": item, "rows": got["rows"], "counts": self.counts()})
        return f"Done: {verb} {what}. The user sees it in the Mail panel and can undo it."

    def undo_agent(self, n: int) -> dict:
        item = self.store.activity_item(n)
        if item is None:
            raise NotFound("no such action")
        if item["undone"]:
            raise Refused("Already undone.")
        u = item["undo"]
        self.act(u["action"], list(u.get("threads") or []), label=str(u.get("label") or ""), until=u.get("until"))
        self.store.undone(n)
        item = self.store.activity_item(n)
        self.tell_panels({"kind": "activity", "item": item})
        return item

    # -- settings

    def _settings(self) -> dict:
        got = self.store.setting("settings", {}) or {}
        out = {**DEFAULTS, **{k: v for k, v in got.items() if k in DEFAULTS}}
        out["ai"] = {**DEFAULTS["ai"], **(got.get("ai") or {})}
        return out

    def set_settings(self, ask: dict) -> dict:
        s = self._settings()
        if "ai" in ask:
            ai = _object(ask["ai"])
            for k, v in ai.items():
                if k not in AI_FEATURES or not isinstance(v, bool):
                    raise Invalid(f"ai: {', '.join(AI_FEATURES)}, each true or false")
            s["ai"] = {**s["ai"], **ai}
        for k in ("summary_in_list", "notify"):
            if k in ask:
                if not isinstance(ask[k], bool):
                    raise Invalid(f"{k}: true or false")
                s[k] = ask[k]
        if "tell_agents" in ask:
            if ask["tell_agents"] not in TELL:
                raise Invalid(f"tell_agents: one of {', '.join(TELL)}")
            s["tell_agents"] = ask["tell_agents"]
        if "undo_seconds" in ask:
            if ask["undo_seconds"] not in UNDO_CHOICES:
                raise Invalid(f"undo_seconds: one of {', '.join(map(str, UNDO_CHOICES))}")
            s["undo_seconds"] = ask["undo_seconds"]
        if "signature" in ask:
            s["signature"] = str(ask["signature"])[:2000]
        if "images" in ask:
            if ask["images"] not in ("ask", "always"):
                raise Invalid("images: ask or always")
            s["images"] = ask["images"]
        if "vips" in ask:
            if not isinstance(ask["vips"], list):
                raise Invalid("vips: a list of addresses")
            vips = []
            for v in ask["vips"]:
                a = str(v).strip().lower()
                if a and not mime.VALID.match(a):
                    raise Invalid(f"Not an email address: {a}")
                if a and a not in vips:
                    vips.append(a)
            s["vips"] = vips
        if "splits" in ask:
            if not isinstance(ask["splits"], list):
                raise Invalid("splits: a list of {name, kind, value}")
            splits = []
            for x in ask["splits"]:
                x = _object(x)
                name, kind, value = (str(x.get(k) or "").strip() for k in ("name", "kind", "value"))
                if not name or not value:
                    raise Invalid("Each split needs a name and what it takes.")
                if kind not in ("sender", "domain", "query"):
                    raise Invalid("A split takes mail by sender, domain or a Gmail search.")
                sid = str(x.get("id") or "") or "s-" + re.sub(r"\W+", "-", name.lower()).strip("-")[:20] + \
                    "-" + uuid.uuid4().hex[:4]
                if sid in SPLIT_IDS:
                    raise Invalid(f"{name}: a split's name of its own, please")
                splits.append({"id": sid, "name": name[:30], "kind": kind, "value": value[:300]})
            s["splits"] = splits
        self.store.set_setting("settings", s)
        if "splits" in ask:
            try:
                with self._sync_lock:
                    if self.provider is not None:
                        self._fill_query_splits()
            except ProviderError:
                pass
        self.tell_panels({"kind": "settings", "settings": s, "splits": self.splits(), "counts": self.counts()})
        return s

    # -- the sample mailbox, for trying the app: a message arriving

    def sample_deliver(self, ask: dict) -> dict:
        if self.kind != "sample" or not hasattr(self.provider, "deliver"):
            raise Refused("Only the sample mailbox takes made-up mail.")
        from galaxia_mail.providers.sample import P
        who = P.get(str(ask.get("from") or "maya"), P["maya"])
        got = self.provider.deliver(who, str(ask.get("subject") or "Quick question"),
                                    str(ask.get("text") or "Do you have a minute today?"),
                                    thread_id=str(ask.get("thread") or ""))
        self.kick()
        return got


    def sample_reset(self) -> None:
        """The sample mailbox made again and everything Mail kept of it forgotten: its browser tests start each from
        the same mailbox."""
        if self.kind != "sample" or not hasattr(self.provider, "reset"):
            raise Refused("Only the sample mailbox is made again.")
        with self._sync_lock:
            with self._lock:
                for t in self._send_timers.values():
                    t.cancel()
                self._send_timers.clear()
                self._queue, self._triaging, self._triage_at = [], {}, 0.0
            self.provider.reset()
            for table in ("threads", "ai", "snoozes", "reminders", "outbox", "drafts", "contacts", "searches",
                          "images_ok", "activity", "asks", "told", "settings"):
                self.store._do(f"DELETE FROM {table}")
            self.labels, self.account = [], {}
        self.sync(full=True)
        self.tell_panels({"kind": "reset"})


# -- helpers

def _labels(t: dict) -> List[str]:
    out: List[str] = []
    for m in shown_messages(t):
        for lb in m.get("labels") or []:
            if lb not in out:
                out.append(lb)
    return out


def _unquoted(text: str) -> str:
    """A message's own words: quoted lines (> ...) and the "On ... wrote:" before them left out."""
    lines = (text or "").splitlines()
    out = []
    for i, ln in enumerate(lines):
        if ln.lstrip().startswith(">"):
            continue
        if re.match(r"^On .{4,200}wrote:\s*$", ln.strip()) and any(x.lstrip().startswith(">") for x in lines[i + 1:i + 3]):
            continue
        if ln.strip() == "---------- Forwarded message ---------":
            out.append(ln)
            continue
        out.append(ln)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def _when(ts) -> str:
    if not ts:
        return ""
    return time.strftime("%a %b %-d %Y, %-I:%M %p", time.localtime(float(ts)))


def _when_from(value) -> Optional[float]:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    try:
        return float(s)
    except ValueError:
        pass
    import datetime
    try:
        d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d.timestamp()


def _days(days) -> str:
    d = float(days or 0)
    if d < 1:
        return f"{max(1, round(d * 24))} hours"
    return f"{d:g} day{'s' if d != 1 else ''}"


def _size(n: int) -> str:
    return f"{n} B" if n < 1024 else f"{n / 1024:.0f} KB" if n < 1048576 else f"{n / 1048576:.1f} MB"


def _cut(head: str, text: str) -> str:
    if len(text) <= AGENT_TEXT:
        return f"{head}\n{text}"
    return f"{head} (its first {AGENT_TEXT:,} of {len(text):,} characters)\n{text[:AGENT_TEXT]}"


def _pdf_text(path: str) -> Optional[str]:
    import shutil
    import subprocess
    tool = shutil.which("pdftotext")
    if tool:
        try:
            out = subprocess.run([tool, "-layout", "-q", path, "-"], capture_output=True, timeout=60).stdout
            return out.decode("utf-8", "replace")
        except (OSError, subprocess.TimeoutExpired):
            pass
    with open(path, "rb") as f:
        data = f.read()
    import zlib
    chunks = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        body = m.group(1)
        try:
            body = zlib.decompress(body)
        except zlib.error:
            pass
        found = re.findall(rb"\(((?:\\.|[^\\)])*)\)\s*Tj", body)
        chunks += [re.sub(rb"\\(.)", rb"\1", x).decode("latin-1") for x in found]
    return "\n".join(chunks) if chunks else None


def _changed(before: dict, after: dict) -> bool:
    def norm(c):
        return (" ".join(str(c.get("text") or mime.html_to_text(c.get("html") or "")).split()),
                tuple(p["address"] for p in mime.addresses(c.get("to"))), str(c.get("subject") or ""))
    return norm(before) != norm(after)


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _int(value, default: int) -> int:
    try:
        return int(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        raise Invalid(f"{value!r}: a number, please") from None


def _object(body) -> dict:
    if not isinstance(body, dict):
        raise Invalid("a JSON object, please")
    return body


def _ids(value) -> List[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        raise Invalid("threads: a list of thread ids")
    return [str(x) for x in value if str(x)]


if __name__ == "__main__":
    galaxia = connect()
    app = setup(galaxia)
    galaxia.run()
    app.stop()
