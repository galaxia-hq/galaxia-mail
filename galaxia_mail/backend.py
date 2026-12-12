"""Mail's backend: a plain program, run as its manifest says (`python -m galaxia_mail.backend`, in the app's folder) --
`setup(galaxia)` registers what it answers on the `galaxia` object (connect()'s, or a test's FakeGalaxia's), then
`galaxia.run()` serves it: the user's Gmail in a panel, used in the style of Superhuman, with AI done by the app's own
agent, and tools for any agent attached to it.

Where the mail is: accounts, any number, each a mailbox with a provider of its own (providers/): `google` (Gmail's REST
API, each account signed in with the same OAuth client of the user's own: providers/google.py) or `sample` (made-up
mailboxes: GALAXIA_MAIL_PROVIDER=sample). Each account syncs, reconnects and says its state on its own; one account
expiring or offline never stops the others. One cache (store.py: mail.db in the app's data folder) keeps each thread
with its account. The accounts serve every gatherer; each gatherer has one instance -- its panel -- and the agents
attached to it. (Mail from before accounts -- one mailbox -- becomes the first account on its first start.)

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
    the app's agent   its own, made with the instance (1.17's [[agents]], named "Mail": taken as Mail's the first time
                      it is asked, and kept; renamed, an instance's one attached agent), else -- an instance
                      opened before, with none -- started on demand
                      (agents.start, named "Mail", its first message given its kind and fields as agents.send gives
                      each later one); kept in the setting "agent", and one kept that is gone (attached to no instance:
                      discarded) never sent to. Sent "(Mail · ...)" messages: a draft to write in the user's voice
                      (mail_write); a question about the inbox (mail_answer) -- what the user asks of it
    jobs              Mail's own work, each on a new agent of its own that closes once its turn is over (Galaxia's
                      apps protocol 1.19: here.agents.job), so it never waits behind the user's conversation with
                      Mail's agent nor fills its context: a batch of new threads to sort (mail_triage: split, marks,
                      a one-line summary, suggested replies), at most every TRIAGE_EVERY seconds, one at a time --
                      its threads left unsorted when it ends asked again at once; a follow-up to draft (mail_draft).
                      A job's agent is the instance's own too: Mail's agent is found and kept before one starts, and
                      a job's never taken for it (the setting "job_agents"). A Galaxia that serves no agents.close
                      (before 1.19): sent to Mail's agent, as before

Mail never sends on an agent's behalf: only the user's Send in the panel sends.

Its panel's requests, each a route (the panel's galaxia.request): GET state, list, thread, contact, contacts,
attachment, searches, setup; POST act, view, send, unsend, upload, draft/save, draft/delete, draft/settle, ai/write,
ai/ask, settings, images, connect (an account added, or signed in again), disconnect (every account), account/remove,
account/update, account/default, notified, undo_agent, scheduled/cancel, label/create, sync, sample/deliver,
sample/offline and sample/reset (the sample provider only); google/use_found (a client file found in the downloads, kept, then
signed in with), google/auto, google/auto/cancel, google/auto/answer, google/auto/dismiss ("Set it up for me": the
app's agent making the client in the Browser). What the panels are told: {kind: status | threads | new | draft | held |
sent | written | answer | activity | settings | triaging | counts | labels | accounts}."""

import json
import os
import re
import threading
import time
import uuid
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from galaxia_app import Busy, Caller, GalaxiaError, Here, Instance, Invalid, NotFound, Refused, Response, ToolResult, \
    connect

from galaxia_mail import invites, mime
from galaxia_mail.clean import clean
from galaxia_mail.google_home import AutoSetup, ClientError, Shared, shown_id
from galaxia_mail.providers import AuthExpired, HistoryGone, Offline, ProviderError, chosen
from galaxia_mail.providers.base import NotFoundError
from galaxia_mail.store import Store, shown_messages
from galaxia_mail.quoting import QUOTED, automated, for_agent, quoted

STREAM = "Mail"
AGENT_NAME = "Mail"
AGENT_ENV = "GALAXIA_MAIL_AGENT"          # "off": the app's own agent never started, the AI off; "hold": its messages
                                          # kept, not sent (its tests answer them with its tools)
CREDENTIALS = "credentials.json"           # what Mail kept itself before the shared sign-in (google_home.py):
MOVED = "credentials.moved.json"           # moved into <home>/google on the first start, kept here under this name
SHARED_EVERY = 2.0                         # seconds between looks at the shared folder (another app's sign-in)
FOUND_EVERY = 5.0                          # ... and, with no client yet, at the downloads (a client file)
APP_NAMES = {"mail": "Mail", "calendar": "Calendar"}
VIEW_SETTLE = 2.0
SYNC_EVERY = 30.0
RETRY_EVERY = 60.0             # seconds: an account offline, signed out or failing is tried again at most this often
ACCOUNT_COLORS = ("#1a73e8", "#e8710a", "#188038", "#9334e6", "#d93025", "#b06000", "#12839a", "#c5221f")
TICK = 5.0
TRIAGE_FIRST = 8.0
TRIAGE_EVERY = 180.0
TRIAGE_MOST = 25
TRIAGE_STALE = 900.0
TRIAGE_CHARS = 900             # characters of each of a thread's last 3 messages sent to be sorted (mail from people)
TRIAGE_BULK = 300              # ... of the newest only, for automated mail
VOICE_MOST, VOICE_CHARS = 3, (40, 900)   # the user's own messages shown as how they write: how many, how long
WRITE_CHARS = 1500             # characters of each message quoted to Write with AI and a follow-up
SEND_RETRY, SEND_TRIES = 60.0, 30
JOB_TIMEOUT = 900.0            # seconds a job may run (triage, a follow-up) before it's closed all the same
JOB_NAMES = {"triage": "Mail · sorting", "followup": "Mail · follow-up"}     # each job's agent, as the list shows it
JOBS_KEPT = 200                # the job agents remembered (the setting "job_agents"): never taken for Mail's own
try:                           # (a galaxia_app of before Galaxia's apps protocol 1.19 has no agents.job)
    from galaxia_app.parts import HereAgentsOwn as _Agents
    SDK_JOBS = hasattr(_Agents, "job")
except ImportError:            # pragma: no cover
    SDK_JOBS = False
FIRST_FILL = 100
# The numbers Mail shows are the mailbox's, not the cache's: Gmail's own per label (labels.get: threads, unread) for
# the inbox, the folders and each label of the user's, asked again for the labels a sync saw change (all of them every
# COUNTS_EVERY); and for the splits, a census of the whole inbox -- every thread's id from Gmail's lists of ids alone
# (threads.list, CENSUS_PAGE ids a call: the inbox, its unread, its categories, the user's own splits), never a
# message -- made when the inbox's tally stops adding up to Gmail's numbers (first, then at most every CENSUS_EVERY).
# A list scrolled past what's kept fetches the census's next threads, PAST_MOST at most per ask.
COUNTED = (("inbox", "INBOX"), ("starred", "STARRED"), ("sent", "SENT"), ("drafts", "DRAFT"), ("spam", "SPAM"),
           ("trash", "TRASH"))
COUNTS_EVERY = 1800.0
CENSUS_EVERY = 600.0
CENSUS_PAGE = 500
CENSUS_PAGES = 200            # (100,000 threads a list at most)
PAST_MOST = 100
PAST_WORKERS = 6
EVERY_KEPT = 1_000_000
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
            "undo_seconds": 10, "signature": "", "vips": [], "images": "ask", "splits": [], "notify": True,
            "sort_older": "off"}
# ("sort_older": "Also sort older mail". The AI sorts new mail: mail newer than when it started on an account. This
#  sorts the inbox of a period before that too, in the background, after new mail: OLDER.)
OLDER = {"off": 0, "week": 7, "2weeks": 14, "month": 30, "all": -1}   # its periods, in days (-1: the whole inbox)
OLDER_PAGE = 500               # thread ids listed per call, a period's inbox listed a page each tick
OLDER_AHEAD = 50               # the older threads to sort kept fetched ahead of the batches ...
OLDER_FETCH = 5                # ... at most this many fetched each tick
# ("signature": the default account's, as a setting; each account has its own: account/update)


def setup(galaxia, provider=None) -> "Mail":
    """Mail's handlers, registered on `galaxia` -> what it keeps (Mail), for its program to stop and a test to look
    into. `provider`: a test's own mailbox, or a list of them (one account each, in order) -- else the accounts kept,
    on the environment's provider (providers.chosen)."""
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

    @galaxia.tools.handle("setup")
    def setup_tool(here, args, caller):
        return app.tool(lambda: app.setup_tool(args))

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
                             most=max(1, min(_int(q.get("most"), 100), 20000)),
                             account=str(q.get("account") or "") or None, past=bool(q.get("past")))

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

    @galaxia.requests.post("invite/preview")
    def preview_route(here, body):
        b = _object(body)
        return app.calendar_invite(str(b.get("message") or ""), str(b.get("eid") or ""), str(b.get("choice") or ""))

    @galaxia.requests.post("invite/respond")
    def respond_route(here, body):
        b = _object(body)
        return app.calendar_invite(str(b.get("message") or ""), str(b.get("eid") or ""), str(b.get("choice") or ""),
                                   reviewed_etag=str(b.get("etag") or ""))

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
        return app.save_draft(_object(b.get("compose")), str(b.get("draft_id") or ""),
                              str(b.get("draft_account") or ""))

    @galaxia.requests.post("draft/delete")
    def draft_delete(here, body):
        b = _object(body)
        app.delete_draft(str(b.get("draft_id") or ""), str(b.get("account") or ""))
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

    @galaxia.requests.post("google/use_found")
    def use_found(here, body):
        b = _object(body)
        return app.use_found(str(b.get("name") or ""), str(b.get("where") or ""))

    @galaxia.requests.post("google/auto")
    def auto_start(here, body):
        return {"setup": app.auto_start(here)}

    @galaxia.requests.post("google/auto/cancel")
    def auto_cancel(here, body):
        app.need_auto().cancel()
        return {"setup": app.setup()}

    @galaxia.requests.post("google/auto/answer")
    def auto_answer(here, body):
        return {"setup": app.auto_answer(_object(body).get("addresses"))}

    @galaxia.requests.post("google/auto/dismiss")
    def auto_dismiss(here, body):
        app.need_auto().dismiss()
        return {"setup": app.setup()}

    @galaxia.requests.post("account/remove")
    def account_remove(here, body):
        return {"setup": app.remove_account(str(_object(body).get("account") or ""))}

    @galaxia.requests.post("account/update")
    def account_update(here, body):
        b = _object(body)
        return {"setup": app.update_account(str(b.get("account") or ""), b)}

    @galaxia.requests.post("account/default")
    def account_default(here, body):
        return {"setup": app.set_default(str(_object(body).get("account") or ""))}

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
        b = _object(body)
        return {"label": app.create_label(str(b.get("name") or ""), str(b.get("account") or "") or None)}

    @galaxia.requests.post("sync")
    def sync_now(here, body):
        app.kick()
        return {"ok": True}

    @galaxia.requests.post("sample/deliver")
    def sample_deliver(here, body):
        return app.sample_deliver(_object(body))

    @galaxia.requests.post("sample/offline")
    def sample_offline(here, body):
        app.sample_offline(_object(body))
        return {"ok": True}

    @galaxia.requests.post("sample/reset")
    def sample_reset(here, body):
        app.sample_reset()
        return {"ok": True}

    app.start()
    return app


class Account:
    """One mailbox the user signed in to (or a sample one): its provider and its state. What Mail keeps of it -- its
    address, the name and colour the user gives it, its signature -- is in the settings ("accounts"); its threads are
    kept with its key."""

    def __init__(self, key: str, provider=None):
        self.key = key
        self.provider = provider
        self.status = "connecting" if provider is not None else "expired"   # connecting | connected | expired |
        self.error = ""                                                      # offline | error
        self.last_sync = 0.0
        self.last_try = 0.0
        self.labels: List[dict] = []
        self.send_as: List[dict] = []
        self.drafts_cache: Optional[Tuple[float, List[dict]]] = None
        self.rt = ""                     # (Google) the shared refresh token its provider was opened with, and its
        self.cid = ""                    # client's id: either changed (another app signed in again), opened again
        self.label_counts: Dict[str, Dict[str, int]] = {}     # Gmail's numbers: {label id: {total, unread, messages}}
        self.counts_at = 0.0                                   # when every label's were last asked
        self.dirty: set = set()                                # labels Mail changed since the last sync


class Mail:
    """What the backend keeps (module doc): the accounts and their providers, the cache, what each panel has open, the
    AI's work in flight -- and the `galaxia` object, to reach its instances unasked."""

    def __init__(self, galaxia, provider=None):
        self.galaxia = galaxia
        self.folder = galaxia.data.folder()
        self.store = Store(os.path.join(self.folder, "mail.db"))
        given = list(provider) if isinstance(provider, (list, tuple)) else [provider] if provider is not None else []
        self._given = given
        self.kind = given[0].name if given else chosen()
        self.accounts: Dict[str, Account] = {}
        self.sign_error = ""
        self._lock = threading.RLock()
        self._sync_lock = threading.RLock()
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
        self._triage_tries: Dict[str, int] = {}           # how often each was asked (an unanswered batch: once more)
        self._triage_upto: Dict[str, str] = {}            # each thread asked: the newest message the agent was shown
        self._older_began = False                         # (sort_older looked at since this start)
        self._older_left = 0                              # older threads still to sort (sort_older), as last counted
        self._triage_at = 0.0
        self._started_at = time.time()
        self._outbox: List[list] = []                     # messages to the agent its terminal couldn't take
        self._outbox_timer: Optional[threading.Timer] = None
        self._threads: List[threading.Thread] = []
        self.agent_error = ""
        self.held_asks: List[dict] = []
        self.jobs: Optional[bool] = None                  # its own work as jobs (None: where Galaxia serves them)
        self._jobs_running: Dict[str, threading.Thread] = {}     # each job running, by its key ("triage", ...)
        self.shared: Optional[Shared] = None              # (Google) the sign-in shared with the other apps
        self.auto: Optional[AutoSetup] = None             # ... "Set it up for me"
        self.offers: List[str] = []                       # ... accounts another app signed in, lacking Mail's scopes
        self._shared_sig: tuple = ()
        self._legacy_at = 0.0
        self._found: Optional[dict] = None
        self._found_at = 0.0
        self._setup_here: Optional[Here] = None
        self.triage_every = TRIAGE_EVERY
        self.triage_first = TRIAGE_FIRST
        self.sync_every = SYNC_EVERY
        self._recounted = False                           # (a sync's: Gmail's numbers changed)

    # -- running

    def start(self) -> None:
        self._migrate()
        metas = self._metas()
        if self._given:                                   # (a test's own mailboxes: one account each, in order)
            for i, p in enumerate(self._given):
                if i >= len(metas):
                    metas.append(self._new_meta(metas, box=getattr(p, "box", "")))
                self.accounts[metas[i]["key"]] = Account(metas[i]["key"], p)
            self._save_metas(metas)
        elif self.kind == "sample":
            from galaxia_mail.providers.sample import Sample
            if not metas and not self.store.setting("accounts_made"):
                metas = self._sample_metas()
                self._save_metas(metas)
            for meta in metas:
                self.accounts[meta["key"]] = Account(meta["key"], Sample(self.folder, box=meta.get("box") or "work"))
        else:
            for meta in metas:
                a = Account(meta["key"])
                a.error = "Signed out: sign in again."
                self.accounts[meta["key"]] = a
            self._open_shared()
        self.store.set_setting("accounts_made", True)
        if self.accounts and self.store.setting("default_account") not in self.accounts:
            self.store.set_setting("default_account", next(iter(self.accounts)))
        for a in self.accounts.values():
            a.labels = self.store.setting(f"labels:{a.key}", []) or []
            a.send_as = self.store.setting(f"send_as:{a.key}", []) or []
            kept_counts = self.store.setting(f"label_counts:{a.key}", {}) or {}
            a.label_counts, a.counts_at = dict(kept_counts.get("labels") or {}), float(kept_counts.get("at") or 0)
        loops = [(self._sync_loop, "mail-sync"), (self._tick_loop, "mail-tick")]
        if self.shared is not None:
            loops.append((self._shared_loop, "mail-shared"))
        for target, name in loops:
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self._threads.append(t)

    def _migrate(self) -> None:
        """Mail from before accounts -- one mailbox: its cache, its settings and its sign-in -- made the first
        account's."""
        if self.store.setting("accounts") is not None:
            return
        old = self.store.setting("account", {}) or {}
        kept = self._kept() or {}
        had = bool(old.get("address") or self.store.setting("cursor") or self.store.all_ids("") or
                   kept.get("refresh_token"))
        if kept.get("refresh_token") or (kept.get("client") and "accounts" not in kept):
            tok = {k: kept.pop(k) for k in ("refresh_token", "token", "expiry", "scopes") if k in kept}
            kept["accounts"] = {"a1": tok} if tok.get("refresh_token") else {}
            self._keep(kept)
        if not had:
            return
        settings = self.store.setting("settings", {}) or {}
        meta = {"key": "a1", "address": (old.get("address") or "").lower(), "name": old.get("name") or "",
                "label": "", "color": ACCOUNT_COLORS[0], "signature": str(settings.get("signature") or ""),
                "box": "work" if self.kind == "sample" else ""}
        if self.kind == "sample":                         # (the sample made again, in boxes: its old cache dropped)
            self.store.drop_account("")
            meta["address"] = ""
        else:
            self.store.give_account("a1")
            for k in ("cursor", "labels", "labels_at"):
                v = self.store.setting(k)
                if v is not None:
                    self.store.set_setting(f"{k}:a1", v)
        for k in ("cursor", "labels", "labels_at", "account"):
            self.store._do("DELETE FROM settings WHERE k = ?", (k,))
        metas = [meta]
        if self.kind == "sample":
            metas = self._sample_metas()
        self._save_metas(metas)
        self.store.set_setting("default_account", "a1")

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
        for a in list(self.accounts.values()):
            if a.provider is not None:
                a.provider.close()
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
                self.sync(due_only=True)
            except Exception:                    # (never the loop's end)
                pass
            wait = self.sync_every

    def _tick_loop(self) -> None:
        while not self._stop.wait(TICK):
            try:
                self.tick()
            except Exception:
                pass

    # -- the accounts

    def _metas(self) -> List[dict]:
        return [dict(x) for x in (self.store.setting("accounts") or []) if isinstance(x, dict) and x.get("key")]

    def _save_metas(self, metas: List[dict]) -> None:
        self.store.set_setting("accounts", metas)

    def meta(self, key: str) -> dict:
        return next((x for x in self._metas() if x["key"] == key), {"key": key, "address": "", "name": "",
                                                                     "label": "", "color": ACCOUNT_COLORS[0],
                                                                     "signature": ""})

    def _update_meta(self, key: str, **fields) -> dict:
        with self._lock:
            metas = self._metas()
            for x in metas:
                if x["key"] == key:
                    x.update(fields)
            self._save_metas(metas)
        return self.meta(key)

    def _new_meta(self, metas: List[dict], address: str = "", name: str = "", box: str = "") -> dict:
        used = {x.get("color") for x in metas}
        n = max([int(x["key"][1:]) for x in metas if re.fullmatch(r"a\d+", x["key"])] + [0]) + 1
        color = next((c for c in ACCOUNT_COLORS if c not in used), ACCOUNT_COLORS[(n - 1) % len(ACCOUNT_COLORS)])
        label = ""
        if box:
            from galaxia_mail.providers.sample import BOXES
            label = BOXES.get(box, {}).get("label", "")
        return {"key": f"a{n}", "address": address.lower(), "name": name, "label": label, "color": color,
                "signature": "", "box": box}

    def _sample_metas(self) -> List[dict]:
        from galaxia_mail.providers.sample import BOXES
        metas: List[dict] = []
        for box in ("work", "personal"):
            meta = self._new_meta(metas, BOXES[box]["me"]["address"], BOXES[box]["me"]["name"], box)
            metas.append(meta)
        return metas

    def default_key(self) -> str:
        d = self.store.setting("default_account", "") or ""
        return d if d in self.accounts else next(iter(self.accounts), "")

    def shown_name(self, key: str) -> str:
        """An account as the user names it: the name they gave it, else its address."""
        meta = self.meta(key)
        return meta.get("label") or meta.get("address") or "an account"

    def many(self) -> bool:
        return len(self.accounts) > 1

    def find_account(self, ref) -> Account:
        """An account by its key, its address (or one it sends from), or the name the user gave it."""
        ref = str(ref or "").strip().lower()
        if not self.accounts:
            raise Invalid("Mail isn't connected yet: ask the user to sign in to Google in the Mail panel.")
        if not ref:
            return self.accounts[self.default_key()]
        for key, a in self.accounts.items():
            meta = self.meta(key)
            names = {key.lower(), (meta.get("address") or "").lower(), (meta.get("label") or "").lower()}
            names |= {x["address"].lower() for x in a.send_as}
            if ref in names - {""}:
                return a
        raise Invalid(f"No account {ref!r}: the user's accounts are " +
                      ", ".join(self.meta(k).get("address") or k for k in self.accounts) + ".")

    def _scope(self, account) -> Optional[List[str]]:
        """The accounts a list or a tool covers: one (by key, address or name), or None for every account."""
        if account in (None, "", "all"):
            return None
        return [self.find_account(account).key]

    def acct_of(self, tid: str) -> Optional[Account]:
        key = self.store.account_of(tid)
        if key is None:
            m = self.store.message(tid)
            key = self.store.account_of(m["thread_id"]) if m else None
        return self.accounts.get(key or "")

    def _connected(self, keys: Optional[List[str]] = None) -> List[Account]:
        return [a for k, a in self.accounts.items() if a.provider is not None and (keys is None or k in keys)]

    def _mine(self) -> set:
        """Every address the user has here: each account's, and each it sends from."""
        out = set()
        for key, a in self.accounts.items():
            addr = (self.meta(key).get("address") or "").lower()
            if addr:
                out.add(addr)
            out |= {x["address"].lower() for x in a.send_as}
        return out

    # (what one account says, for code and tests from before accounts: the default account's)
    @property
    def status(self) -> str:
        sts = [a.status for a in self.accounts.values()]
        if not sts:
            return "off"
        if len(set(sts)) == 1:
            return sts[0]
        return "connected" if "connected" in sts else sts[0]

    @property
    def error(self) -> str:
        a = self.accounts.get(self.default_key())
        return self.sign_error or (a.error if a else "")

    @property
    def account(self) -> Dict[str, str]:
        meta = self.meta(self.default_key()) if self.accounts else {}
        return {"address": meta.get("address", ""), "name": meta.get("name", "")} if meta.get("address") else {}

    @property
    def provider(self):
        a = self.accounts.get(self.default_key())
        return a.provider if a else None

    @property
    def labels(self) -> List[dict]:
        a = self.accounts.get(self.default_key())
        return a.labels if a else []

    @property
    def last_sync(self) -> float:
        return max([a.last_sync for a in self.accounts.values()] + [0.0])

    # -- the connection

    def _kept(self) -> Optional[dict]:
        try:
            with open(os.path.join(self.folder, CREDENTIALS)) as f:
                got = json.load(f)
            return got if isinstance(got, dict) else None
        except (OSError, ValueError):
            return None

    def _keep(self, kept: dict) -> None:
        """credentials.json written whole or not at all: to a file of its own, then put in its place, so neither a
        reader (another thread, the next start) nor a crash mid-write ever finds it empty, which would sign every
        account out. Readable by the user only."""
        path = os.path.join(self.folder, CREDENTIALS)
        tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(kept, f)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise

    def _open_google(self, a: Account, client: dict, tok: dict) -> None:
        from galaxia_mail.providers import google
        if not google.available():
            a.status, a.error = "error", ("Google's sign-in libraries (google-auth, google-auth-oauthlib) aren't "
                                          "installed for Mail.")
            return

        def refreshed(new: dict) -> None:            # (access tokens stay in memory; a new refresh token is shared)
            rt = new.get("refresh_token") or ""
            address = (self.meta(a.key).get("address") or "").lower()
            if rt and rt != a.rt and self.shared is not None and address:
                a.rt = rt
                self.shared.token_changed(address, rt)
        a.provider = google.Gmail({"client": client, **tok, "scopes": list(google.SCOPES)}, on_refresh=refreshed)
        a.status, a.error = "connecting", ""

    def _set_status(self, a: Account, status: str, error: str = "") -> None:
        changed = (status, error) != (a.status, a.error)
        was = a.status
        a.status, a.error = status, error
        if changed:
            self.tell_panels({"kind": "status", "setup": self.setup()})
        if self.kind == "google" and status != was:
            if status == "expired" and was in ("connected", "connecting", "offline"):
                self._lapsed(a)
            elif status == "connected":
                for here in self.instances():
                    try:
                        here.notices.clear(f"signin:{a.key}")
                    except GalaxiaError:
                        pass

    def _lapsed(self, a: Account) -> None:
        """An account's sign-in lapsed (revoked, or expired): the user told once, the notification opening its
        "Sign in again"."""
        address = self.meta(a.key).get("address") or "an account"
        self._notice("Mail: sign in again", f"The Google sign-in for {address} expired or was turned off. Sign in "
                     "again to keep its mail in sync.", f"signin:{a.key}", {"signin": a.key})

    def _acct_state(self, a: Account) -> dict:
        meta = self.meta(a.key)
        own = [lb for lb in a.labels if lb.get("type") == "user"]
        send_as = a.send_as or ([{"address": meta.get("address", ""), "name": meta.get("name", ""), "primary": True,
                                  "default": True, "signature": ""}] if meta.get("address") else [])
        others = []
        if self.shared is not None and meta.get("address"):
            others = [APP_NAMES.get(x, x.capitalize()) for x in self.shared.others(self.shared.account(meta["address"]))]
        return {"key": a.key, "address": meta.get("address", ""), "name": meta.get("name", ""),
                "label": meta.get("label", ""), "shown": self.shown_name(a.key), "color": meta.get("color", ""),
                "signature": meta.get("signature", ""), "status": a.status, "error": a.error,
                "last_sync": a.last_sync, "labels": own, "send_as": send_as, "default": a.key == self.default_key(),
                "others": others}

    def setup(self) -> dict:
        client = self.shared.client() if self.shared is not None else None
        google_ready = True
        if self.kind == "google":
            from galaxia_mail.providers import google
            google_ready = google.available()
        more = []
        if self.kind == "sample":
            from galaxia_mail.providers.sample import BOXES
            have = {self.meta(k).get("box") for k in self.accounts}
            more = [b for b in BOXES if b not in have]
        return {"status": self.status, "error": self.error, "account": self.account, "provider": self.kind,
                "last_sync": self.last_sync, "signing_in": self._signing is not None and not self._signing.finished,
                "client": shown_id(client), "google_ready": google_ready,
                "ai_error": self.agent_error, "accounts": [self._acct_state(a) for a in self.accounts.values()],
                "default": self.default_key(), "sign_error": self.sign_error, "sample_more": more,
                "google": self._google_state(client)}

    # -- the sign-in Mail shares with the other apps (google_home.py)

    def _home(self) -> str:
        try:
            return self.galaxia.data.home()
        except GalaxiaError:                              # (<home>/apps/mail/data: the home three folders up)
            return os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(self.folder))))

    def _open_shared(self) -> None:
        """The shared folder opened: Mail's scopes registered for every sign-in to ask, what Mail kept itself before
        moved in, and the accounts kept there taken up."""
        from galaxia_mail.providers import google
        self.shared = Shared(self._home(), "mail", google.SCOPES)
        self.shared.register()
        self.auto = AutoSetup(self.shared, "Mail", "mail_setup", self._setup_ask, self._setup_stop,
                              lambda: self.tell_panels({"kind": "status", "setup": self.setup()}))
        self._take_legacy()
        self.take_shared()

    def _take_legacy(self) -> None:
        """Mail's own credentials.json (from before the sign-in was shared) moved into the shared folder: its client,
        and each account's sign-in by the account's address; then kept as credentials.moved.json. An account whose
        address isn't known yet (Gmail unreachable) stays, tried again later."""
        self._legacy_at = time.time()
        kept = self._kept()
        if kept is None or self.shared is None:
            return
        if not kept.get("client"):
            os.replace(os.path.join(self.folder, CREDENTIALS), os.path.join(self.folder, MOVED))
            return
        tokens, still = {}, {}
        for key, tok in (kept.get("accounts") or {}).items():
            if not (tok or {}).get("refresh_token"):
                continue
            address = (self.meta(key).get("address") or "").lower()
            if not address:
                address = self._address_of(kept["client"], tok)
                if address:
                    self._update_meta(key, address=address)
            if address:
                tokens[address] = tok
            else:
                still[key] = tok
        self.shared.take_over(kept["client"], tokens)
        if still:
            self._keep({**kept, "accounts": still})
        else:
            os.replace(os.path.join(self.folder, CREDENTIALS), os.path.join(self.folder, MOVED))
            os.chmod(os.path.join(self.folder, MOVED), 0o600)

    def _address_of(self, client: dict, tok: dict) -> str:
        from galaxia_mail.providers import google
        try:
            p = google.Gmail({"client": client, **tok, "scopes": list(google.SCOPES)})
            try:
                return (p.account().get("address") or "").lower()
            finally:
                p.close()
        except Exception:                             # (offline, signed out: tried again later)
            return ""

    def take_shared(self) -> None:
        """The shared folder read again: each account kept there that Mail uses, or may use (its scopes granted,
        the user didn't remove it from Mail) opened -- again if its token changed; one lacking Mail's scopes offered
        ("Connect"); one gone signed out here."""
        if self.shared is None:
            return
        changed = False
        with self._lock:
            files = {f["address"].lower(): f for f in self.shared.accounts()}
            metas = self._metas()
            by_address = {(x.get("address") or "").lower(): x for x in metas if x.get("address")}
            offers = []
            for address, f in files.items():
                if self.shared.left(f) and not self.shared.uses(f):
                    continue                                  # (the user removed it from Mail)
                if not self.shared.covers(f):
                    offers.append(address)                    # (signed in before Mail asked for its scopes)
                    continue
                meta = by_address.get(address)
                if meta is None:
                    meta = self._new_meta(metas, address)
                    metas.append(meta)
                    by_address[address] = meta
                    self._save_metas(metas)
                    changed = True
                if not self.shared.uses(f):
                    f = self.shared.join(address) or f
                a = self.accounts.get(meta["key"])
                if a is None:
                    a = self.accounts[meta["key"]] = Account(meta["key"])
                    changed = True
                if a.provider is None or a.rt != f["refresh_token"] or a.cid != (f.get("client_id") or ""):
                    self._open(a, f)
                    changed = True
            for key, a in list(self.accounts.items()):
                address = (self.meta(key).get("address") or "").lower()
                f = files.get(address)
                if address and (f is None or not self.shared.covers(f)) and a.provider is not None:
                    a.provider.close()
                    a.provider, a.rt, a.cid = None, "", ""
                    self._set_status(a, "expired", "Signed out: sign in again." if f is None else
                                     "Mail's access isn't granted any more: sign in again.")
                    changed = True
            if self.accounts and self.store.setting("default_account") not in self.accounts:
                self.store.set_setting("default_account", next(iter(self.accounts)))
            if offers != self.offers:
                self.offers = offers
                changed = True
        if changed:
            self.tell_panels({"kind": "status", "setup": self.setup()})
            self.kick()

    def _open(self, a: Account, f: dict) -> None:
        """Account `a` opened with its shared sign-in: Mail's own access tokens, refreshed from its refresh token."""
        client = self.shared.client_of(f)
        if a.provider is not None:
            a.provider.close()
            a.provider = None
        if client is None:
            a.rt = a.cid = ""
            self._set_status(a, "expired", "Its Google client is gone: sign in again.")
            return
        a.rt, a.cid = f["refresh_token"], f.get("client_id") or ""
        self._open_google(a, client, {"refresh_token": f["refresh_token"], "token": None, "expiry": None})

    def _shared_loop(self) -> None:
        while not self._stop.wait(SHARED_EVERY):
            try:
                self.look_shared()
            except Exception:                    # (never the loop's end)
                pass

    def look_shared(self) -> None:
        """One look (the loop's, every SHARED_EVERY seconds): the shared folder changed (another app signed in,
        removed an account, a new token); "Set it up for me"'s download; with no client yet, the downloads; what
        Mail kept itself before, while some of it couldn't move yet."""
        sig = self.shared.signature()
        if sig != self._shared_sig:
            self._shared_sig = sig
            self.take_shared()
            self.tell_panels({"kind": "status", "setup": self.setup()})
        if self.auto is not None and self.auto.running():
            self.auto.poll()
        now = time.time()
        if not self.accounts and now - self._found_at >= FOUND_EVERY and self.shared.client() is None:
            self._found_at = now
            found = self.shared.found()
            if found != self._found:
                self._found = found
                self.tell_panels({"kind": "status", "setup": self.setup()})
        if now - self._legacy_at >= RETRY_EVERY and os.path.exists(os.path.join(self.folder, CREDENTIALS)):
            self._take_legacy()

    def _google_state(self, client: Optional[dict]) -> Optional[dict]:
        """What the setup screen shows (never a secret): the client kept (its id's start), a client file found in the
        downloads, accounts to connect, "Set it up for me"'s progress."""
        if self.shared is None:
            return None
        found = None
        if client is None and not self.accounts:
            found = self._found = self.shared.found()
        return {"client": shown_id(client), "found": found, "offers": list(self.offers),
                "auto": self.auto.public() if self.auto else None}

    def sign_in(self, ask: dict) -> dict:
        """An account added -- or signed in again, or connected (`address`: Google offers it first) -- with the
        shared OAuth client (or one pasted, kept as the shared client): the consent page's URL, for the panel to open
        in a browser tab; the backend's loopback listener takes Google's answer. It asks for every app's scopes, so
        one consent connects the account in each. On the sample: the next made-up account, at once."""
        if self.kind == "sample":
            return self._sample_add()
        from galaxia_mail.providers import google
        if not google.available():
            raise Refused("Google's sign-in libraries (google-auth, google-auth-oauthlib) aren't installed for Mail. "
                          "Reinstall the app.")
        text = str(ask.get("client_json") or "").strip()
        if text:
            try:
                client = self.shared.set_client(google.client_config(text))
            except (ValueError, ClientError) as exc:
                raise Invalid(str(exc)) from None
        else:
            client = self.shared.client()
            if client is None:
                raise Invalid("Set up a Google client first: \"Set it up for me\", or paste one.")
        return self._start_sign_in(client, str(ask.get("address") or "").strip().lower())

    def _start_sign_in(self, client: dict, address: str = "") -> dict:
        from galaxia_mail.providers import google
        if self._signing is not None:
            self._signing.stop()
        self.sign_error = ""

        def done(new: Optional[dict], error: str) -> None:
            if new is None:
                self.sign_error = error
                self.tell_panels({"kind": "status", "setup": self.setup()})
                return
            try:
                info = google.Gmail({"client": client, **new, "scopes": list(google.SCOPES)}).account()
            except ProviderError as exc:
                self.sign_error = f"Signed in, but Gmail couldn't be read: {exc}"
                self.tell_panels({"kind": "status", "setup": self.setup()})
                return
            self._signed_in(client, new, info)

        self._signing = google.SignIn(client, done, scopes=self.shared.ask_scopes(address), hint=address)
        self.tell_panels({"kind": "status", "setup": self.setup()})
        return {"auth_url": self._signing.url, "url": self._signing.url, "setup": self.setup()}

    def _signed_in(self, client: dict, new: dict, info: dict) -> None:
        """A sign-in kept for its address, in the shared folder (every app that may use it takes it up): a new
        account, or one Mail has signed in again."""
        from galaxia_mail.providers import google
        address = (info.get("address") or "").lower()
        f = self.shared.save(address, new["refresh_token"], new.get("scopes") or google.SCOPES, client)
        with self._lock:
            metas = self._metas()
            meta = next((x for x in metas if x.get("address") == address), None)
            if meta is None:
                meta = self._new_meta(metas, address, info.get("name") or "")
                metas.append(meta)
                self._save_metas(metas)
            a = self.accounts.get(meta["key"]) or Account(meta["key"])
            self.accounts[meta["key"]] = a
            self._open(a, f)
            if not self.store.setting("default_account"):
                self.store.set_setting("default_account", meta["key"])
            self.offers = [x for x in self.offers if x != address]
            self._shared_sig = self.shared.signature()
        self.sign_error = ""
        self.tell_panels({"kind": "status", "setup": self.setup()})
        self.kick()

    def use_found(self, name: str, where: str) -> dict:
        """The client file the setup screen offered, kept as the shared client (the Browser's copy deleted), then
        signed in with."""
        if self.shared is None:
            raise Refused("This Mail runs on the sample mailbox.")
        try:
            client = self.shared.take_found(name, where)
        except (ClientError, OSError) as exc:
            raise Invalid(str(exc)) from None
        self._found = None
        return self._start_sign_in(client)

    # -- "Set it up for me": Mail's agent makes the client in the Browser

    def need_auto(self) -> AutoSetup:
        if self.auto is None:
            raise Refused("This Mail runs on the sample mailbox.")
        return self.auto

    def auto_start(self, here: Optional[Here]) -> dict:
        self._setup_here = here
        self.need_auto().start()
        return self.setup()

    def auto_answer(self, addresses) -> dict:
        if isinstance(addresses, str):
            addresses = re.split(r"[\s,;]+", addresses)
        got = [str(x).strip().lower() for x in addresses or [] if str(x).strip()]
        if not got or not all(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", x) for x in got):
            raise Invalid("Your Google addresses, such as you@gmail.com.")
        try:
            self.need_auto().answer(got)
        except ValueError as exc:
            raise Invalid(str(exc)) from None
        return self.setup()

    def setup_tool(self, args: dict) -> str:
        if self.auto is None:
            return "This Mail runs on the sample mailbox: there's nothing to set up."
        return self.auto.report(args)

    def _setup_ask(self, text: str, said: dict) -> bool:
        return self._tell_agent(text, said, instance=self._setup_here)

    def _setup_stop(self) -> None:
        got = self._agent()
        if got is not None:
            try:
                got[0].agents.interrupt(got[1])
            except GalaxiaError:
                pass

    def _sample_add(self) -> dict:
        from galaxia_mail.providers.sample import BOXES, Sample
        with self._lock:
            metas = self._metas()
            have = {x.get("box") for x in metas}
            box = next((b for b in BOXES if b not in have), None)
            if box is None:
                raise Refused("Every sample account is here already.")
            meta = self._new_meta(metas, BOXES[box]["me"]["address"], BOXES[box]["me"]["name"], box)
            self._save_metas(metas + [meta])
            self.accounts[meta["key"]] = Account(meta["key"], Sample(self.folder, box=box))
            if not self.store.setting("default_account"):
                self.store.set_setting("default_account", meta["key"])
        self.sync()
        self.tell_panels({"kind": "status", "setup": self.setup(), "counts": self.counts()})
        return {"auth_url": "", "added": meta["key"], "setup": self.setup()}

    def remove_account(self, ref: str) -> dict:
        """An account removed from Mail: Mail stops using its sign-in -- revoked at Google and deleted only when no
        other app uses it (google_home.py) -- and its cache is deleted (its threads, what the AI said of them,
        snoozes, reminders, messages held to send, agents' drafts)."""
        a = self.find_account(ref) if ref else None
        if a is None:
            raise Invalid("Which account?")
        with self._sync_lock:
            with self._lock:
                if a.provider is not None:
                    if hasattr(a.provider, "forget"):
                        a.provider.forget()
                    a.provider.close()
                self.accounts.pop(a.key, None)
                address = (self.meta(a.key).get("address") or "").lower()
                if self.shared is not None and address:
                    self.shared.leave(address)
                    self.offers = [x for x in self.offers if x != address]
                    self._shared_sig = self.shared.signature()
                self._save_metas([x for x in self._metas() if x["key"] != a.key])
                if self.store.setting("default_account") == a.key:
                    self.store.set_setting("default_account", next(iter(self.accounts), ""))
                kept = self._kept()
                if kept is not None:
                    (kept.get("accounts") or {}).pop(a.key, None)
                    if not self.accounts:
                        _remove(os.path.join(self.folder, CREDENTIALS))
                    else:
                        self._keep(kept)
                if not self.accounts:
                    _remove(os.path.join(self.folder, MOVED))
                    if self.shared is not None:              # (the client too, once no app has an account)
                        self.shared.forget_client()
                gone = set(self.store.drop_account(a.key))
                self._queue = [t for t in self._queue if t not in gone]
                for tid in gone:
                    self._triaging.pop(tid, None)
                for h in self.store.holding():
                    if (h["data"].get("compose") or {}).get("account") == a.key:
                        t = self._send_timers.pop(h["id"], None)
                        if t is not None:
                            t.cancel()
                        self.store.set_held(h["id"], state="cancelled")
                for d in self.store.drafts():
                    if (d["data"].get("account") or "") == a.key:
                        self.store.set_draft(d["id"], status="discarded", done=time.time())
                for k in ("cursor", "labels", "labels_at", "send_as", "label_counts", "census"):
                    self.store._do("DELETE FROM settings WHERE k = ?", (f"{k}:{a.key}",))
        self.tell_panels({"kind": "status", "setup": self.setup(), "counts": self.counts(), "removed": a.key})
        return self.setup()

    def disconnect(self) -> dict:
        """Every account removed from Mail (remove_account), and the cached mail with them. The shared client stays,
        for the next sign-in (deleted once no app has an account)."""
        if self.kind == "sample":
            raise Refused("This Mail runs on the sample mailbox.")
        if self._signing is not None:
            self._signing.stop()
            self._signing = None
        for key in list(self.accounts):
            self.remove_account(key)
        if self.shared is not None:
            self.shared.forget_client()
        with self._sync_lock:
            _remove(os.path.join(self.folder, CREDENTIALS))
            _remove(os.path.join(self.folder, MOVED))
            for tid in self.store.all_ids():
                self.store.drop_thread(tid)
        self.sign_error = ""
        self.tell_panels({"kind": "status", "setup": self.setup()})
        return self.setup()

    def update_account(self, ref: str, ask: dict) -> dict:
        """What the user calls an account (`name`), its `color` and its `signature`."""
        a = self.find_account(ref) if ref else None
        if a is None:
            raise Invalid("Which account?")
        fields = {}
        if "name" in ask:
            fields["label"] = " ".join(str(ask["name"] or "").split())[:40]
        if "color" in ask:
            c = str(ask["color"] or "")
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", c):
                raise Invalid("color: #rrggbb")
            fields["color"] = c.lower()
        if "signature" in ask:
            fields["signature"] = str(ask["signature"] or "")[:2000]
        if not fields:
            raise Invalid("Change its name, color or signature.")
        self._update_meta(a.key, **fields)
        self.tell_panels({"kind": "status", "setup": self.setup()})
        return self.setup()

    def set_default(self, ref: str) -> dict:
        a = self.find_account(ref) if ref else None
        if a is None:
            raise Invalid("Which account?")
        self.store.set_setting("default_account", a.key)
        self.tell_panels({"kind": "status", "setup": self.setup()})
        return self.setup()

    # -- sync

    def sync(self, full: bool = False, due_only: bool = False) -> None:
        """Every account read again (what changed since its cursor; all of it the first time). `due_only` (the
        loop's): an account offline, signed out or failing only once RETRY_EVERY has passed."""
        changed: List[str] = []
        self._recounted = False
        with self._sync_lock:
            for a in list(self.accounts.values()):
                if a.key not in self.accounts:
                    continue
                if due_only and a.status not in ("connected", "connecting") and \
                        time.time() - a.last_try < RETRY_EVERY:
                    continue
                changed += self._sync_account(a, full)
            if self.accounts:
                self._fill_query_splits()
        if changed:
            self.tell_panels({"kind": "threads", "rows": [self.row(t) for t in self.store.threads(changed)],
                              "counts": self.counts()})
        elif self._recounted:                              # (Gmail's numbers moved: mail changed past the cache)
            self.tell_panels({"kind": "synced", "at": self.last_sync, "counts": self.counts()})
        else:
            self.tell_panels({"kind": "synced", "at": self.last_sync})

    def _sync_account(self, a: Account, full: bool = False) -> List[str]:
        p = a.provider
        a.last_try = time.time()
        if p is None:
            if a.status not in ("expired", "error"):
                self._set_status(a, "expired", "Signed out: sign in again.")
            return []
        changed: List[str] = []
        try:
            meta = self.meta(a.key)
            if not meta.get("address"):
                info = p.account()
                self._update_meta(a.key, address=(info.get("address") or "").lower(),
                                  name=info.get("name") or meta.get("name") or "")
            if not a.labels or time.time() - (self.store.setting(f"labels_at:{a.key}", 0) or 0) > 600:
                a.labels = p.labels()
                self.store.set_setting(f"labels:{a.key}", a.labels)
                self.store.set_setting(f"labels_at:{a.key}", time.time())
                try:
                    a.send_as = p.send_as()
                except ProviderError:
                    a.send_as = a.send_as or []
                self.store.set_setting(f"send_as:{a.key}", a.send_as)
            cursor = self.store.setting(f"cursor:{a.key}", "")
            first = not cursor or full
            touched: set = set()                       # (the labels whose numbers changed: asked again below)
            if not first:
                try:
                    tids, cursor = p.changes(cursor)
                    touched |= set(getattr(p, "touched", None) or ())
                    for tid in tids:
                        before = _all_labels(self.store.thread(tid))
                        if self._refetch(a, tid, live=True):
                            changed.append(tid)
                        touched |= before | _all_labels(self.store.thread(tid))
                    if tids:
                        touched.add("INBOX")             # (a thread not kept may have left it)
                except HistoryGone:
                    first = True
            if first:
                cursor = p.cursor()
                for label, most in (("INBOX", FIRST_FILL), ("SENT", 30), ("STARRED", 30), ("DRAFT", 30)):
                    changed += self._fill(a, labels=[label], most=most)
                self._seed_contacts()
                self._queue_untriaged()
            with self._lock:
                touched |= a.dirty
                a.dirty = set()
            self._recount(a, touched, full=first)
            self.store.set_setting(f"cursor:{a.key}", cursor)
            a.last_sync = time.time()
            self._set_status(a, "connected")
        except Offline as exc:
            self._set_status(a, "offline", str(exc))
        except AuthExpired as exc:
            self._set_status(a, "expired", str(exc))
        except ProviderError as exc:
            self._set_status(a, "error", str(exc))
        return changed

    def _fill(self, a: Account, query: str = "", labels: Iterable[str] = (), most: int = 50) -> List[str]:
        """The threads one account's list holds, fetched where the cache's are out of date -> their ids, newest
        first."""
        got, _ = a.provider.list_threads(query, list(labels), most)
        for tid, hist in got:
            if self.store.history_of(tid) != hist or not hist or self.store.account_of(tid) != a.key:
                self._refetch(a, tid, live=False)
        return [tid for tid, _ in got]

    def _fill_all(self, keys: Optional[List[str]], query: str = "", labels: Iterable[str] = (),
                  most: int = 50) -> List[dict]:
        """A list across the accounts in `keys` (None: all), fetched, newest first. An account that fails is left
        out (and its state said); all failing: the first's error."""
        threads, errors, tried = [], [], 0
        for a in self._connected(keys):
            tried += 1
            try:
                threads += self.store.threads(self._fill(a, query, labels, most))
            except ProviderError as exc:
                self._fail(a, exc)
                errors.append(exc)
        if errors and len(errors) == tried:
            raise errors[0]
        threads.sort(key=lambda t: -_last(t))
        return threads[:most]

    def _refetch(self, a: Account, tid: str, live: bool) -> bool:
        """A thread read again into the cache, as `a`'s; `live`: new messages in it are new mail (told, notified,
        sorted)."""
        old = self.store.thread(tid)
        try:
            t = a.provider.thread(tid)
        except NotFoundError:
            self.store.drop_census(a.key, tid)
            if old is not None and old.get("account") == a.key:
                self.store.drop_thread(tid)
                return True
            return False
        self.store.put_thread(t, a.key)
        if not live:
            return True
        had = {m["id"] for m in (old or {}).get("messages", [])}
        mine = self._mine()
        for m in shown_messages(t):
            if m["id"] in had:
                continue
            if (m.get("from") or {}).get("address", "").lower() in mine:
                for p in (m.get("to") or []) + (m.get("cc") or []):
                    self.store.saw(p, wrote=True, at=m.get("date"))
                continue
            if "INBOX" in m.get("labels", []):
                self._arrived(a, self.store.thread(tid), m)
        return True

    def _refetch_any(self, tid: str, live: bool = False) -> bool:
        """A thread read again from its account -- or, not kept, looked for in each."""
        a = self.acct_of(tid)
        if a is not None and a.provider is not None:
            return self._refetch(a, tid, live)
        for a in self._connected():
            try:
                if self._refetch(a, tid, live):
                    return True
            except ProviderError:
                continue
        return False

    def _seed_contacts(self) -> None:
        mine = self._mine()
        for t in self.store.threads_with(most=400):
            for m in shown_messages(t):
                frm = m.get("from") or {}
                if frm.get("address", "").lower() in mine:
                    for p in (m.get("to") or []) + (m.get("cc") or []):
                        self.store.saw(p, wrote=True, at=m.get("date"))
                else:
                    self.store.saw(frm, at=m.get("date"))

    def _fill_query_splits(self) -> None:
        out = {}
        for s in self._settings()["splits"]:
            if s.get("kind") == "query" and s.get("value"):
                got = set()
                for a in self._connected():
                    try:
                        got |= set(self._fill(a, f"({s['value']}) in:inbox", most=100))
                    except ProviderError:
                        got |= {t for t in self._query_splits.get(s["id"], set()) if self.store.account_of(t) == a.key}
                out[s["id"]] = got
        if out:                                    # (and those the census found past the newest 100)
            for r in self.store.census():
                for sid in r["own"].split():
                    if sid in out:
                        out[sid].add(r["id"])
        self._query_splits = out

    # -- the mailbox's true numbers (COUNTED's comment): Gmail's per label, and the census of each inbox

    def _counted(self, a: Account) -> List[str]:
        return [lid for _, lid in COUNTED] + [lb["id"] for lb in a.labels if lb.get("type") == "user"]

    def _recount(self, a: Account, touched: set, full: bool = False) -> None:
        """Gmail's numbers asked again for the labels in `touched` -- every counted label's the first time and every
        COUNTS_EVERY -- then the census made again if it is due."""
        now = time.time()
        counted = self._counted(a)
        if full or not a.label_counts or now - a.counts_at > COUNTS_EVERY:
            ask, a.counts_at = counted, now
        else:
            ask = [x for x in counted if x in touched]
        if ask:
            try:
                got = a.provider.label_counts(ask)
            except NotImplementedError:              # (a provider without them: what is kept is counted)
                return
            with self._lock:
                for lid in ask:
                    if lid in got:
                        a.label_counts[lid] = got[lid]
                    else:
                        a.label_counts.pop(lid, None)
                for lid in [x for x in a.label_counts if x not in counted]:
                    a.label_counts.pop(lid)          # (a label deleted)
            self.store.set_setting(f"label_counts:{a.key}", {"at": a.counts_at, "labels": a.label_counts})
            self._recounted = True
        sig = json.dumps(self._settings()["splits"], sort_keys=True)
        if ask or full or (self.store.setting(f"census:{a.key}") or {}).get("sig", sig) != sig:
            self._census_if_due(a, full)             # (nothing changed: nothing to tally)

    def _own_query(self, s: dict) -> str:
        """One of the user's splits as a Gmail search of the inbox ("" for none)."""
        v = str(s.get("value") or "").strip()
        if not v:
            return ""
        return {"sender": f"from:{v} in:inbox", "domain": f"from:{v.lstrip('@')} in:inbox",
                "query": f"({v}) in:inbox"}.get(s.get("kind"), "")

    def _census_if_due(self, a: Account, full: bool = False) -> None:
        """The census made again when the inbox's tally (what's kept, and the census's) doesn't add up to Gmail's
        INBOX numbers by the same as after the last census -- the first time at once, then at most every
        CENSUS_EVERY (`full`: a mailbox read again from the start, at once) -- or when the user's splits changed."""
        inbox = a.label_counts.get("INBOX")
        if inbox is None:
            return
        total, unread = self._tally(a.key)
        gap = [inbox["total"] - total, inbox["unread"] - unread]
        meta = self.store.setting(f"census:{a.key}") or {}
        sig = json.dumps(self._settings()["splits"], sort_keys=True)
        if meta:
            due = gap != meta.get("gap") and (full or time.time() - float(meta.get("at") or 0) > CENSUS_EVERY)
            due = due or (meta.get("sig") != sig and self.store.has_census(a.key))
        else:
            due = gap != [0, 0]
        if not due:
            if meta and meta.get("sig") != sig:          # (the user's splits changed, with nothing past the cache)
                self.store.set_setting(f"census:{a.key}", {**meta, "sig": sig})
            return
        self._census(a)
        total, unread = self._tally(a.key)
        self.store.set_setting(f"census:{a.key}", {"at": time.time(), "sig": sig,
                                                   "gap": [inbox["total"] - total, inbox["unread"] - unread]})
        self._recounted = True

    def _census(self, a: Account) -> None:
        """Every thread in an account's inbox, from Gmail's lists of ids (never a message): where it's listed, unread
        or not, its split by Gmail's categories, and the user's own splits it is in."""
        p = a.provider

        def ids(query: str = "", labels: Iterable[str] = ()) -> List[str]:
            out, page = [], ""
            for _ in range(CENSUS_PAGES):
                got, page = p.list_threads(query, list(labels), CENSUS_PAGE, page)
                out += [tid for tid, _ in got]
                if not page:
                    break
            return out
        inbox = ids(labels=["INBOX"])
        unread = set(ids(labels=["INBOX", "UNREAD"]))
        news = set(ids(labels=["INBOX", "CATEGORY_PROMOTIONS"]))
        notes: set = set()
        for c in ("CATEGORY_UPDATES", "CATEGORY_SOCIAL", "CATEGORY_FORUMS"):
            notes |= set(ids(labels=["INBOX", c]))
        important = set(ids(labels=["INBOX", "IMPORTANT"]))
        own = {}
        for s in self._settings()["splits"]:
            q = self._own_query(s)
            if q:
                own[s["id"]] = set(ids(query=q))
        rows = []
        for rank, tid in enumerate(inbox):
            cat = ("news" if tid in news else "notifications" if tid in notes else
                   "important" if tid in important else "other")       # (as split_of reads Gmail's labels)
            rows.append((tid, rank, int(tid in unread), cat, " ".join(k for k, v in own.items() if tid in v)))
        self.store.put_census(a.key, rows)

    def _census_split(self, r: dict, ai: Optional[dict] = None) -> str:
        """A thread not kept, as split_of would split it: the user's own split it is in, else the AI's, else its
        category's."""
        settings = self._settings()
        own = r["own"].split()
        for s in settings["splits"]:
            if s["id"] in own:
                return s["id"]
        if settings["ai"].get("labels") and ai and ai.get("split") in SPLIT_IDS:
            return ai["split"]
        return r["cat"]

    def _inbox(self, keys: Optional[List[str]] = None) -> List[Tuple[str, str, str, bool]]:
        """Every thread in the inbox of the accounts in `keys` (None: all): those kept (as they are now), then the
        census's not kept -> [(account, id, split, unread)]."""
        ais = self.store.ais()
        out = [(t.get("account") or "", t["id"], self.split_of(t, ais.get(t["id"])), "UNREAD" in _labels(t))
               for t in self.store.threads_with("INBOX", without=("SPAM", "TRASH"), most=EVERY_KEPT, account=keys)]
        census = self.store.census(keys)
        if census:
            kept = self.store.kept_ids()
            out += [(r["account"], r["id"], self._census_split(r, ais.get(r["id"])), bool(r["unread"]))
                    for r in census if r["id"] not in kept]
        return out

    def _tally(self, key: str) -> Tuple[int, int]:
        got = self._inbox([key])
        return len(got), sum(1 for x in got if x[3])

    def _fetch_past(self, rows: List[dict]) -> int:
        """Census threads not kept, fetched into the cache (a list scrolled past what's kept), PAST_WORKERS at a
        time -> how many came."""
        from concurrent.futures import ThreadPoolExecutor
        came = 0
        by: Dict[str, List[str]] = {}
        for r in rows:
            by.setdefault(r["account"], []).append(r["id"])
        for key, tids in by.items():
            a = self.accounts.get(key)
            if a is None or a.provider is None:
                continue

            def one(tid, p=a.provider):
                try:
                    return tid, p.thread(tid)
                except NotFoundError:
                    return tid, None
            try:
                with ThreadPoolExecutor(PAST_WORKERS) as pool:
                    for tid, t in pool.map(one, tids):
                        if t is None:
                            self.store.drop_census(key, tid)
                        elif self.store.account_of(tid) is None:      # (a sync may have kept it meanwhile)
                            self.store.put_thread(t, key)
                            came += 1
            except ProviderError as exc:
                self._fail(a, exc)
        return came

    def _moved(self, a: Account, was: Dict[str, dict]) -> None:
        """Gmail's numbers moved at once by what Mail just did to threads (`was`: each as it was before), each
        counted label they left or joined, read or unread -- asked of Gmail again at the next sync."""
        with self._lock:
            for tid, old in was.items():
                new = self.store.thread(tid)
                if new is None:
                    continue
                lo, ln = set(_labels(old)), set(_labels(new))
                a.dirty |= lo | ln
                uo, un = "UNREAD" in lo, "UNREAD" in ln
                for lid, c in a.label_counts.items():
                    i, j = lid in lo, lid in ln
                    c["total"] = max(0, c["total"] + int(j) - int(i))
                    c["unread"] = max(0, c["unread"] + int(j and un) - int(i and uo))

    # -- a thread as the list shows it

    def _me(self, key: str = "") -> str:
        """An account's address (by default the default account's)."""
        return (self.meta(key or self.default_key()).get("address") or "").lower() if self.accounts else ""

    def _label_map(self, key: str = "") -> Dict[str, dict]:
        a = self.accounts.get(key or self.default_key())
        return {lb["id"]: lb for lb in (a.labels if a else [])}

    def split_of(self, t: dict, ai: Optional[dict] = None, labels: Optional[set] = None) -> str:
        labels = labels if labels is not None else set(_labels(t))
        msgs = shown_messages(t)
        senders = {(m.get("from") or {}).get("address", "").lower() for m in msgs} - self._mine()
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
        mine = self._mine()
        last = msgs[-1] if msgs else {}
        inbound = [m for m in msgs if (m.get("from") or {}).get("address", "").lower() not in mine]
        names: List[str] = []
        for m in msgs:
            frm = m.get("from") or {}
            n = "me" if frm.get("address", "").lower() in mine else mime.name_of(frm)
            if n and n not in names:
                names.append(n)
        if names == ["me"] and last:
            names = ["To: " + ", ".join(mime.name_of(p) for p in last.get("to") or [])]
        lm = self._label_map(t.get("account") or "")
        user_labels = [{"id": x, "name": lm[x]["name"], "color": lm[x].get("color", "")} for x in sorted(labels)
                       if x in lm and lm[x].get("type") == "user"]
        marks = list(ai.get("marks") or []) if self._settings()["ai"].get("labels") else []
        rem = reminders.get(t["id"])
        if rem and rem["state"] == "due":
            marks = ["no_reply"] + [x for x in marks if x != "no_reply"]
        has_draft = any("DRAFT" in (m.get("labels") or []) for m in t.get("messages") or [])
        return {
            "id": t["id"], "account": t.get("account") or "",
            "subject": (msgs[0].get("subject") if msgs else "") or "(no subject)",
            "snippet": (last.get("snippet") or " ".join((last.get("text") or "").split())[:160]) if last else "",
            "who": names[:4], "from": (inbound[-1] if inbound else last).get("from") if last else {},
            "count": len(shown_messages(t)), "unread": "UNREAD" in labels, "starred": "STARRED" in labels,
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
        """The mailbox's numbers, for every account together and for each ("accounts": {key: the same, and its
        inbox's unread}): each split's {total, unread} over the whole inbox (what's kept and the census); each folder's
        ("folders": inbox, starred, sent, drafts, spam, trash) and each label's of the user's ("labels": by id; by
        "<account>/<id>" for every account's) as Gmail counts them -- the inbox's, without Gmail's numbers, as Mail
        tallies it; Drafts (as Gmail counts them, with agents' drafts not in Gmail yet), and Mail's own: scheduled,
        snoozed, reminders."""
        ids = self._split_ids()

        def blank():
            return {"splits": {s: {"total": 0, "unread": 0} for s in ids}, "folders": {}, "labels": {},
                    "drafts": 0, "scheduled": 0, "snoozed": 0, "reminders": 0, "agent_drafts": 0, "unread": 0}
        every, each = blank(), {k: blank() for k in self.accounts}
        owner = self.store.accounts_of()

        def add(key, field, n=1):
            every[field] += n
            if key in each:
                each[key][field] += n
        for key, _, s, unread in self._inbox():
            for c in (every, each.get(key)):
                if c is None:
                    continue
                x = c["splits"].setdefault(s, {"total": 0, "unread": 0})
                x["total"] += 1
                x["unread"] += int(unread)
                c["unread"] += int(unread)
        kept_drafts: Dict[str, int] = {}
        for t in self.store.threads_with("DRAFT", most=500):
            kept_drafts[t.get("account") or ""] = kept_drafts.get(t.get("account") or "", 0) + 1
        for key, c in each.items():
            lc = self.accounts[key].label_counts
            tally = {"total": sum(x["total"] for x in c["splits"].values()), "unread": c["unread"]}
            for name, lid in COUNTED:
                if lid in lc:
                    c["folders"][name] = {"total": lc[lid]["total"], "unread": lc[lid]["unread"]}
            c["folders"].setdefault("inbox", tally)
            c["unread"] = c["folders"]["inbox"]["unread"]
            for name, v in c["folders"].items():
                e = every["folders"].setdefault(name, {"total": 0, "unread": 0})
                e["total"] += v["total"]
                e["unread"] += v["unread"]
            for lb in self.accounts[key].labels:
                if lb.get("type") == "user" and lb["id"] in lc:
                    v = {"total": lc[lb["id"]]["total"], "unread": lc[lb["id"]]["unread"]}
                    c["labels"][lb["id"]] = v
                    every["labels"][f"{key}/{lb['id']}"] = v
            add(key, "drafts", lc["DRAFT"]["messages"] if "DRAFT" in lc else kept_drafts.pop(key, 0))
            kept_drafts.pop(key, None)
        for key, n in kept_drafts.items():
            add(key, "drafts", n)
        for d in self.store.drafts():
            key = d["data"].get("account") or self.default_key()
            add(key, "agent_drafts")
            if not d.get("gmail_id"):
                add(key, "drafts")
        for h in self.store.holding("later"):
            add((h["data"].get("compose") or {}).get("account") or self.default_key(), "scheduled")
        for tid in self.store.snoozes():
            add(owner.get(tid), "snoozed")
        for tid, r in self.store.reminders().items():
            if r["state"] == "due":
                add(owner.get(tid), "reminders")
        every.pop("unread")
        return {**every, "accounts": each}

    def _split_ids(self) -> List[str]:
        return [s for s, _ in SPLITS] + [s["id"] for s in self._settings()["splits"]]

    def splits(self) -> List[dict]:
        return [{"id": s, "name": n, "builtin": True} for s, n in SPLITS] + \
            [{**s, "builtin": False} for s in self._settings()["splits"]]

    # -- what the panel reads

    def state(self, instance: Optional[Instance] = None) -> dict:
        lm = [lb for lb in self.labels if lb.get("type") == "user"]
        return {"setup": self.setup(), "settings": self._settings(), "account": self.account, "labels": lm,
                "accounts": self.setup()["accounts"], "default": self.default_key(),
                "splits": self.splits(), "counts": self.counts(), "drafts": [self._shown(d) for d in
                                                                             self.store.drafts()],
                "activity": self.store.activity(10), "held": self.store.holding("undo"),
                "searches": self.store.searches(), "triaging": list(self._triaging), "older": self.older_state()}

    def list_view(self, view: str, fresh: bool = False, most: int = 100, account=None, past: bool = False) -> dict:
        """A list's rows: `split:<id>` (the inbox's split), a folder (FOLDERS), `label:<account>/<id>` (or
        `label:<id>`, the default account's) or `search:<query>` -- of one account (`account`) or of all of them.
        Drawn from the cache; `fresh`: the providers asked first. The inbox and its splits also say how many of their
        threads aren't kept (`behind`: the census's); `past`: those next in line fetched first, up to `most` rows."""
        kind, _, arg = view.partition(":")
        keys = self._scope(account)
        rows: List[dict] = []

        def mine(t):
            return keys is None or t.get("account") in keys
        try:
            if kind in ("split", "inbox"):
                # what's kept, newest first; with `past`, short of `most`: the census's next threads fetched first
                ais = self.store.ais()

                def kept_rows() -> List[dict]:
                    ts = self.store.threads_with("INBOX", without=("SPAM", "TRASH"), most=EVERY_KEPT, account=keys)
                    return ts if kind == "inbox" else [t for t in ts if self.split_of(t, ais.get(t["id"])) == arg]
                threads = kept_rows()
                kept = self.store.kept_ids()
                behind = [r for r in self.store.census(keys) if r["id"] not in kept and
                          (kind == "inbox" or self._census_split(r, ais.get(r["id"])) == arg)]
                if past and behind and len(threads) < most:
                    behind.sort(key=lambda r: r["rank"])
                    want = behind[:min(most - len(threads), PAST_MOST)]
                    if self._fetch_past(want):
                        threads = kept_rows()
                    gone = {r["id"] for r in want}
                    behind = [r for r in behind if r["id"] not in gone]
                return {"view": view, "rows": self.rows(threads[:most]), "behind": len(behind)}
            if kind == "scheduled":
                return {"view": view, "held": [h for h in self.store.holding("later") if keys is None or
                                               ((h["data"].get("compose") or {}).get("account") or
                                                self.default_key()) in keys]}
            if kind == "snoozed":
                ids = sorted(self.store.snoozes().items(), key=lambda x: x[1])
                if fresh:
                    for tid, _ in ids:
                        if self.store.thread(tid) is None:
                            self._refetch_any(tid)
                return {"view": view, "rows": self.rows([t for t in self.store.threads([tid for tid, _ in ids])
                                                         if mine(t)])}
            if kind == "reminders":
                rs = self.store.reminders()
                ids = sorted(rs, key=lambda k: (rs[k]["state"] != "due", rs[k]["due"]))
                return {"view": view, "rows": self.rows([t for t in self.store.threads(ids) if mine(t)])}
            if kind == "search":
                q = arg.strip()
                if not q:
                    return {"view": view, "rows": []}
                self.store.searched(q)
                if not self._connected(keys):
                    return {"view": view, "rows": self.rows(self.store.find_text(q, most, account=keys))}
                return {"view": view, "rows": self.rows(self._fill_all(keys, q, most=min(most, 50)))}
            if kind == "label":
                lkey, _, lid = arg.rpartition("/")
                lkey = lkey or self.default_key()
                if keys is not None and lkey not in keys:
                    return {"view": view, "rows": []}
                if fresh and lkey in self.accounts and self.accounts[lkey].provider is not None:
                    a = self.accounts[lkey]
                    threads = self.store.threads(self._fill(a, "", [lid], most=min(most, 100)))
                else:
                    threads = self.store.threads_with(lid, without=("SPAM", "TRASH"), most=most, account=lkey)
                return {"view": view, "rows": self.rows(threads), "fresh": bool(fresh)}
            label, query, without = {"starred": ("STARRED", "", ()), "sent": ("SENT", "", ("TRASH",)),
                                     "drafts": ("DRAFT", "", ()), "spam": ("SPAM", "", ()),
                                     "trash": ("TRASH", "", ()), "done": ("", DONE_QUERY, ()),
                                     }.get(kind, ("", "", ()))
            if kind not in ("starred", "sent", "drafts", "spam", "trash", "done"):
                raise Invalid(f"no such list: {view}")
            mineset = self._mine()
            if fresh and self._connected(keys):
                threads = self._fill_all(keys, query, [label] if label else [], most=min(most, 100))
            elif kind == "done":
                threads = [t for t in self.store.threads_with(most=600, account=keys)
                           if not set(_labels(t)) & {"INBOX", "SPAM", "TRASH"} and
                           any((m.get("from") or {}).get("address", "").lower() not in mineset
                               for m in shown_messages(t))][:most]
            else:
                threads = self.store.threads_with(label, without=without, most=most, account=keys)
            return {"view": view, "rows": self.rows(threads), "fresh": bool(fresh and self._connected(keys))}
        except Offline:
            raise Refused("Mail is offline: showing what's kept.") from None
        except AuthExpired:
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
        if t is None or fresh:
            try:
                self._refetch_any(tid, live=t is not None)
            except ProviderError as exc:
                if t is None:
                    raise NotFound(f"no thread {tid}: {exc}") from None
            t = self.store.thread(tid)
        if t is None:
            raise NotFound(f"no thread {tid}")
        settings = self._settings()
        mineset = self._mine()
        msgs = []
        own_draft = None
        for m in t.get("messages") or []:
            if "DRAFT" in (m.get("labels") or []):
                own_draft = self._draft_compose(m, t.get("account") or "")
                continue
            html, remote = clean(m.get("html") or "") if m.get("html") else ("", False)
            sender = (m.get("from") or {}).get("address", "")
            msgs.append({**{k: m.get(k) for k in ("id", "from", "to", "cc", "subject", "date", "attachments",
                                                    "list_unsubscribe", "message_id")},
                         "text": m.get("text") or "", "html": html, "remote_images": remote,
                         "images_ok": settings["images"] == "always" or self.store.images_ok(sender),
                         "unread": "UNREAD" in (m.get("labels") or []), "mine": sender.lower() in mineset})
        ai = self.store.ai(tid) or {}
        drafts = [self._shown(d) for d in self.store.drafts(thread=tid)]
        if own_draft:
            gids = {d.get("gmail_id") for d in self.store.drafts()}
            if own_draft.get("draft_id") in gids:
                own_draft = None
        a = self.accounts.get(t.get("account") or "")
        return {"thread": {**self.row(t, ai), "messages": msgs,
                           "reply_from": self._reply_from(a, t) if a else ""}, "ai": {
            "summary": ai.get("summary", "") if settings["ai"].get("summaries") else "",
            "replies": ai.get("replies", []) if settings["ai"].get("replies") else [],
            "marks": ai.get("marks", []) if settings["ai"].get("labels") else []},
            "drafts": drafts, "own_draft": own_draft}

    def _reply_from(self, a: Account, t: dict) -> str:
        """The address a reply in `t` goes from: the one of `a`'s it was sent to (Gmail's sendAs), else `a`'s
        default."""
        own = [x["address"].lower() for x in a.send_as] or [self._me(a.key)]
        for m in reversed(shown_messages(t)):
            for p in (m.get("to") or []) + (m.get("cc") or []):
                if p.get("address", "").lower() in own:
                    return p["address"].lower()
        return self._default_from(a)

    def _default_from(self, a: Account) -> str:
        d = next((x for x in a.send_as if x.get("default")), None)
        return (d["address"] if d else self._me(a.key)).lower()

    def _draft_compose(self, m: dict, key: str) -> dict:
        """One of the user's Gmail drafts (in account `key`) as the compose box takes it."""
        did = ""
        a = self.accounts.get(key)
        for d in self._drafts_index(a):
            if d.get("message_id") == m["id"]:
                did = d["id"]
        return {"to": m.get("to") or [], "cc": m.get("cc") or [], "bcc": m.get("bcc") or [],
                "subject": m.get("subject") or "", "text": m.get("text") or "", "html": m.get("html") or "",
                "thread": m.get("thread_id") or "", "in_reply_to": m.get("in_reply_to") or "",
                "references": m.get("references") or "", "draft_id": did, "message": m["id"], "account": key,
                "from": ((m.get("from") or {}).get("address") or "").lower()}

    def _drafts_index(self, a: Optional[Account]) -> List[dict]:
        if a is None or a.provider is None:
            return []
        now = time.time()
        if a.drafts_cache and now - a.drafts_cache[0] < 20:
            return a.drafts_cache[1]
        try:
            items = a.provider.drafts()
        except ProviderError:
            items = []
        a.drafts_cache = (now, items)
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
                a = self.acct_of(m["thread_id"])
                if a is None or a.provider is None:
                    raise Refused("Mail isn't connected.")
                try:
                    data = a.provider.attachment(mid, att["id"])
                except ProviderError as exc:
                    raise Invalid(str(exc)) from None
            with open(path + ".part", "wb") as f:
                f.write(data)
            os.replace(path + ".part", path)
        return path, att.get("mime") or "application/octet-stream", att.get("name") or "attachment"

    def calendar_invite(self, mid: str, eid: str, choice: str, reviewed_etag: str | None = None) -> dict:
        message = self.store.message(mid)
        if message is None:
            raise NotFound("No such message.")
        account = self.acct_of(message["thread_id"])
        address = self.meta(account.key).get("address", "") if account is not None else ""
        try:
            event = invites.event_id(message, eid, choice)
            return invites.invitation(self.shared, address, event, choice, reviewed_etag)
        except invites.InviteError as exc:
            raise Refused(str(exc)) from None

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
        """One of ACTIONS on threads, of any accounts (each through its own) -> {ok, undo: the action that undoes it,
        rows}. A label is named by its name (or, in one account, its id), and made where it is new."""
        if action not in ACTIONS and action != "unmove":
            raise Invalid(f"action: one of {', '.join(ACTIONS)}")
        if not tids:
            raise Invalid("which threads?")
        groups: Dict[str, List[str]] = {}
        for tid in tids:
            a = self.acct_of(tid) or (self.accounts.get(self.default_key()) if len(self.accounts) == 1 else None)
            if a is None or a.provider is None:
                raise Refused("Mail isn't connected." if a is None or not self.accounts else
                              f"{self.shown_name(a.key)} is signed out: sign in to it again.")
            groups.setdefault(a.key, []).append(tid)
        undo = {"action": INVERSE.get(action, ""), "threads": tids}
        name = ""
        if action in ("label", "unlabel", "move", "unmove"):
            if not (label or "").strip():
                raise Invalid("which label?")
            name = self._label_name(label, list(groups))
            undo["label"] = name
        when = 0.0
        if action == "snooze":
            when = _num(until)
            if when <= time.time() + 30:
                raise Invalid("Pick a time in the future to snooze until.")
            undo["until"] = when
        done_tids: List[str] = []
        for key, these in groups.items():
            a = self.accounts[key]
            lid = self._label_id(a, name, make=action in ("label", "move")) if name else ""
            add, remove = {"done": ([], ["INBOX"]), "inbox": (["INBOX"], []), "star": (["STARRED"], []),
                           "unstar": ([], ["STARRED"]), "read": ([], ["UNREAD"]), "unread": (["UNREAD"], []),
                           "label": ([lid], []), "unlabel": ([], [lid]), "move": ([lid], ["INBOX"]),
                           "unmove": (["INBOX"], [lid]), "spam": (["SPAM"], ["INBOX"]),
                           "not_spam": (["INBOX"], ["SPAM"]), "snooze": ([], ["INBOX"]),
                           "unsnooze": (["INBOX"], []), "trash": (["TRASH"], ["INBOX"]),
                           "untrash": (["INBOX"], ["TRASH"])}[action]
            if action == "snooze":
                for tid in these:
                    self.store.snooze(tid, when)
            elif action == "unsnooze":
                for tid in these:
                    old = self.store.unsnooze(tid)
                    if old:
                        undo["until"] = old
            was = self._relabel(these, add, remove)
            if action == "done":
                for tid in these:
                    if (self.store.reminders().get(tid) or {}).get("state") == "due":
                        self.store.drop_reminder(tid)
                    self.store.forget_woke(tid)
            try:
                if action == "trash":
                    a.provider.trash(these)
                elif action == "untrash":
                    a.provider.untrash(these)
                    a.provider.modify(these, add=["INBOX"])
                else:
                    a.provider.modify(these, add, remove)
            except ProviderError as exc:
                for tid, t in was.items():
                    self.store.put_thread(t)
                if action == "snooze":
                    for tid in these:
                        self.store.unsnooze(tid)
                self._fail(a, exc)
                if done_tids:
                    self.tell_panels({"kind": "threads", "rows": self.rows(self.store.threads(done_tids)),
                                      "counts": self.counts()})
                raise Invalid(f"Gmail didn't take it: {exc}") from None
            self._moved(a, was)
            done_tids += these
        rows = self.rows(self.store.threads(tids))
        if not quiet:
            self.tell_panels({"kind": "threads", "rows": rows, "counts": self.counts()})
        return {"ok": True, "undo": undo, "rows": rows}

    def _fail(self, a: Optional[Account], exc: ProviderError) -> None:
        if a is None:
            return
        if isinstance(exc, Offline):
            self._set_status(a, "offline", str(exc))
        elif isinstance(exc, AuthExpired):
            self._set_status(a, "expired", str(exc))

    def _label_name(self, label: str, keys: List[str]) -> str:
        """A label as named in the panel or by an agent -- its name, or its id in one of the accounts -- as its
        name."""
        label = label.strip()
        for key in keys:
            for lb in self.accounts[key].labels:
                if lb["id"] == label and lb.get("type") == "user":
                    return lb["name"]
        return label

    def _label_id(self, a: Account, label: str, make: bool = False) -> str:
        label = (label or "").strip()
        if not label:
            raise Invalid("which label?")
        for lb in a.labels:
            if label == lb["id"] or lb["name"].lower() == label.lower():
                return lb["id"]
        if not make:
            raise Invalid(f"no label {label!r} in {self.shown_name(a.key)}")
        return self.create_label(label, a.key)["id"]

    def create_label(self, name: str, account=None) -> dict:
        name = name.strip()
        if not name:
            raise Invalid("A label needs a name.")
        a = self.find_account(account) if self.accounts else None
        if a is None or a.provider is None:
            raise Refused("Mail isn't connected.")
        for lb in a.labels:
            if lb["name"].lower() == name.lower():
                return lb
        try:
            lb = a.provider.create_label(name)
        except ProviderError as exc:
            raise Invalid(str(exc)) from None
        a.labels = a.labels + [lb]
        self.store.set_setting(f"labels:{a.key}", a.labels)
        self.tell_panels({"kind": "labels", "labels": [x for x in self.labels if x.get("type") == "user"],
                          "setup": self.setup()})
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
        where = f" of {self._me(t.get('account') or '') or self.shown_name(t.get('account') or '')}" \
            if self.many() else ""
        text = f"The user opened the thread \"{r['subject']}\" ({', '.join(r['who'])}) in the Mail panel" \
               f"{where}  [thread {t['id']}]"
        here, now = self.galaxia.at(instance), time.time()
        try:
            chans = here.agents.attached()
        except GalaxiaError:
            return
        mine = self._own_channels(here)
        for chan in chans:
            if chan in mine:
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

    def _arrived(self, a: Account, t: dict, m: dict) -> None:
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

    def _to_account(self, t: dict) -> str:
        """", to <account>" when there are two accounts or more: which one a thread came to."""
        if not self.many():
            return ""
        key = t.get("account") or self.store.account_of(t["id"]) or ""
        return f" to {self._me(key) or self.shown_name(key)}"

    def _tell_new(self, t: dict, m: dict) -> None:
        if not self.store.first_time(f"told:{m['id']}"):
            return
        frm = m.get("from") or {}
        snippet = " ".join((m.get("text") or m.get("snippet") or "").split())[:300]
        text = f"New mail{self._to_account(t)} from {_who(frm)}: \"{m.get('subject') or '(no subject)'}\" -- " \
               f"{snippet}  [thread {t['id']}]"
        for here in self.instances():
            try:
                chans = here.agents.attached()
            except GalaxiaError:
                continue
            mine = self._own_channels(here)
            for chan in chans:
                if chan in mine:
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
        key = t.get("account") or self.store.account_of(t["id"]) or ""
        title = f"{mime.name_of(frm)}" + (" · VIP" if vip else "") + (f" · {self.shown_name(key)}" if self.many()
                                                                      else "")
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
        if not self._connected():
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
        self._older_step()
        self._triage_due(now)

    def _wake_snooze(self, tid: str) -> None:
        a = self.acct_of(tid)
        if a is None or a.provider is None:
            return
        try:
            a.provider.modify([tid], add=["INBOX", "UNREAD"])
        except ProviderError as exc:
            self._fail(a, exc)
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
        mine = self._mine()
        msgs = shown_messages(t)
        after = [m for m in msgs if m.get("date", 0) > r["at"] - 1 and
                 (m.get("from") or {}).get("address", "").lower() not in mine]
        if after:
            self.store.drop_reminder(tid)
            return
        a = self.acct_of(tid)
        if a is None or a.provider is None:
            return
        try:
            a.provider.modify([tid], add=["INBOX"])
        except ProviderError as exc:
            self._fail(a, exc)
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

    def _sender(self, c: dict) -> Tuple[Account, Dict[str, str]]:
        """The account a message goes from, and its From: the compose's `account` (else the account its `from` is
        one of, else its thread's, else the default), and its `from` if that account sends from it (Gmail's sendAs),
        else the account's default address."""
        a = self.accounts.get(str(c.get("account") or ""))
        frm = str(c.get("from") or "").strip().lower()
        if a is None and frm:
            try:
                a = self.find_account(frm)
            except Invalid:
                a = None
        if a is None and c.get("thread"):
            a = self.acct_of(str(c["thread"]))
        if a is None:
            a = self.accounts.get(self.default_key())
        if a is None:
            raise Refused("Mail isn't connected.")
        own = {x["address"].lower(): x for x in a.send_as}
        if frm and own and frm not in own and frm != self._me(a.key):
            raise Invalid(f"{self.shown_name(a.key)} doesn't send from {frm}.")
        address = frm or self._default_from(a)
        name = (own.get(address) or {}).get("name") or self.meta(a.key).get("name") or ""
        return a, {"name": name, "address": address}

    def _in_thread(self, a: Account, tid: str) -> str:
        """`tid`, if it is `a`'s thread (a reply from another account starts a thread of its own there)."""
        return tid if tid and self.store.account_of(tid) in (a.key, None) else ""

    def _compose(self, c: dict) -> dict:
        """What the panel (or a draft) gives to send, checked: recipients real addresses, something to say, an
        account to send it from."""
        out = {k: c.get(k) for k in ("subject", "text", "html", "thread", "in_reply_to", "references", "draft_id",
                                     "forward_of", "draft_account")}
        a, sender = self._sender(c)
        out["account"], out["from"] = a.key, sender["address"]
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
        c = self._compose(compose)
        if self.accounts[c["account"]].provider is None:
            raise Refused(f"{self.shown_name(c['account'])} is signed out: sign in to it again.")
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
        a = self.accounts.get(c.get("account") or self.default_key())
        try:
            if a is None or a.provider is None:
                raise ProviderError("its account was removed" if a is None else
                                    f"{self.shown_name(a.key)} is signed out")
            _, sender = self._sender({**c, "account": a.key})
            raw = mime.build(c, sender, self._attachments_of(c))
            got = a.provider.send(raw, self._in_thread(a, c.get("thread") or ""))
        except (ProviderError, OSError, ValueError) as exc:
            if isinstance(exc, ProviderError):
                self._fail(a, exc)
            self.store.set_held(hid, state="failed", error=str(exc))
            self.tell_panels({"kind": "held", "held": self.store.held(hid), "counts": self.counts(),
                              "toast": f"Couldn't send \"{c.get('subject') or '(no subject)'}\": {exc}"})
            self._notice("Mail couldn't send a message", f"{c.get('subject') or '(no subject)'}: {exc}",
                         f"failed:{hid}", {"held": hid})
            return
        self.store.set_held(hid, state="sent", sent_id=got.get("id", ""))
        if c.get("draft_id"):
            da = self.accounts.get(c.get("draft_account") or a.key) or a
            try:
                if da.provider is not None:
                    da.provider.delete_draft(c["draft_id"])
            except ProviderError:
                pass
            da.drafts_cache = None
        for k in ("to", "cc", "bcc"):
            for p in c.get(k) or []:
                self.store.saw(p, wrote=True)
        tid = got.get("thread_id") or self._in_thread(a, c.get("thread") or "")
        if tid:
            try:
                self._refetch(a, tid, live=False)
            except ProviderError:
                pass
            if h["data"].get("remind_days"):
                days = h["data"]["remind_days"]
                self.store.remind(tid, time.time() + days * 86400, got.get("id", ""), days)
            if (self.store.reminders().get(tid) or {}).get("state") == "due":
                self.store.drop_reminder(tid)
        self._record("mail.sent", {"thread": tid, "message": got.get("id", ""), "subject": c.get("subject") or "",
                                   "draft": h["data"].get("agent_draft") or None, "from": c.get("from") or ""},
                     h["data"].get("gatherer"))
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

    def save_draft(self, compose: dict, draft_id: str = "", draft_account: str = "") -> dict:
        """The compose box kept in its account's Drafts (made, or `draft_id`'s replaced; a draft kept in another
        account -- `draft_account`, the From changed since -- moved)."""
        a, sender = self._sender(compose)
        if a.provider is None:
            raise Refused(f"{self.shown_name(a.key)} is signed out: sign in to it again.")
        if draft_id and draft_account and draft_account != a.key:
            self.delete_draft(draft_id, draft_account, quiet=True)
            draft_id = ""
        c = {k: compose.get(k) for k in ("subject", "text", "html", "thread", "in_reply_to", "references")}
        for k in ("to", "cc", "bcc"):
            c[k] = [p for p in mime.addresses(compose.get(k)) if mime.VALID.match(p["address"])]
        c["html"] = clean(c["html"])[0] if c.get("html") else ""
        try:
            raw = mime.build(c, sender)
            got = a.provider.save_draft(raw, self._in_thread(a, c.get("thread") or ""), draft_id)
        except ProviderError as exc:
            self._fail(a, exc)
            raise Invalid(f"Gmail didn't keep the draft: {exc}") from None
        a.drafts_cache = None
        return {"draft_id": got["id"], "thread": got.get("thread_id", ""), "account": a.key}

    def delete_draft(self, draft_id: str, account: str = "", quiet: bool = False) -> None:
        a = self.accounts.get(account) or self.accounts.get(self.default_key())
        if a is None or a.provider is None or not draft_id:
            return
        try:
            a.provider.delete_draft(draft_id)
        except ProviderError as exc:
            if not quiet:
                raise Invalid(str(exc)) from None
        a.drafts_cache = None

    # -- agents' drafts: waiting for the user's Send, Edit or Discard

    def _shown(self, d: dict) -> dict:
        c = d["data"]
        return {**d, "to": c.get("to") or [], "subject": c.get("subject") or "", "text": c.get("text") or ""}

    def settle(self, instance: Optional[Instance], ask: dict) -> dict:
        d = self.store.get_draft(str(ask.get("id") or ""))
        if d is None or d["status"] not in ("pending",):
            raise NotFound("no draft waiting with that id")
        action = ask.get("action")
        da = self.accounts.get(d["data"].get("account") or self.default_key())
        if action == "discard":
            if d.get("gmail_id") and da is not None and da.provider is not None:
                try:
                    da.provider.delete_draft(d["gmail_id"])
                except ProviderError:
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
            edited = _object(ask.get("compose") or {})
            c = {**d["data"], **{k: v for k, v in edited.items()}}
            if not edited:                              # (sent as the agent wrote it: with the account's signature)
                c = self._signed(c)
            if d.get("gmail_id"):
                c["draft_id"] = d["gmail_id"]
                c["draft_account"] = d["data"].get("account") or ""
            h = self.send(instance, c, agent_draft=d["id"])
            return {**self._shown(self.store.get_draft(d["id"])), "held": h}
        raise Invalid("action: send, edit or discard")

    def _signed(self, c: dict) -> dict:
        """A message with its account's signature added (the panel adds it to what the user writes)."""
        a = self.accounts.get(c.get("account") or "") or self.accounts.get(self.default_key())
        sig = (self.meta(a.key).get("signature") or "").strip() if a else ""
        if not sig or sig in str(c.get("text") or ""):
            return c
        out = {**c, "text": f"{str(c.get('text') or '').rstrip()}\n\n{sig}"}
        if c.get("html"):
            import html as h
            out["html"] = f"{c['html']}<br><div style=\"color:#555;white-space:pre-wrap\">{h.escape(sig)}</div>"
        return out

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
        """Mail's agent and an instance it is attached to: the one kept (the setting "agent"), where it is attached
        still; else -- none kept, or the one kept gone -- the instance's own (`_own`). None: neither."""
        a = self.store.setting("agent")
        if a:
            found = []
            for i in self.instances():
                try:
                    if a.get("channel") in i.agents.attached():
                        found.append(i)
                except GalaxiaError:
                    pass
            inst = next((i for i in found if i.instance.id == a.get("instance")), found[0] if found else None)
            if inst is not None:
                return inst, a["channel"]
        return self._own()

    def _own(self) -> Optional[Tuple[Here, str]]:
        """The agent the platform made with an instance ([[agents]], attached to it): (1.18) the one agents.list says
        is its own (`own`) -- an instance whose rows say `own` and none true has none, whatever their names; on an older
        Galaxia (1.17), which says no `own`, the one named AGENT_NAME, else -- renamed by the user -- an instance's one
        attached agent (since Galaxia's step 44 an app's own agents alone are attached). Kept as Mail's from now on
        -> it and its instance; None: no instance has one."""
        listed = []
        for i in self.instances():
            try:
                rows = [r for r in i.agents.list() if r.get("channel")]
            except GalaxiaError:
                continue
            if any("own" in r for r in rows):                       # (1.18) the platform says which are its own
                jobs = set(self.store.setting("job_agents") or [])   # (a job's agent is its own too: never this)
                own = next((r for r in rows if r.get("own") and r["channel"] not in jobs), None)
                if own is not None:
                    return self._keep_agent(i, str(own["channel"]))
                continue
            listed.append((i, rows))
            for r in rows:
                name = r.get("name")
                name = name.get("text") if isinstance(name, dict) else name
                if name == AGENT_NAME:
                    return self._keep_agent(i, str(r["channel"]))
        lone = next(((i, rows[0]) for i, rows in listed if len(rows) == 1), None)
        return self._keep_agent(lone[0], str(lone[1]["channel"])) if lone else None

    def _keep_agent(self, inst: Here, channel: str) -> Tuple[Here, str]:
        """`channel` kept as Mail's agent (the setting "agent"), with the instance it is attached to."""
        self.store.set_setting("agent", {"instance": inst.instance.id, "gatherer": inst.instance.gatherer,
                                         "channel": channel})
        return inst, channel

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
            # (an instance with no agent of its own: one opened before Galaxia's step 44, 1.17's [[agents]])
            ch = inst.agents.start(text, name=AGENT_NAME, **(said or {}))    # (1.16) its first message Mail's too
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

    def _use_jobs(self) -> bool:
        """Whether Mail's own work runs as jobs (module doc): as `jobs` says (its tests), else where Galaxia serves
        agents.close and the library has agents.job (Galaxia's apps protocol 1.19)."""
        if self.jobs is not None:
            return self.jobs
        return SDK_JOBS and bool(self.galaxia.has("agents.close"))

    def _job(self, text: str, said: dict, key: str, ended: Optional[Callable[[dict], None]] = None,
             instance: Optional[Here] = None) -> bool:
        """`text` run as a job (module doc): a new agent of the instance's own started with it, in a thread of its own,
        closed once its turn is over -- `ended(got)` then, with how it ended (agents.job's {channel, ended, status}).
        Where Galaxia runs no jobs, sent to Mail's agent (`_tell_agent`). -> whether it started; not if a job of the
        same `key` is running still, or there's no instance to run it in."""
        if not self._use_jobs():
            return self._tell_agent(text, said, key, instance)
        mode = os.environ.get(AGENT_ENV, "").lower()
        if mode == "off":
            self.agent_error = "The AI is off here (its agent isn't started on this platform)."
            return False
        if mode == "hold":                                  # (its tests': kept, for them to answer with its tools)
            self.held_asks.append({"text": text, "said": said, "job": True})
            return True
        got = self._agent()                                 # (Mail's own found and kept first: never a job's)
        inst = got[0] if got is not None else instance or next(iter(self.instances()), None)
        if inst is None:
            self.agent_error = "Open the Mail panel so its AI can start."
            return False
        with self._lock:
            if key in self._jobs_running:
                return False
            t = threading.Thread(target=self._run_job, args=(inst, text, said, key, ended), daemon=True,
                                 name=f"mail-job-{key}")
            self._jobs_running[key] = t
        t.start()
        return True

    def _run_job(self, inst: Here, text: str, said: dict, key: str,
                 ended: Optional[Callable[[dict], None]]) -> None:
        got: dict = {"channel": "", "ended": "failed", "status": ""}
        try:
            got = inst.agents.job(text, name=JOB_NAMES.get(said.get("kind") or "", AGENT_NAME), timeout=JOB_TIMEOUT,
                                  **said)
            self.agent_error = ""
        except GalaxiaError as exc:
            self.agent_error = f"Mail's AI couldn't be reached: {exc}"
        finally:
            with self._lock:
                self._jobs_running.pop(key, None)
                if got.get("channel") and not self._stop.is_set():
                    kept = [c for c in self.store.setting("job_agents") or [] if c != got["channel"]]
                    self.store.set_setting("job_agents", (kept + [got["channel"]])[-JOBS_KEPT:])
        if ended is not None and not self._stop.is_set():
            ended(got)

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
        """New mail in the inbox not sorted up to its newest message, queued: threads whose newest message is newer
        than when the AI started on their account (_since) -- older mail only if the user asks (sort_older) -- and
        not one already queued or out with the agent (an account's first sync while a batch was out queued that
        batch again: sorted twice)."""
        if not any(self._settings()["ai"].get(f) for f in ("summaries", "labels", "replies")):
            return
        ais = self.store.ais()
        for t in self.store.threads_with("INBOX", without=("SPAM", "TRASH"), most=FIRST_FILL):
            if t["id"] in self._queue or t["id"] in self._triaging:
                continue
            if _last(t) < self._since(t.get("account") or self.store.account_of(t["id"]) or ""):
                continue
            if not self._sorted(t, ais):
                self._queue.append(t["id"])

    def _since(self, key: str) -> float:
        """When the AI started sorting account `key`'s mail: what's newer is new mail, sorted as it comes; what's
        older, only if the user asks (sort_older). Kept from the first time it's asked -- the account's first sync,
        or the first look after an update -- so the inbox there at sign-in isn't sorted. (A sample account: 0, its
        made-up mail is all new to it.)"""
        k = f"sort_since:{key}"
        got = self.store.setting(k)
        if got is None:
            got = 0.0 if self.kind == "sample" else time.time()
            self.store.set_setting(k, got)
        return float(got)

    def _sorted(self, t: dict, ais: Optional[Dict[str, dict]] = None) -> bool:
        """Whether the AI has sorted `t` up to its newest message."""
        msgs = shown_messages(t)
        upto = msgs[-1]["id"] if msgs else ""
        got = (ais.get(t["id"]) if ais is not None else self.store.ai(t["id"])) or {}
        return bool(upto) and got.get("upto") == upto

    def _triage_due(self, now: float) -> None:
        settings = self._settings()
        if self._triaging and now - min(self._triaging.values()) >= TRIAGE_STALE:
            # (the agent never answered: its threads no longer shown as being sorted, and asked once more)
            late = [t for t in self._triaging if self._triage_tries.get(t, 0) < 2]
            self._triaging = {}
            self._queue = late + [t for t in self._queue if t not in late]
            self.tell_panels({"kind": "triaging", "threads": []})
        if not any(settings["ai"].get(f) for f in ("summaries", "labels", "replies")) or \
                not (self._queue or self._older_left > 0):
            return
        if self._triaging and now - min(self._triaging.values()) < TRIAGE_STALE:
            return
        if self._triage_at and now - self._triage_at < self.triage_every:
            return
        if not self._triage_at and now - self._started_at < self.triage_first:
            return
        batch = []
        ais = self.store.ais()
        while self._queue and len(batch) < TRIAGE_MOST:
            tid = self._queue.pop(0)
            t = self.store.thread(tid)
            if t is not None and "INBOX" in _labels(t) and not self._sorted(t, ais):
                batch.append(t)                           # (one sorted since it was queued isn't asked again)
        if len(batch) < TRIAGE_MOST and self._older_left > 0:
            batch += self._older_batch(TRIAGE_MOST - len(batch), ais, {t["id"] for t in batch})   # (after new mail)
        if not batch:
            return
        text = self._triage_message(batch)
        self._triage_at = now
        ids = [t["id"] for t in batch]
        if self._job(text, {"kind": "triage", "fields": {"count": len(batch)}}, "triage",
                     ended=lambda got: self._triage_ended(ids)):
            self._triaging = {t["id"]: now for t in batch}
            for t in batch:
                self._triage_tries[t["id"]] = self._triage_tries.get(t["id"], 0) + 1
                msgs = shown_messages(t)
                self._triage_upto[t["id"]] = msgs[-1]["id"] if msgs else ""
            self.tell_panels({"kind": "triaging", "threads": list(self._triaging)})
        else:
            self._queue = [t["id"] for t in batch] + self._queue

    def _triage_ended(self, ids: List[str]) -> None:
        """A triage job over: the threads of its batch it didn't sort taken back at once, not after TRIAGE_STALE --
        each asked once more, as an unanswered batch's are."""
        with self._lock:
            left = [t for t in ids if t in self._triaging]
            for t in left:
                self._triaging.pop(t, None)
            again = [t for t in left if self._triage_tries.get(t, 0) < 2]
            self._queue = again + [t for t in self._queue if t not in again]
        if left:
            self.tell_panels({"kind": "triaging", "threads": list(self._triaging)})

    # -- "Also sort older mail" (sort_older): a period's inbox listed (a page a tick), its unsorted threads fetched
    #    ahead (a few a tick), and sorted in the usual batches after new mail, newest first. Kept across restarts
    #    (the "older" setting: the period, the threads listed); a listing a restart cut short starts again.

    def _older(self) -> dict:
        got = self.store.setting("older") or {}
        return {"period": got.get("period") or "off", "listed": bool(got.get("listed")),
                "items": [list(x) for x in got.get("items") or []], "lists": got.get("lists") or {},
                "pages": got.get("pages") or {}, "from": int(got.get("from") or 0)}

    def _older_reset(self, period: str, tell: bool = True) -> None:
        """The older mail to sort, made again for `period` (off: none): listed from the start. What's sorted
        already stays sorted, and isn't asked again."""
        with self._lock:
            self.store.set_setting("older", {"period": period, "listed": period == "off", "items": [], "lists": {},
                                             "pages": {}, "from": 0})
            self._older_left = 0
        if tell:
            self.tell_panels({"kind": "older", "older": self.older_state()})

    def _older_step(self) -> None:
        """One tick's work on the older mail: a page of its listing, or a few of its threads fetched ahead."""
        if not self._older_began:
            self._older_began = True
            for key in self.accounts:
                self._since(key)
            self._queue_untriaged()                       # (new mail a restart left unsorted)
            st = self._older()
            if st["period"] != self._settings()["sort_older"] or not st["listed"]:
                self._older_reset(self._settings()["sort_older"], tell=False)
            self._older_count()
        if not any(self._settings()["ai"].get(f) for f in ("summaries", "labels", "replies")):
            return
        st = self._older()
        if st["period"] == "off":
            return
        if not st["listed"]:
            self._older_list(st)
        else:
            self._older_fetch(st)

    def _older_list(self, st: dict) -> None:
        """A page of each account's inbox of the period (newest first); all listed: the threads to sort, the
        accounts' taken in turn."""
        days = OLDER[st["period"]]
        query = f"newer_than:{days}d" if days > 0 else ""
        for a in self._connected():
            page = st["pages"].get(a.key, "")
            if page is None:
                continue                                  # (this account listed)
            try:
                got, nxt = a.provider.list_threads(query, ["INBOX"], OLDER_PAGE, page=page)
            except ProviderError as exc:
                self._fail(a, exc)
                return
            with self._lock:
                cur = self._older()
                if cur["period"] != st["period"] or cur["listed"] or cur["pages"].get(a.key, "") != page:
                    return                                # (the period changed meanwhile)
                cur["lists"].setdefault(a.key, []).extend(tid for tid, _ in got)
                cur["pages"][a.key] = nxt or None
                self.store.set_setting("older", cur)
                st = cur
        if any(st["pages"].get(a.key, "") is not None for a in self._connected()):
            return                                        # (more pages: the next tick)
        lists = [[(tid, key) for tid in tids] for key, tids in st["lists"].items()]
        items, seen = [], set()
        for i in range(max((len(x) for x in lists), default=0)):   # (the accounts' newest first, taken in turn)
            for x in lists:
                if i < len(x) and x[i][0] not in seen:
                    seen.add(x[i][0])
                    items.append(list(x[i]))
        with self._lock:
            if self._older()["period"] != st["period"]:
                return
            st.update(listed=True, items=items, lists={}, pages={}, **{"from": 0})
            self.store.set_setting("older", st)
        self._older_count(tell=True)

    def _older_fetch(self, st: dict) -> None:
        """The next older threads to sort, fetched where they aren't kept: OLDER_FETCH at most, OLDER_AHEAD ahead."""
        ais, ahead, fetched, gone = self.store.ais(), 0, 0, []
        for tid, key in st["items"][st["from"]:]:
            if ahead >= OLDER_AHEAD or fetched >= OLDER_FETCH:
                break
            t = self.store.thread(tid)
            if t is not None:
                if "INBOX" in _labels(t) and not self._sorted(t, ais):
                    ahead += 1
                continue
            a = self.accounts.get(key)
            if a is None or a.provider is None:
                continue
            try:
                if not self._refetch(a, tid, live=False):
                    gone.append(tid)
            except ProviderError as exc:
                self._fail(a, exc)
                break
            fetched += 1
            ahead += 1
        if gone:
            with self._lock:
                st = self._older()
                st["items"] = [x for x in st["items"] if x[0] not in gone]
                self.store.set_setting("older", st)
            self._older_count(tell=True)

    def _older_batch(self, most: int, ais: Dict[str, dict], taken: set) -> List[dict]:
        """Up to `most` older threads to sort, newest first: kept already, in the inbox, not sorted, not queued or
        out with the agent. Those no longer in the inbox leave the list; the sorted ones at its head are skipped from
        then on."""
        with self._lock:
            out, dropped = self._older_take(most, ais, taken)
        if dropped:
            self._older_count(tell=True)                  # (fewer to sort: how far it is, said again)
        return out

    def _older_take(self, most: int, ais: Dict[str, dict], taken: set) -> Tuple[List[dict], bool]:
        st = self._older()
        out: List[dict] = []
        gone: List[str] = []
        head = True
        for i in range(st["from"], len(st["items"])):
            if len(out) >= most:
                break
            tid = st["items"][i][0]
            if tid in taken or tid in self._triaging or tid in self._queue:
                head = False
                continue
            t = self.store.thread(tid)
            if t is None:
                head = False                              # (not fetched yet: _older_fetch)
                continue
            if "INBOX" not in _labels(t):
                gone.append(tid)
            elif self._sorted(t, ais):
                if head:
                    st["from"] = i + 1
            else:
                out.append(t)
                head = False
        if gone:
            st["items"] = [x for x in st["items"] if x[0] not in gone]
            st["from"] = min(st["from"], len(st["items"]))
        self.store.set_setting("older", st)
        return out, bool(gone)

    def _older_count(self, tell: bool = False) -> dict:
        """How far the older mail is: {total, done} (each listed thread sorted up to its newest message, or sorted
        and not kept to say otherwise), and _older_left."""
        st, ais = self._older(), self.store.ais()
        done = 0
        for tid, _ in st["items"]:
            if tid in ais:
                t = self.store.thread(tid)
                done += t is None or self._sorted(t, ais)
        self._older_left = len(st["items"]) - done if st["listed"] and st["period"] != "off" else 0
        got = {"total": len(st["items"]), "done": done}
        if tell:
            self.tell_panels({"kind": "older", "older": self.older_state(got)})
        return got

    def older_state(self, counted: Optional[dict] = None) -> dict:
        """What the panel says of the older mail: {period, listing, total, done, requests} (requests: the AI's, one
        per TRIAGE_MOST threads left)."""
        st = self._older()
        if counted is None and st["listed"] and not self._older_began:
            counted = self._older_count()
        c = counted or ({"total": len(st["items"]), "done": len(st["items"]) - self._older_left} if st["listed"]
                        else {"total": 0, "done": 0})
        left = max(0, c["total"] - c["done"])
        return {"period": st["period"], "listing": not st["listed"], "total": c["total"], "done": c["done"],
                "requests": -(-left // TRIAGE_MOST)}

    def _triage_message(self, batch: List[dict]) -> str:
        s = self._settings()
        want = [w for w, on in (("split", s["ai"].get("labels")), ("marks", s["ai"].get("labels")),
                                ("summary", s["ai"].get("summaries")), ("replies", s["ai"].get("replies"))) if on]
        custom = ", ".join(f"{x['id']} ({x['name']})" for x in s["splits"])
        if self.many():
            where = "inboxes (" + ", ".join(f"{self.shown_name(k)}: {self._me(k)}" if self.meta(k).get("label") else
                                            self._me(k) for k in self.accounts) + "; each thread says its account)"
        else:
            where = f"inbox ({self._me() or 'their address'})"
        parts = [f"(Mail · triage: {len(batch)} new thread{'s' if len(batch) != 1 else ''} to sort)", "",
                 f"Sort these threads from the user's {where}. For each, decide:"]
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
        parts += ["", "The threads (newest message last; quoted text left out, links cut to their address; automated "
                  "mail only its newest message, shortened). " + QUOTED, ""]
        mine = self._mine()
        for t in batch:
            msgs = shown_messages(t)
            acct = f" (account {self._me(t.get('account') or '')})" if self.many() else ""
            bulk = automated(t, mine)
            parts.append(f"### thread {t['id']}{acct}: {_line(msgs[0].get('subject') if msgs else '')}" +
                         ("  [automated]" if bulk else ""))
            for m in msgs[-1:] if bulk else msgs[-3:]:
                parts.append(self._quote(m, TRIAGE_BULK if bulk else TRIAGE_CHARS, mine, bulk))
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
            last = msgs[-1]["id"] if msgs else ""
            asked = self._triage_upto.pop(tid, "")
            upto = asked if asked and any(m["id"] == asked for m in msgs) else last
            self.store.put_ai(tid, split=split or None, marks=marks, summary=summary or None, replies=replies,
                              upto=upto)                  # (mail newer than what it was shown: still to sort)
            self._triaging.pop(tid, None)
            if upto == last and tid in self._queue:
                self._queue.remove(tid)                   # (sorted: not asked again)
            done.append(tid)
            if settings["ai"].get("labels") and split == "important" and was.get("split") != "important" and msgs:
                last = msgs[-1]
                if (last.get("from") or {}).get("address", "").lower() not in self._mine() and \
                        time.time() - (last.get("date") or 0) < NOTIFY_FRESH:
                    self._notify_new(t, last)
                if settings["tell_agents"] == "important":
                    self._tell_new(t, last)
        if unknown and not done:
            raise Invalid(f"mail_triage: no thread {', '.join(unknown)}")
        if self._older()["period"] != "off":
            self._older_count(tell=True)
        self.tell_panels({"kind": "threads", "rows": self.rows(self.store.threads(done)), "counts": self.counts(),
                          "triaged": done})
        return f"Sorted {len(done)} thread{'s' if len(done) != 1 else ''}." + \
            (f" Not found: {', '.join(unknown)}." if unknown else "")

    def _quote(self, m: dict, most: int, mine: Optional[set] = None, bulk: bool = False) -> str:
        """One message as a prompt quotes it: who and when, then its own words (for_agent: no quoted reply, links
        cut to their address, no invisible characters, signature or menus; at most `most` characters) between <email>
        and </email>. `bulk`: automated mail, its boilerplate out too."""
        mine = self._mine() if mine is None else mine
        frm = m.get("from") or {}
        who = "the user" if frm.get("address", "").lower() in mine else _who(frm)
        body = for_agent(_unquoted(m.get("text") or ""), most, bulk=bulk)
        return f"From {who}, {_when(m.get('date'))}:\n" + quoted(body)

    def _voice(self, key: str = "", skip: str = "", to: Iterable[str] = ()) -> str:
        """A few of the user's own messages (from account `key`, if it has some), for the agent to write as they
        do: at most VOICE_MOST, each VOICE_CHARS long, those to the same people (`to`) first -- never one of thread
        `skip`, the one being answered, which the agent is shown already."""
        mine = self._mine()
        want = {str(a).lower() for a in to} - mine
        threads = self.store.threads_with("SENT", most=40, account=key or None) if key else []
        same: List[str] = []
        other: List[str] = []
        for t in threads or self.store.threads_with("SENT", most=40):
            if skip and t["id"] == skip:
                continue
            for m in reversed(shown_messages(t)):
                if (m.get("from") or {}).get("address", "").lower() not in mine:
                    continue
                body = for_agent(_unquoted(m.get("text") or ""), menus=False)
                if not VOICE_CHARS[0] < len(body) < VOICE_CHARS[1] or body in same or body in other:
                    continue
                them = {p.get("address", "").lower() for p in (m.get("to") or []) + (m.get("cc") or [])}
                (same if want and want & them else other).append(body)
            if len(same) >= VOICE_MOST:
                break
        return "\n".join(quoted(b) for b in (same + other)[:VOICE_MOST])

    def _own_name(self, a: Account, address: str) -> str:
        """The user's own name on their mail from `address` (one of account `a`'s): its send-as display name, else
        the name on their sent mail from it, else the account's (Google's) -- never the label they gave the account."""
        address = (address or "").lower()
        got = next((x.get("name") for x in a.send_as if (x.get("address") or "").lower() == address and x.get("name")),
                   "")
        if got:
            return got
        for t in self.store.threads_with("SENT", most=20, account=a.key):
            for m in shown_messages(t):
                frm = m.get("from") or {}
                if (frm.get("address") or "").lower() == address and frm.get("name"):
                    return frm["name"]
        return self.meta(a.key).get("name") or ""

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
        fields = {"what": what[:80], **({"words": instruction} if instruction else {})}  # (1.16) what they typed, whole
        if not self._tell_agent(text, {"kind": "write", "fields": fields}, instance=here):
            self.store.answer(a["id"], {"error": self.agent_error}, status="failed")
            raise Refused(self.agent_error or "Mail's AI couldn't be reached.")
        return {"request": a["id"]}

    def _write_message(self, rid: str, compose: dict, instruction: str, change: str) -> str:
        what = instruction or change
        try:
            a, sender = self._sender(compose)
            key, address = a.key, sender["address"]
            name = self._own_name(a, address)
            user = f"The user is {name}, writing from {address}." if name else f"The user writes from {address}."
        except GalaxiaError:
            key, user = "", ""
        parts = [f"(Mail · write: {what[:80]})", "", f"Write an email in the user's voice. {user}".rstrip()]
        tid = str(compose.get("thread") or "")
        t = self.store.thread(tid) if tid else None
        mine = self._mine()
        if t is not None:
            parts += ["", "It answers this thread (newest last). " + QUOTED]
            for m in shown_messages(t)[-4:]:
                parts.append(self._quote(m, WRITE_CHARS, mine))
        to = ", ".join(_who(p) for p in mime.addresses(compose.get("to")))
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
        them = [p["address"] for p in mime.addresses(compose.get("to")) + mime.addresses(compose.get("cc"))]
        if not them and t is not None:
            them = [(m.get("from") or {}).get("address", "") for m in shown_messages(t)]
        voice = self._voice(key, skip=tid, to=them)
        if voice:
            parts += [""] + ([] if t is not None else [QUOTED]) + \
                ["How the user writes (a few of their sent messages):", voice]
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
        accts = (" They have " + str(len(self.accounts)) + " accounts (" + ", ".join(self._me(k) for k in self.accounts)
                 + "); mail_search and mail_read cover them all.") if self.many() else ""
        text = (f"(Mail · ask: {question[:80]})\n\nThe user asks about their mail: {question}{accts}\n\n"
                "Find the answer with mail_search (Gmail's search syntax) and mail_read. Then call mail_answer once "
                f"with request \"{a['id']}\", the answer in a few sentences (plain, concrete: dates, times, amounts, "
                "who), and `threads`: the ids of the threads it comes from. If the mail doesn't say, answer that. "
                "Don't change, label or draft anything.")
        here = self.galaxia.at(instance) if instance else None
        if not self._tell_agent(text, {"kind": "ask", "fields": {"question": question[:80], "words": question}},
                                instance=here):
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
        subject = _line((msgs[0].get("subject") if msgs else "") or "(no subject)")
        acct = f" (their account {self._me(t.get('account') or '')})" if self.many() else ""
        to = last.get("to") or []
        text = (f"(Mail · follow-up: {subject[:80]})\n\nThe user wrote in thread {tid}{acct} and no one has replied "
                f"in {_days(r['days'])}. {QUOTED}\n\nTheir last message, to "
                f"{', '.join(_who(p) for p in to)}:\n"
                f"{quoted(for_agent(_unquoted(last.get('text') or ''), WRITE_CHARS, menus=False))}\n\n"
                f"Draft a short, friendly follow-up in the user's voice with mail_draft (kind \"reply\", thread "
                f"\"{tid}\"). It waits for the user to send. Don't send or change anything else.")
        voice = self._voice(t.get("account") or "", skip=tid, to=[p.get("address", "") for p in to])
        if voice:
            text += "\n\nHow the user writes (a few of their sent messages):\n" + voice
        self._job(text, {"kind": "followup", "fields": {"subject": subject[:80]}}, f"followup:{tid}")

    # -- agents' tools

    def tool(self, answer: Callable[[], object]) -> ToolResult:
        try:
            got = answer()
        except GalaxiaError as exc:
            return ToolResult.error(str(exc))
        except ProviderError as exc:
            return ToolResult.error(f"Gmail: {exc}")
        return got if isinstance(got, ToolResult) else ToolResult.text(str(got))

    def _ready(self) -> None:
        if not self._connected() and not self.store.all_ids():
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
        try:
            self._refetch_any(ref)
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

    def _accounts_line(self) -> str:
        return "The user's accounts: " + "; ".join(
            f"{self._me(k)}" + (f" (\"{self.meta(k)['label']}\")" if self.meta(k).get("label") else "") +
            (", the default" if k == self.default_key() else "") +
            ({"expired": ", signed out", "offline": ", offline", "error": ", failing"}.get(a.status, ""))
            for k, a in self.accounts.items()) + ". Name one as `account` to keep to it."

    def read_tool(self, instance: Optional[Instance], args: dict):
        self._ready()
        if args.get("attachment"):
            return self.attachment_tool(str(args["attachment"]))
        ref = args.get("thread") or args.get("id")
        keys = self._scope(args.get("account"))
        if not ref:
            lines = [self._view_line(instance)]
            if self.many():
                lines.append(self._accounts_line())
            if keys is not None:
                lines.append(f"The inbox of {self._me(keys[0])}, by split, newest first:")
            else:
                lines.append(f"The user's {'inboxes, together' if self.many() else 'inbox'} "
                             f"({', '.join(self._me(k) for k in self.accounts)}), by split, newest first:")
            ais = self.store.ais()
            inbox = self.store.threads_with("INBOX", without=("SPAM", "TRASH"), most=400, account=keys)
            for sid, name in [(s["id"], s["name"]) for s in self.splits()]:
                these = [t for t in inbox if self.split_of(t, ais.get(t["id"])) == sid]
                if not these:
                    continue
                lines.append(f"\n{name} ({len(these)}):")
                for r in self.rows(these[:8]):
                    lines.append(self._row_line(r))
            drafts = [d for d in self.store.drafts() if keys is None or
                      (d["data"].get("account") or self.default_key()) in keys]
            if drafts:
                lines.append("\nDrafts waiting for the user to send:")
                lines += [f"- {d['id']}: \"{d['data'].get('subject') or ''}\" to "
                          f"{', '.join(mime.said(p) for p in d['data'].get('to') or [])}" +
                          (f", from {d['data'].get('from')}" if self.many() and d["data"].get("from") else "")
                          for d in drafts]
            return "\n".join(lines)
        tid = self._thread_ref(str(ref), instance)
        t = self.store.thread(tid)
        return self._thread_text(t, focus=str(ref) if str(ref) != tid else "")

    def _row_line(self, r: dict) -> str:
        bits = [f"- [thread {r['id']}] {_when(r['last'])} · {', '.join(r['who'])} · \"{r['subject']}\""]
        if self.many():
            bits.append(f"(account {self._me(r.get('account') or '')})")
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
        if self.many():
            key = t.get("account") or ""
            a = self.accounts.get(key)
            head += f"\nAccount: {self._me(key)}" + (f"; a reply goes from {self._reply_from(a, t)}" if a else "")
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
        keys = self._scope(args.get("account"))
        if self._connected(keys):
            threads = self._fill_all(keys, q, most=most)
        else:
            threads = self.store.find_text(q, most, account=keys)
        where = f" in {self._me(keys[0])}" if keys is not None and self.many() else \
            " across every account" if self.many() else ""
        if not threads:
            return f"No mail matches {q!r}{where}."
        return f"{len(threads)} thread{'s' if len(threads) != 1 else ''} match {q!r}{where}, newest first (read one " \
               "with mail_read):\n" + "\n".join(self._row_line(r) for r in self.rows(threads))

    def draft_tool(self, instance: Instance, args: dict, caller: Caller) -> str:
        self._ready()
        text = args.get("text")
        if not isinstance(text, str) or not text.strip():
            raise Invalid("mail_draft: the email's `text`")
        if not self._connected():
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
            if args.get("account") and not c.get("thread"):
                a, sender = self._sender({"from": str(args["account"])} if "@" in str(args["account"]) else
                                         {"account": self.find_account(args["account"]).key})
                if d.get("gmail_id") and c.get("account") != a.key:
                    self.delete_draft(d["gmail_id"], c.get("account") or "", quiet=True)
                    self.store.set_draft(d["id"], gmail_id="")
                c["account"], c["from"] = a.key, sender["address"]
            d = self.store.set_draft(d["id"], data=c)
            self._gmail_draft(d)
        else:
            kind = str(args.get("kind") or ("reply" if args.get("thread") else "new"))
            if kind not in ("new", "reply", "reply_all", "forward"):
                raise Invalid("kind: new, reply, reply_all or forward")
            c = self._draft_compose_for(kind, args, instance, text)
            why = "follow-up" if self._is_mails(instance, caller.channel) and kind == "reply" else ""
            d = self.store.draft(c, kind, c.get("thread") or "", caller.channel or "", name,
                                 instance.gatherer if instance else "", why)
            self._gmail_draft(d)
        d = self.store.get_draft(d["id"])
        self._record("mail.drafted", {"draft": d["id"], "thread": d["thread"] or None,
                                      "subject": d["data"].get("subject") or ""},
                     instance.gatherer if instance else "", caller.channel)
        self.tell_panels({"kind": "draft", "draft": self._shown(d), "counts": self.counts()})
        frm = d["data"].get("from") or ""
        sends = f" It will go from {frm}" + (f" (the account {self._me(d['data'].get('account'))})"
                                             if frm != self._me(d["data"].get("account") or "") else "") + "." \
            if frm else ""
        return (f"Draft {d['id']} (\"{d['data'].get('subject') or ''}\", to "
                f"{', '.join(mime.said(p) for p in d['data'].get('to') or []) or 'no one yet'}) is waiting in the "
                f"Mail panel and in Gmail's Drafts.{sends} Nothing was sent: the user sends it, edits it or discards "
                "it, and you will be told which.")

    def _own_channels(self, here: Optional[Here]) -> set:
        """Mail's own agents: the one kept as Mail's, its jobs' (the setting "job_agents"), and -- `here` given -- every
        agent the platform says is the instance's own (agents.list's `own`, 1.18: a job running among them). What Mail
        tells agents of the mailbox is never told to these: they are Mail's AI."""
        mine = {self._agent_channel(), *(self.store.setting("job_agents") or [])} - {""}
        if here is not None:
            try:
                mine |= {str(r["channel"]) for r in here.agents.list() if r.get("own") and r.get("channel")}
            except GalaxiaError:
                pass
        return mine

    def _is_mails(self, instance: Optional[Instance], channel: Optional[str]) -> bool:
        """Whether agent `channel` is Mail's AI: its own agent, or one of its jobs' (`_own_channels`)."""
        if not channel:
            return False
        if channel in {self._agent_channel(), *(self.store.setting("job_agents") or [])}:
            return True
        return instance is not None and channel in self._own_channels(self.galaxia.at(instance))

    def _caller_name(self, instance: Optional[Instance], caller: Caller) -> str:
        if self._is_mails(instance, caller.channel):
            return "Mail's AI"
        try:
            for a in self.galaxia.at(instance).agents.list():
                if a.get("channel") == caller.channel:
                    return a.get("name") or "an agent"
        except (GalaxiaError, AttributeError):
            pass
        return "an agent"

    def _draft_compose_for(self, kind: str, args: dict, instance: Optional[Instance], text: str) -> dict:
        """An agent's draft as the compose box takes it, with the account it goes from: a reply's (or a forward's)
        thread's, from the address the thread was sent to; a new message's the named account (or address it sends
        from), else the default."""
        c: Dict[str, object] = {"to": mime.addresses(args.get("to")), "cc": mime.addresses(args.get("cc")),
                                "bcc": mime.addresses(args.get("bcc")), "subject": str(args.get("subject") or ""),
                                "text": text.strip(), "html": ""}
        if kind == "new":
            ref = str(args.get("account") or "").strip()
            if "@" in ref:
                a, sender = self._sender({"from": ref})
            else:
                a, sender = self._sender({"account": self.find_account(ref).key})
            c["account"], c["from"] = a.key, sender["address"]
            return c
        tid = self._thread_ref(str(args.get("thread") or ""), instance)
        t = self.store.thread(tid)
        a = self.accounts.get(t.get("account") or "") or self.accounts.get(self.default_key())
        c["account"], c["from"] = a.key, self._reply_from(a, t)
        msgs = shown_messages(t)
        mine = self._mine()
        inbound = [m for m in msgs if (m.get("from") or {}).get("address", "").lower() not in mine]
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
            seen = {p["address"] for p in c["to"]} | mine
            extra = []
            for p in (last.get("to") or []) + (last.get("cc") or []):
                if p["address"] not in seen:
                    seen.add(p["address"])
                    extra.append(p)
            c["cc"] = extra
        return c

    def _gmail_draft(self, d: dict) -> None:
        """An agent's draft kept in its account's Gmail Drafts too (made, or replaced)."""
        c = d["data"]
        try:
            a, sender = self._sender(c)
        except GalaxiaError:
            return
        if a.provider is None:
            return
        try:
            raw = mime.build({**c, "to": [p for p in mime.addresses(c.get("to")) if mime.VALID.match(p["address"])]},
                             sender)
            got = a.provider.save_draft(raw, self._in_thread(a, c.get("thread") or ""), d.get("gmail_id") or "")
            self.store.set_draft(d["id"], gmail_id=got["id"])
            a.drafts_cache = None
        except ProviderError as exc:
            self._fail(a, exc)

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
        keys = self._scope(args.get("account"))
        for r in refs:
            tid = self._thread_ref(str(r), instance)
            if keys is not None and self.store.account_of(tid) not in keys:
                raise Invalid(f"mail_label: thread {tid} isn't in {self._me(keys[0])}")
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
        if self.accounts:
            out["signature"] = self.meta(self.default_key()).get("signature") or ""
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
        if "sort_older" in ask:
            if ask["sort_older"] not in OLDER:
                raise Invalid(f"sort_older: one of {', '.join(OLDER)}")
            older = ask["sort_older"] != s["sort_older"]
            s["sort_older"] = ask["sort_older"]
        if "undo_seconds" in ask:
            if ask["undo_seconds"] not in UNDO_CHOICES:
                raise Invalid(f"undo_seconds: one of {', '.join(map(str, UNDO_CHOICES))}")
            s["undo_seconds"] = ask["undo_seconds"]
        if "signature" in ask:                            # (the default account's)
            s["signature"] = str(ask["signature"])[:2000]
            if self.accounts:
                self._update_meta(self.default_key(), signature=s["signature"])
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
        if "sort_older" in ask and older:
            self._older_reset(s["sort_older"])            # (listed again for the new period; what's sorted stays)
        if "splits" in ask:
            try:
                with self._sync_lock:
                    self._fill_query_splits()
            except ProviderError:
                pass
            self.kick()                                  # (the census's own splits made again, when it has any)
        self.tell_panels({"kind": "settings", "settings": s, "splits": self.splits(), "counts": self.counts()})
        return s

    # -- the sample mailbox, for trying the app: a message arriving

    def sample_deliver(self, ask: dict) -> dict:
        """A made-up message arriving in a sample account (`account`: its key, address or name; else the default)."""
        a = self.find_account(ask.get("account")) if self.accounts else None
        if self.kind != "sample" or a is None or not hasattr(a.provider, "deliver"):
            raise Refused("Only the sample mailbox takes made-up mail.")
        from galaxia_mail.providers.sample import P
        who = P.get(str(ask.get("from") or "maya"), P["maya"])
        got = a.provider.deliver(who, str(ask.get("subject") or "Quick question"),
                                 str(ask.get("text") or "Do you have a minute today?"),
                                 thread_id=str(ask.get("thread") or ""))
        self.kick()
        return got

    def sample_offline(self, ask: dict) -> None:
        """The sample accounts -- or `account` (its key, address or name) -- out of reach (`offline`, true unless said
        false), as Gmail is when the network drops, until said false: the panel's browser tests see an account go
        offline and come back. Synced at once."""
        if self.kind != "sample":
            raise Refused("Only the sample mailbox goes offline on request.")
        one = self.find_account(ask.get("account")) if ask.get("account") else None
        if ask.get("account") and one is None:
            raise Invalid("Which account?")
        for a in [one] if one else list(self.accounts.values()):
            if hasattr(a.provider, "offline"):
                a.provider.offline = ask.get("offline", True) is not False
                a.last_try = 0.0                   # (tried again at once, not after RETRY_EVERY)
        self.kick()

    def sample_reset(self) -> None:
        """The sample accounts made again -- work and personal, each as first made -- and everything Mail kept of
        them forgotten: its browser tests start each from the same mailboxes."""
        if self.kind != "sample":
            raise Refused("Only the sample mailbox is made again.")
        from galaxia_mail.providers.sample import Sample
        with self._sync_lock:
            with self._lock:
                for t in self._send_timers.values():
                    t.cancel()
                self._send_timers.clear()
                self._queue, self._triaging, self._triage_at = [], {}, 0.0
                self._triage_upto = {}
                self._older_began, self._older_left = False, 0
                for a in self.accounts.values():
                    if a.provider is not None:
                        if hasattr(a.provider, "forget"):
                            a.provider.forget()
                        a.provider.close()
                self.accounts = {}
                for table in ("threads", "ai", "snoozes", "reminders", "outbox", "drafts", "contacts", "searches",
                              "images_ok", "activity", "asks", "told", "settings", "census"):
                    self.store._do(f"DELETE FROM {table}")
                metas = self._sample_metas()
                self._save_metas(metas)
                self.store.set_setting("accounts_made", True)
                self.store.set_setting("default_account", metas[0]["key"])
                for meta in metas:
                    p = Sample(self.folder, box=meta["box"])
                    p.reset()
                    self.accounts[meta["key"]] = Account(meta["key"], p)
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


def _all_labels(t: Optional[dict]) -> set:
    """Every label on a thread's messages, its drafts' too (a thread not kept: none)."""
    return set().union(*[set(m.get("labels") or []) for m in (t or {}).get("messages") or []]) if t else set()


def _last(t: dict) -> float:
    return max((m.get("date") or 0 for m in shown_messages(t) or t.get("messages") or []), default=0)


ATTRIBUTION = re.compile(r"(?i)^(?:on\b.{4,300}\bwrote|le\b.{4,300}\ba écrit|am\b.{4,300}\bschrieb|"
                         r"el\b.{4,300}\bescribió)\s*:$")


def _unquoted(text: str) -> str:
    """A message's own words: quoted lines (> ...) and the "On ... wrote:" before them left out -- on one line, or
    wrapped over two or three ("On Tue, Dec 1, 2026 at 10:02 AM Name <" / "name@example.com> wrote:")."""
    out: List[str] = []
    for ln in (text or "").splitlines():
        if ln.lstrip().startswith(">"):
            _drop_attribution(out)
            continue
        out.append(ln)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def _drop_attribution(out: List[str]) -> None:
    """The "On <when>, <who> wrote:" that `out` ends with (blank lines after it aside), taken out: quoted text
    follows it."""
    end = len(out)
    while end and not out[end - 1].strip():
        end -= 1
    for n in (1, 2, 3):
        if end - n < 0:
            return
        if ATTRIBUTION.match(" ".join(x.strip() for x in out[end - n:end])):
            del out[end - n:]
            return


def _line(text: str) -> str:
    """Text for one line of a prompt (a subject, a name): its whitespace, newlines too, made single spaces."""
    return " ".join(str(text or "").split())


def _who(p: Dict[str, str]) -> str:
    """A person for a prompt: "Tomás Rivera <tomas@example.com>" (mime.said is a header's: a name that isn't ASCII
    comes out encoded there, "=?utf-8?q?Tom=C3=A1s...")."""
    name, address = _line((p or {}).get("name")), (p or {}).get("address") or ""
    return f"{name} <{address}>" if name else address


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


def _remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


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
