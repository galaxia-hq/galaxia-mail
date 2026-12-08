"""A fake Google for Mail's tests: Gmail's REST API (the part the app uses) and Google's OAuth token endpoint, served
on 127.0.0.1 in the test's process -- never Google's servers. Messages are kept as Gmail's own JSON resources, made
from the RFC 5322 bytes the app sends (as Gmail makes them), so the app's parsing and building are tested both ways.

    g = FakeGoogle(); g.start()            g.api: the base URL (GALAXIA_MAIL_GOOGLE_API), g.token_uri
    g.deliver(frm, subject, text, labels)  a message arriving (a history entry, as Gmail's)
    g.expire()                             every access token refused from now on (401): the app refreshes
    g.revoke()                             the refresh token refused too (400 invalid_grant): signed out
    g.stop()                               gone: the network down
    g.add_user(address)                    another user, with a mailbox of their own (deliver(..., to=address);
                                           expire(address), revoke(address): theirs only)
    g.relabel(tid, add, remove)            a thread's labels changed elsewhere (another client: a history entry)
    g.count(label)                         Gmail's numbers for a label, as labels.get gives them (threads, unread)
    g.page_most                            the most thread ids threads.list gives a call (Gmail's: 500), smaller
                                           for a test to see the app page through them"""

import base64
import email
import email.policy
import email.utils
import http.server
import json
import threading
import time
import urllib.parse
from typing import Dict, List, Optional

CLIENT = {"installed": {"client_id": "test-client.apps.example", "client_secret": "test-secret",
                        "auth_uri": "https://accounts.example/o/oauth2/auth", "token_uri": "",
                        "redirect_uris": ["http://localhost"]}}
ME = "jordan@example.com"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class Box:
    """One user's mailbox: its messages (Gmail's JSON resources), attachments, drafts, labels, history and the
    addresses it sends from."""

    def __init__(self, me: str, prefix: str, send_as=()):
        self.me, self.prefix = me, prefix
        self.messages: Dict[str, dict] = {}
        self.atts: Dict[str, bytes] = {}
        self.drafts: Dict[str, str] = {}          # draft id -> message id
        self.labels = [{"id": x, "name": x, "type": "system"} for x in
                       ("INBOX", "SENT", "DRAFT", "SPAM", "TRASH", "STARRED", "UNREAD", "IMPORTANT",
                        "CATEGORY_PERSONAL", "CATEGORY_PROMOTIONS", "CATEGORY_UPDATES",
                        "CATEGORY_SOCIAL", "CATEGORY_FORUMS")]
        self.history: List[tuple] = []
        self.hid = 1000
        self.n = 0
        self.send_as = [{"sendAsEmail": me, "displayName": "", "isPrimary": True, "isDefault": True,
                         "verificationStatus": "accepted"}] + [
            {"sendAsEmail": x, "displayName": "", "isPrimary": False, "isDefault": False,
             "verificationStatus": "accepted"} for x in send_as]


class FakeGoogle:
    """Google for any number of users (`add_user`), each with its own mailbox, tokens and sign-in code; the first is
    ME. What the tests from before several users call (deliver, messages, drafts, labels, labels_of, expire,
    revoke...) is ME's unless a user is named."""

    def __init__(self):
        self.lock = threading.RLock()
        self.boxes: Dict[str, Box] = {ME: Box(ME, "g")}
        self.tokens: Dict[str, str] = {}          # access token -> its user
        self.refresh_tokens = {"rt-good": ME}
        self.codes = {"good-code": ME}
        self.n = 0
        self.calls: List[tuple] = []
        self.server = None
        self.revoked: List[str] = []              # refresh tokens revoked (POST /revoke), in order
        self.granting: Dict[str, List[str]] = {}  # sign-in code -> the scopes Google grants it (else Gmail's)
        self.page_most = 500

    def add_user(self, address: str, send_as=()) -> Box:
        """Another user: their refresh token is "rt-<name>", their sign-in code "code-<name>" (<name>: the address
        before the @)."""
        with self.lock:
            name = address.split("@")[0]
            box = self.boxes[address] = Box(address, "hijklmnop"[len(self.boxes) - 1], send_as)
            self.refresh_tokens[f"rt-{name}"] = address
            self.codes[f"code-{name}"] = address
            return box

    # (ME's mailbox, as the tests from before several users read it)
    @property
    def messages(self):
        return self.boxes[ME].messages

    @property
    def drafts(self):
        return self.boxes[ME].drafts

    @property
    def labels(self):
        return self.boxes[ME].labels

    # -- the test's side

    def start(self, port: int = 0) -> "FakeGoogle":
        """Listening (again: on the same `port`, the network back)."""
        me = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body=None):
                data = json.dumps(body if body is not None else {}).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _body(self):
                n = int(self.headers.get("Content-Length") or 0)
                return self.rfile.read(n) if n else b""

            def _go(self, method):
                u = urllib.parse.urlparse(self.path)
                q = urllib.parse.parse_qs(u.query)
                raw = self._body()
                if u.path == "/token":
                    code, body = me.token(dict(urllib.parse.parse_qsl(raw.decode())))
                    return self._send(code, body)
                if u.path == "/revoke":
                    tok = dict(urllib.parse.parse_qsl(raw.decode())).get("token", "")
                    with me.lock:
                        me.revoked.append(tok)
                        me.refresh_tokens.pop(tok, None)
                    return self._send(200, {})
                auth = self.headers.get("Authorization", "")
                if not auth.startswith("Bearer ") or auth[7:] not in me.tokens:
                    return self._send(401, {"error": {"code": 401, "message": "Invalid Credentials"}})
                user = me.tokens[auth[7:]]
                path = u.path.split("/gmail/v1/users/me/", 1)[-1]
                me.calls.append((method, path) if user == ME else (method, path, user))
                try:
                    code, body = me.route(method, path, q, json.loads(raw) if raw else {}, user)
                except KeyError:
                    code, body = 404, {"error": {"code": 404, "message": "Not Found"}}
                self._send(code, body)

            def do_GET(self):
                self._go("GET")

            def do_POST(self):
                self._go("POST")

            def do_PUT(self):
                self._go("PUT")

            def do_DELETE(self):
                self._go("DELETE")

        http.server.ThreadingHTTPServer.allow_reuse_address = True
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{port}"
        self.api = f"{self.base}/gmail/v1/users/me/"
        self.token_uri = f"{self.base}/token"
        return self

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    def client(self) -> dict:
        c = json.loads(json.dumps(CLIENT))
        c["installed"]["token_uri"] = self.token_uri
        return c

    def kept(self, token: Optional[str] = None, expiry: Optional[float] = None, user: str = ME) -> dict:
        """What credentials.json kept after a sign-in, before Mail had accounts: a refresh token (and an access
        token, if given). (`account`: the same, as one account's entry in today's credentials.json.)"""
        if token:
            self.tokens[token] = user
        rt = next(k for k, v in self.refresh_tokens.items() if v == user)
        return {"client": self.client(), "refresh_token": rt, "token": token, "expiry": expiry,
                "scopes": ["https://www.googleapis.com/auth/gmail.modify"]}

    def account(self, user: str = ME) -> dict:
        k = self.kept(user=user)
        return {x: k[x] for x in ("refresh_token", "token", "expiry", "scopes")}

    def expire(self, user: Optional[str] = None) -> None:
        """Access tokens refused from now on (401): `user`'s, else everyone's."""
        with self.lock:
            for t, u in list(self.tokens.items()):
                if user is None or u == user:
                    del self.tokens[t]

    def revoke(self, user: Optional[str] = None) -> None:
        """Signed out: the refresh token refused too (400 invalid_grant) -- `user`'s, else everyone's."""
        with self.lock:
            self.expire(user)
            for t, u in list(self.refresh_tokens.items()):
                if user is None or u == user:
                    del self.refresh_tokens[t]

    def _changed(self, box: Box, tid: str) -> None:
        box.hid += 1
        box.history.append((box.hid, tid))

    def put_raw(self, raw: bytes, labels: List[str], thread_id: str = "", user: str = ME) -> dict:
        with self.lock:
            box = self.boxes[user]
            box.n += 1
            mid = f"{box.prefix}{box.n:04d}"
            msg = email.message_from_bytes(raw, policy=email.policy.default)
            tid = thread_id or self._thread_of(box, msg) or f"t{box.prefix}{box.n:04d}"

            def payload(part, pid="0"):
                headers = [{"name": k, "value": str(v)} for k, v in part.items()]
                if part.is_multipart():
                    return {"partId": pid, "mimeType": part.get_content_type(), "filename": "", "headers": headers,
                            "body": {"size": 0},
                            "parts": [payload(p, f"{pid}.{i}") for i, p in enumerate(part.iter_parts())]}
                data = part.get_payload(decode=True) or b""
                name = part.get_filename() or ""
                if name:
                    aid = f"att-{mid}-{pid}"
                    box.atts[aid] = data
                    body = {"attachmentId": aid, "size": len(data)}
                else:
                    body = {"data": b64(data), "size": len(data)}
                return {"partId": pid, "mimeType": part.get_content_type(), "filename": name, "headers": headers,
                        "body": body}
            text = ""
            for part in msg.walk():
                if part.get_content_type() == "text/plain" and not part.get_filename():
                    text = part.get_content()
                    break
            date = msg.get("Date")
            ts = email.utils.parsedate_to_datetime(str(date)).timestamp() if date else time.time()
            box.messages[mid] = {"id": mid, "threadId": tid, "labelIds": list(labels),
                                 "snippet": " ".join(text.split())[:100], "internalDate": str(int(ts * 1000)),
                                 "payload": payload(msg)}
            self._changed(box, tid)
            return box.messages[mid]

    def _thread_of(self, box: Box, msg) -> str:
        refs = str(msg.get("In-Reply-To") or "").strip()
        if not refs:
            return ""
        for m in box.messages.values():
            for h in m["payload"]["headers"]:
                if h["name"].lower() == "message-id" and h["value"].strip() == refs:
                    return m["threadId"]
        return ""

    def deliver(self, frm: str, subject: str, text: str, labels=("INBOX", "UNREAD"), thread_id: str = "",
                attach: Optional[tuple] = None, html: str = "", to: str = ME, when: Optional[float] = None) -> dict:
        """A message arriving in `to`'s mailbox (ME's by default), dated now or `when`."""
        from email.message import EmailMessage
        m = EmailMessage()
        m["From"], m["To"], m["Subject"] = frm, to, subject
        m["Date"] = email.utils.formatdate(when, localtime=True)
        m["Message-ID"] = email.utils.make_msgid(domain="sender.example")
        m.set_content(text)
        if html:
            m.add_alternative(html, subtype="html")
        if attach:
            name, mime, data = attach
            main, sub = mime.split("/")
            m.add_attachment(data, maintype=main, subtype=sub, filename=name)
        user = next((u for u, b in self.boxes.items() if to in [x["sendAsEmail"] for x in b.send_as]), ME)
        return self.put_raw(m.as_bytes(), list(labels), thread_id, user)

    def thread_ids(self, user: str = ME) -> List[str]:
        return sorted({m["threadId"] for m in self.boxes[user].messages.values()})

    def labels_of(self, tid: str, user: str = ME) -> set:
        return set().union(*[set(m["labelIds"]) for m in self.boxes[user].messages.values() if m["threadId"] == tid])

    def _by_thread(self, box: Box) -> Dict[str, List[dict]]:
        out: Dict[str, List[dict]] = {}
        for m in box.messages.values():
            out.setdefault(m["threadId"], []).append(m)
        return out

    def relabel(self, tid: str, add=(), remove=(), user: str = ME) -> None:
        """A thread's labels changed elsewhere (Gmail's web page, a phone): each of its messages', and a history
        entry, as Gmail keeps one."""
        with self.lock:
            box = self.boxes[user]
            for m in box.messages.values():
                if m["threadId"] == tid:
                    m["labelIds"] = [x for x in m["labelIds"] if x not in remove]
                    m["labelIds"] += [x for x in add if x not in m["labelIds"]]
            self._changed(box, tid)

    def count(self, label: str, user: str = ME) -> dict:
        """A label's numbers as Gmail's labels.get gives them: its threads (a thread has a label when a message of
        it has), those with unread mail, and its messages."""
        with self.lock:
            box = self.boxes[user]
            threads = unread = messages = 0
            for msgs in self._by_thread(box).values():
                has = set().union(*[set(m["labelIds"]) for m in msgs])
                if label in has:
                    threads += 1
                    unread += "UNREAD" in has
                    messages += sum(label in m["labelIds"] for m in msgs)
            return {"id": label, "name": label, "threadsTotal": threads, "threadsUnread": unread,
                    "messagesTotal": messages, "messagesUnread": 0}

    # -- OAuth's token endpoint

    def token(self, form: dict):
        with self.lock:
            if form.get("grant_type") == "refresh_token":
                if form.get("refresh_token") not in self.refresh_tokens:
                    return 400, {"error": "invalid_grant", "error_description": "Token has been expired or revoked."}
                user = self.refresh_tokens[form["refresh_token"]]
            elif form.get("grant_type") == "authorization_code":
                if form.get("code") not in self.codes or not form.get("code_verifier"):
                    return 400, {"error": "invalid_grant"}
                user = self.codes[form["code"]]
            else:
                return 400, {"error": "unsupported_grant_type"}
            self.n += 1
            tok = f"at-{self.n}"
            self.tokens[tok] = user
            scopes = self.granting.get(form.get("code") or "") or [
                "https://www.googleapis.com/auth/gmail.modify", "https://www.googleapis.com/auth/gmail.compose",
                "https://www.googleapis.com/auth/gmail.send"]
            out = {"access_token": tok, "expires_in": 3600, "token_type": "Bearer", "scope": " ".join(scopes)}
            if form.get("grant_type") == "authorization_code":
                out["refresh_token"] = next(k for k, v in self.refresh_tokens.items() if v == user)
            return 200, out

    # -- Gmail

    def _thread(self, box: Box, tid: str) -> dict:
        msgs = sorted((m for m in box.messages.values() if m["threadId"] == tid), key=lambda m: int(m["internalDate"]))
        if not msgs:
            raise KeyError(tid)
        return {"id": tid, "historyId": str(box.hid), "messages": msgs}

    def _matches(self, box: Box, tid: str, q: str, labels: List[str], msgs: Optional[List[dict]] = None) -> bool:
        msgs = msgs if msgs is not None else [m for m in box.messages.values() if m["threadId"] == tid]
        has = set().union(*[set(m["labelIds"]) for m in msgs])
        if labels and not set(labels) <= has:
            return False
        words = (q or "").split()
        if not any(w in ("in:spam", "in:trash", "in:anywhere") for w in words) and has & {"SPAM", "TRASH"} \
                and not set(labels) & {"SPAM", "TRASH"}:
            return False
        for w in words:
            neg = w.startswith("-")
            w = w.lstrip("-")
            if w.startswith("in:"):
                ok = w[3:] == "anywhere" or {"draft": "DRAFT"}.get(w[3:], w[3:].upper()) in has
            elif w.startswith("from:"):
                ok = any(w[5:].lower() in h["value"].lower() for m in msgs for h in m["payload"]["headers"]
                         if h["name"].lower() == "from")
            elif w.startswith("("):
                continue
            else:
                text = " ".join(m["snippet"] + " " + " ".join(h["value"] for h in m["payload"]["headers"])
                                for m in msgs).lower()
                ok = w.lower() in text
            if ok == neg:
                return False
        return True

    def route(self, method: str, path: str, q: dict, body: dict, user: str = ME):
        with self.lock:
            box = self.boxes[user]
            parts = path.strip("/").split("/")
            one = lambda k: (q.get(k) or [""])[0]  # noqa: E731
            if path == "profile":
                return 200, {"emailAddress": user, "historyId": str(box.hid)}
            if path == "settings/sendAs":
                return 200, {"sendAs": box.send_as}
            if path == "labels" and method == "GET":
                return 200, {"labels": box.labels}
            if path == "labels" and method == "POST":
                lb = {"id": f"Label_{len(box.labels)}", "name": body["name"], "type": "user"}
                box.labels.append(lb)
                return 200, lb
            if parts[0] == "labels" and len(parts) == 2 and method == "GET":
                if not any(lb["id"] == parts[1] for lb in box.labels):
                    raise KeyError(parts[1])
                return 200, self.count(parts[1], user)
            if path == "threads" and method == "GET":
                msgs = self._by_thread(box)
                tids = [t for t in msgs if self._matches(box, t, one("q"), q.get("labelIds") or [], msgs[t])]
                tids.sort(key=lambda t: (-max(int(m["internalDate"]) for m in msgs[t]), t))
                most = min(int(one("maxResults") or 100), 500, self.page_most)
                start = int(one("pageToken") or 0)
                out = {"threads": [{"id": t, "historyId": str(box.hid)} for t in tids[start:start + most]],
                       "resultSizeEstimate": len(tids)}
                if start + most < len(tids):
                    out["nextPageToken"] = str(start + most)
                return 200, out
            if parts[0] == "threads" and len(parts) == 2:
                return 200, self._thread(box, parts[1])
            if parts[0] == "threads" and len(parts) == 3:
                tid, op = parts[1], parts[2]
                msgs = [m for m in box.messages.values() if m["threadId"] == tid]
                if not msgs:
                    raise KeyError(tid)
                for m in msgs:
                    if op == "modify":
                        m["labelIds"] = [x for x in m["labelIds"] if x not in body.get("removeLabelIds", [])]
                        m["labelIds"] += [x for x in body.get("addLabelIds", []) if x not in m["labelIds"]]
                    elif op == "trash":
                        m["labelIds"] = [x for x in m["labelIds"] if x != "INBOX"] + ["TRASH"]
                    elif op == "untrash":
                        m["labelIds"] = [x for x in m["labelIds"] if x != "TRASH"]
                self._changed(box, tid)
                return 200, self._thread(box, tid)
            if path == "history":
                since = int(one("startHistoryId"))
                if box.history and since < box.history[0][0] - 1:
                    raise KeyError("history")
                got = [{"id": str(h), "messages": [{"id": "", "threadId": t}]} for h, t in box.history if h > since]
                return 200, {"history": got, "historyId": str(box.hid)}
            if path == "messages/send":
                m = self.put_raw(unb64(body["raw"]), ["SENT"], body.get("threadId", ""), user)
                return 200, {"id": m["id"], "threadId": m["threadId"], "labelIds": m["labelIds"]}
            if parts[0] == "messages" and len(parts) == 4 and parts[2] == "attachments":
                data = box.atts[parts[3]]
                return 200, {"size": len(data), "data": b64(data)}
            if path == "drafts" and method == "GET":
                return 200, {"drafts": [{"id": d, "message": {"id": mid, "threadId": box.messages[mid]["threadId"]}}
                                        for d, mid in box.drafts.items()]}
            if path == "drafts" and method == "POST" or parts[0] == "drafts" and method == "PUT":
                msg = body["message"]
                did = parts[1] if len(parts) == 2 else f"r{box.prefix}{len(box.drafts) + 1}"
                old = box.drafts.get(did)
                tid = msg.get("threadId", "")
                if old:
                    tid = tid or box.messages[old]["threadId"]
                    del box.messages[old]
                m = self.put_raw(unb64(msg["raw"]), ["DRAFT"], tid, user)
                box.drafts[did] = m["id"]
                return 200, {"id": did, "message": {"id": m["id"], "threadId": m["threadId"]}}
            if parts[0] == "drafts" and method == "DELETE":
                mid = box.drafts.pop(parts[1])
                tid = box.messages.pop(mid)["threadId"]
                self._changed(box, tid)
                return 204, None
            raise KeyError(path)
