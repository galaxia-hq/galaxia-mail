"""A fake Google for Mail's tests: Gmail's REST API (the part the app uses) and Google's OAuth token endpoint, served
on 127.0.0.1 in the test's process -- never Google's servers. Messages are kept as Gmail's own JSON resources, made
from the RFC 5322 bytes the app sends (as Gmail makes them), so the app's parsing and building are tested both ways.

    g = FakeGoogle(); g.start()            g.api: the base URL (GALAXIA_MAIL_GOOGLE_API), g.token_uri
    g.deliver(frm, subject, text, labels)  a message arriving (a history entry, as Gmail's)
    g.expire()                             every access token refused from now on (401): the app refreshes
    g.revoke()                             the refresh token refused too (400 invalid_grant): signed out
    g.stop()                               gone: the network down"""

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


class FakeGoogle:
    def __init__(self):
        self.lock = threading.RLock()
        self.messages: Dict[str, dict] = {}
        self.atts: Dict[str, bytes] = {}
        self.drafts: Dict[str, str] = {}          # draft id -> message id
        self.labels = [{"id": x, "name": x, "type": "system"} for x in
                       ("INBOX", "SENT", "DRAFT", "SPAM", "TRASH", "STARRED", "UNREAD", "IMPORTANT",
                        "CATEGORY_PERSONAL", "CATEGORY_PROMOTIONS", "CATEGORY_UPDATES")]
        self.history: List[tuple] = []
        self.hid = 1000
        self.n = 0
        self.tokens = set()
        self.refresh_tokens = {"rt-good"}
        self.codes = {"good-code"}
        self.calls: List[tuple] = []
        self.server = None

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
                auth = self.headers.get("Authorization", "")
                if not auth.startswith("Bearer ") or auth[7:] not in me.tokens:
                    return self._send(401, {"error": {"code": 401, "message": "Invalid Credentials"}})
                path = u.path.split("/gmail/v1/users/me/", 1)[-1]
                me.calls.append((method, path))
                try:
                    code, body = me.route(method, path, q, json.loads(raw) if raw else {})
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

    def kept(self, token: Optional[str] = None, expiry: Optional[float] = None) -> dict:
        """What credentials.json keeps after a sign-in: a refresh token (and an access token, if given)."""
        if token:
            self.tokens.add(token)
        return {"client": self.client(), "refresh_token": "rt-good", "token": token, "expiry": expiry,
                "scopes": ["https://www.googleapis.com/auth/gmail.modify"]}

    def expire(self) -> None:
        with self.lock:
            self.tokens.clear()

    def revoke(self) -> None:
        with self.lock:
            self.tokens.clear()
            self.refresh_tokens.clear()

    def _changed(self, tid: str) -> None:
        self.hid += 1
        self.history.append((self.hid, tid))

    def put_raw(self, raw: bytes, labels: List[str], thread_id: str = "") -> dict:
        with self.lock:
            self.n += 1
            mid = f"g{self.n:04d}"
            msg = email.message_from_bytes(raw, policy=email.policy.default)
            tid = thread_id or self._thread_of(msg) or f"th{self.n:04d}"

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
                    self.atts[aid] = data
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
            self.messages[mid] = {"id": mid, "threadId": tid, "labelIds": list(labels), "snippet": " ".join(text.split())[:100],
                                  "internalDate": str(int(ts * 1000)), "payload": payload(msg)}
            self._changed(tid)
            return self.messages[mid]

    def _thread_of(self, msg) -> str:
        refs = str(msg.get("In-Reply-To") or "").strip()
        if not refs:
            return ""
        for m in self.messages.values():
            for h in m["payload"]["headers"]:
                if h["name"].lower() == "message-id" and h["value"].strip() == refs:
                    return m["threadId"]
        return ""

    def deliver(self, frm: str, subject: str, text: str, labels=("INBOX", "UNREAD"), thread_id: str = "",
                attach: Optional[tuple] = None, html: str = "") -> dict:
        from email.message import EmailMessage
        m = EmailMessage()
        m["From"], m["To"], m["Subject"] = frm, ME, subject
        m["Date"] = email.utils.formatdate(localtime=True)
        m["Message-ID"] = email.utils.make_msgid(domain="sender.example")
        m.set_content(text)
        if html:
            m.add_alternative(html, subtype="html")
        if attach:
            name, mime, data = attach
            main, sub = mime.split("/")
            m.add_attachment(data, maintype=main, subtype=sub, filename=name)
        return self.put_raw(m.as_bytes(), list(labels), thread_id)

    def thread_ids(self) -> List[str]:
        return sorted({m["threadId"] for m in self.messages.values()})

    def labels_of(self, tid: str) -> set:
        return set().union(*[set(m["labelIds"]) for m in self.messages.values() if m["threadId"] == tid])

    # -- OAuth's token endpoint

    def token(self, form: dict):
        with self.lock:
            if form.get("grant_type") == "refresh_token":
                if form.get("refresh_token") not in self.refresh_tokens:
                    return 400, {"error": "invalid_grant", "error_description": "Token has been expired or revoked."}
            elif form.get("grant_type") == "authorization_code":
                if form.get("code") not in self.codes or not form.get("code_verifier"):
                    return 400, {"error": "invalid_grant"}
            else:
                return 400, {"error": "unsupported_grant_type"}
            self.n += 1
            tok = f"at-{self.n}"
            self.tokens.add(tok)
            out = {"access_token": tok, "expires_in": 3600, "token_type": "Bearer",
                   "scope": " ".join(["https://www.googleapis.com/auth/gmail.modify",
                                      "https://www.googleapis.com/auth/gmail.compose",
                                      "https://www.googleapis.com/auth/gmail.send"])}
            if form.get("grant_type") == "authorization_code":
                out["refresh_token"] = "rt-good"
            return 200, out

    # -- Gmail

    def _thread(self, tid: str) -> dict:
        msgs = sorted((m for m in self.messages.values() if m["threadId"] == tid), key=lambda m: int(m["internalDate"]))
        if not msgs:
            raise KeyError(tid)
        return {"id": tid, "historyId": str(self.hid), "messages": msgs}

    def _matches(self, tid: str, q: str, labels: List[str]) -> bool:
        has = self.labels_of(tid)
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
            elif w.startswith("("):
                continue
            else:
                text = " ".join(m["snippet"] + " " + " ".join(h["value"] for h in m["payload"]["headers"])
                                for m in self.messages.values() if m["threadId"] == tid).lower()
                ok = w.lower() in text
            if ok == neg:
                return False
        return True

    def route(self, method: str, path: str, q: dict, body: dict):
        with self.lock:
            parts = path.strip("/").split("/")
            one = lambda k: (q.get(k) or [""])[0]  # noqa: E731
            if path == "profile":
                return 200, {"emailAddress": ME, "historyId": str(self.hid)}
            if path == "labels" and method == "GET":
                return 200, {"labels": self.labels}
            if path == "labels" and method == "POST":
                lb = {"id": f"Label_{len(self.labels)}", "name": body["name"], "type": "user"}
                self.labels.append(lb)
                return 200, lb
            if path == "threads" and method == "GET":
                tids = [t for t in self.thread_ids() if self._matches(t, one("q"), q.get("labelIds") or [])]
                tids.sort(key=lambda t: -max(int(m["internalDate"]) for m in self.messages.values()
                                             if m["threadId"] == t))
                most = int(one("maxResults") or 100)
                return 200, {"threads": [{"id": t, "historyId": str(self.hid)} for t in tids[:most]]}
            if parts[0] == "threads" and len(parts) == 2:
                return 200, self._thread(parts[1])
            if parts[0] == "threads" and len(parts) == 3:
                tid, op = parts[1], parts[2]
                msgs = [m for m in self.messages.values() if m["threadId"] == tid]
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
                self._changed(tid)
                return 200, self._thread(tid)
            if path == "history":
                since = int(one("startHistoryId"))
                if self.history and since < self.history[0][0] - 1:
                    raise KeyError("history")
                got = [{"id": str(h), "messages": [{"id": "", "threadId": t}]} for h, t in self.history if h > since]
                return 200, {"history": got, "historyId": str(self.hid)}
            if path == "messages/send":
                m = self.put_raw(unb64(body["raw"]), ["SENT"], body.get("threadId", ""))
                return 200, {"id": m["id"], "threadId": m["threadId"], "labelIds": m["labelIds"]}
            if parts[0] == "messages" and len(parts) == 4 and parts[2] == "attachments":
                data = self.atts[parts[3]]
                return 200, {"size": len(data), "data": b64(data)}
            if path == "drafts" and method == "GET":
                return 200, {"drafts": [{"id": d, "message": {"id": mid, "threadId": self.messages[mid]["threadId"]}}
                                        for d, mid in self.drafts.items()]}
            if path == "drafts" and method == "POST" or parts[0] == "drafts" and method == "PUT":
                msg = body["message"]
                did = parts[1] if len(parts) == 2 else f"r{len(self.drafts) + 1}"
                old = self.drafts.get(did)
                tid = msg.get("threadId", "")
                if old:
                    tid = tid or self.messages[old]["threadId"]
                    del self.messages[old]
                m = self.put_raw(unb64(msg["raw"]), ["DRAFT"], tid)
                self.drafts[did] = m["id"]
                return 200, {"id": did, "message": {"id": m["id"], "threadId": m["threadId"]}}
            if parts[0] == "drafts" and method == "DELETE":
                mid = self.drafts.pop(parts[1])
                tid = self.messages.pop(mid)["threadId"]
                self._changed(tid)
                return 204, None
            raise KeyError(path)
