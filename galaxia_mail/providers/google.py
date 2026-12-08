"""Gmail, through its REST API (https://gmail.googleapis.com/gmail/v1), signed in with the user's own OAuth client
(type "Desktop app"): a loopback sign-in with PKCE, run by the backend (`SignIn`), the refresh token kept in the app's
data folder. The calls are made with google-auth's AuthorizedSession, which refreshes the access token by itself.

GALAXIA_MAIL_GOOGLE_API names another base URL (the app's tests: their fake Gmail); the client's own token_uri says
where tokens are refreshed."""

import http.server
import json
import os
import secrets
import socket
import threading
import time
import urllib.parse
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from galaxia_mail.google_home import granted
from galaxia_mail.mime import b64url, b64url_decode, parse_gmail
from galaxia_mail.providers.base import AuthExpired, HistoryGone, NotFoundError, Offline, Provider, ProviderError

SCOPES = ["https://www.googleapis.com/auth/gmail.modify", "https://www.googleapis.com/auth/gmail.compose",
          "https://www.googleapis.com/auth/gmail.send"]
API = "https://gmail.googleapis.com/gmail/v1/users/me/"
API_ENV = "GALAXIA_MAIL_GOOGLE_API"
SIGN_IN_FOR = 600.0         # seconds a sign-in waits for Google's answer
TIMEOUT = 30.0


def available() -> bool:
    try:
        import google.auth  # noqa: F401
        import google_auth_oauthlib  # noqa: F401
        return True
    except ImportError:
        return False


def client_config(text: str) -> dict:
    """The OAuth client JSON the user pasted (Google Cloud's download for a "Desktop app" client), checked."""
    try:
        got = json.loads(text)
    except ValueError:
        raise ValueError("That isn't the client's JSON: paste the whole file you downloaded.") from None
    if not isinstance(got, dict):
        raise ValueError("That isn't the client's JSON: paste the whole file you downloaded.")
    if "web" in got and "installed" not in got:
        raise ValueError("This is a \"Web application\" client. Create one of type \"Desktop app\" instead.")
    inst = got.get("installed")
    if not isinstance(inst, dict) or not inst.get("client_id") or not inst.get("client_secret"):
        raise ValueError("The JSON has no Desktop app client (its \"installed\" part, with client_id and "
                         "client_secret).")
    inst.setdefault("auth_uri", "https://accounts.google.com/o/oauth2/auth")
    inst.setdefault("token_uri", "https://oauth2.googleapis.com/token")
    inst.setdefault("redirect_uris", ["http://localhost"])
    return {"installed": inst}


def credentials(kept: dict):
    """google-auth's Credentials from what credentials.json keeps."""
    from google.oauth2.credentials import Credentials
    inst = kept["client"]["installed"]
    creds = Credentials(token=kept.get("token") or None, refresh_token=kept.get("refresh_token"),
                        token_uri=inst["token_uri"], client_id=inst["client_id"],
                        client_secret=inst["client_secret"], scopes=kept.get("scopes") or SCOPES)
    if kept.get("expiry"):
        import datetime
        creds.expiry = datetime.datetime.fromtimestamp(kept["expiry"], datetime.timezone.utc).replace(tzinfo=None)
    return creds


def kept_of(creds, client: dict) -> dict:
    """What credentials.json keeps of `creds`."""
    expiry = None
    if getattr(creds, "expiry", None):
        import calendar
        expiry = calendar.timegm(creds.expiry.timetuple())
    return {"client": client, "refresh_token": creds.refresh_token, "token": creds.token, "expiry": expiry,
            "scopes": list(creds.scopes or SCOPES)}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class SignIn:
    """One sign-in: a listener on 127.0.0.1:<free port> for Google's redirect, the consent page's URL to open, and
    `done(kept, error)` called once -- with what to keep (its `scopes`: what Google granted), or why it failed.
    `scopes`: what it asks for (every app's: google_home.py); `hint`: the account Google offers first."""

    def __init__(self, client: dict, done: Callable[[Optional[dict], str], None], scopes: List[str] = SCOPES,
                 hint: str = ""):
        from google_auth_oauthlib.flow import Flow
        self.client, self.done, self.finished = client, done, False
        self.scopes = list(scopes)
        self.port = _free_port()
        self.redirect = f"http://127.0.0.1:{self.port}/"
        self.flow = Flow.from_client_config(client, scopes=scopes, redirect_uri=self.redirect,
                                            autogenerate_code_verifier=True)
        more = {"login_hint": hint} if hint else {}
        self.url, self.state = self.flow.authorization_url(access_type="offline", prompt="consent",
                                                           include_granted_scopes="true", **more)
        me = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
                if "code" not in q and "error" not in q:
                    self.send_response(404)
                    self.end_headers()
                    return
                ok, said = me._answer(q)
                body = _PAGE.format(title="Signed in to Mail" if ok else "Mail couldn't sign in",
                                    text=said).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                if me.finished:                     # (a stray request, as one with the wrong state, leaves it waiting)
                    threading.Thread(target=me.stop, daemon=True).start()

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, name="mail-sign-in", daemon=True)
        self.thread.start()
        self.timer = threading.Timer(SIGN_IN_FOR, self._timeout)
        self.timer.daemon = True
        self.timer.start()

    def _answer(self, q: dict) -> Tuple[bool, str]:
        if self.finished:
            return False, "This sign-in has already finished. Go back to the Mail panel."
        if q.get("state") != self.state:
            return False, "The sign-in's state didn't match. Start again from the Mail panel."
        if q.get("error"):
            self._finish(None, "Google said: " + q["error"].replace("_", " "))
            return False, "Google didn't sign you in. You can close this tab and try again from the Mail panel."
        os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")   # (Google may grant more scopes, or fewer)
        try:
            self.flow.fetch_token(code=q["code"])
        except Exception as exc:            # (oauthlib's and requests' errors alike)
            self._finish(None, f"Google refused the sign-in: {exc}")
            return False, "Google refused the sign-in. You can close this tab and try again from the Mail panel."
        creds = self.flow.credentials
        if not creds.refresh_token:
            self._finish(None, "Google gave no refresh token. Remove Mail's access in your Google account and sign "
                               "in again.")
            return False, "Google gave no refresh token. Try again from the Mail panel."
        kept = kept_of(creds, self.client)
        kept["scopes"] = granted(self.flow, self.scopes)
        self._finish(kept, "")
        return True, "You can close this tab and go back to Galaxia."

    def _finish(self, kept: Optional[dict], error: str) -> None:
        if self.finished:
            return
        self.finished = True
        self.timer.cancel()
        try:
            self.done(kept, error)
        except Exception:
            pass

    def _timeout(self) -> None:
        self._finish(None, "The sign-in wasn't finished in time. Start it again.")
        self.stop()

    def stop(self) -> None:
        self.finished = True
        self.timer.cancel()
        try:
            self.server.shutdown()
            self.server.server_close()
        except Exception:
            pass


_PAGE = """<!doctype html><meta charset="utf-8"><title>{title}</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;display:grid;place-items:center;height:90vh;margin:0;color:#1d1d1b}}
main{{max-width:420px;text-align:center}}h1{{font-size:20px;font-weight:600}}</style>
<main><h1>{title}</h1><p>{text}</p></main>"""


class Gmail(Provider):
    name = "google"

    def __init__(self, kept: dict, on_refresh: Optional[Callable[[dict], None]] = None):
        from google.auth.transport.requests import AuthorizedSession
        self.kept = kept
        self.creds = credentials(kept)
        self.session = AuthorizedSession(self.creds)
        self.api = os.environ.get(API_ENV) or API
        if not self.api.endswith("/"):
            self.api += "/"
        self.on_refresh = on_refresh
        self._token = self.creds.token

    # -- the calls

    def _call(self, method: str, path: str, params=None, body=None, gone_ok: bool = False) -> dict:
        import google.auth.exceptions
        import requests
        try:
            r = self.session.request(method, self.api + path, params=params, json=body, timeout=TIMEOUT)
        except google.auth.exceptions.RefreshError as exc:
            raise AuthExpired(f"Google refused the sign-in: {exc}") from None
        except google.auth.exceptions.TransportError as exc:
            raise Offline(f"Google can't be reached: {exc}") from None
        except (requests.ConnectionError, requests.Timeout) as exc:
            raise Offline(f"Google can't be reached: {exc.__class__.__name__}") from None
        if self.creds.token != self._token:
            self._token = self.creds.token
            if self.on_refresh:
                try:
                    self.on_refresh(kept_of(self.creds, self.kept["client"]))
                except Exception:
                    pass
        if r.status_code == 401:
            raise AuthExpired("Google said the sign-in isn't valid any more")
        if r.status_code == 404:
            if gone_ok:
                raise HistoryGone("the change history is too old")
            raise NotFoundError(f"Gmail: not found ({path.split('?')[0]})")
        if r.status_code >= 400:
            try:
                why = r.json().get("error", {}).get("message") or r.text[:200]
            except ValueError:
                why = r.text[:200]
            raise ProviderError(f"Gmail said {r.status_code}: {why}")
        if not r.content:
            return {}
        return r.json()

    def account(self) -> Dict[str, str]:
        got = self._call("GET", "profile")
        return {"address": got.get("emailAddress", "").lower(), "name": ""}

    def send_as(self) -> List[dict]:
        got = self._call("GET", "settings/sendAs")
        out = []
        for x in got.get("sendAs") or []:
            if not x.get("sendAsEmail") or x.get("verificationStatus") not in (None, "", "accepted"):
                continue
            out.append({"address": x["sendAsEmail"].lower(), "name": x.get("displayName") or "",
                        "primary": bool(x.get("isPrimary")), "default": bool(x.get("isDefault")),
                        "signature": x.get("signature") or ""})
        return out or super().send_as()

    def labels(self) -> List[dict]:
        got = self._call("GET", "labels")
        out = []
        for lb in got.get("labels") or []:
            out.append({"id": lb["id"], "name": lb.get("name") or lb["id"], "type": lb.get("type", "user"),
                        "color": (lb.get("color") or {}).get("backgroundColor", "")})
        return out

    def create_label(self, name: str) -> dict:
        lb = self._call("POST", "labels", body={"name": name, "labelListVisibility": "labelShow",
                                                "messageListVisibility": "show"})
        return {"id": lb["id"], "name": lb.get("name", name), "type": "user", "color": ""}

    def list_threads(self, query: str = "", labels: Iterable[str] = (), most: int = 50,
                     page: str = "") -> Tuple[List[Tuple[str, str]], str]:
        params = [("maxResults", str(max(1, min(most, 500))))]
        if query:
            params.append(("q", query))
        for lb in labels:
            params.append(("labelIds", lb))
        if page:
            params.append(("pageToken", page))
        got = self._call("GET", "threads", params=params)
        return [(t["id"], str(t.get("historyId") or "")) for t in got.get("threads") or []], \
            got.get("nextPageToken") or ""

    def thread(self, tid: str) -> dict:
        got = self._call("GET", f"threads/{urllib.parse.quote(tid)}", params={"format": "full"})
        return {"id": got.get("id", tid), "history": str(got.get("historyId") or ""),
                "messages": [parse_gmail(m) for m in got.get("messages") or []]}

    def label_counts(self, ids: Iterable[str]) -> Dict[str, Dict[str, int]]:
        out = {}
        for lid in ids:
            try:
                got = self._call("GET", f"labels/{urllib.parse.quote(lid)}")
            except NotFoundError:
                continue
            out[lid] = {"total": int(got.get("threadsTotal") or 0), "unread": int(got.get("threadsUnread") or 0),
                        "messages": int(got.get("messagesTotal") or 0)}
        return out

    def cursor(self) -> str:
        return str(self._call("GET", "profile").get("historyId") or "")

    def changes(self, cursor: str) -> Tuple[List[str], str]:
        tids, page, newest = [], "", cursor
        self.touched = set()
        for _ in range(20):
            params = {"startHistoryId": cursor, "maxResults": "500"}
            if page:
                params["pageToken"] = page
            got = self._call("GET", "history", params=params, gone_ok=True)
            for h in got.get("history") or []:
                for key in ("messages", "messagesAdded", "messagesDeleted", "labelsAdded", "labelsRemoved"):
                    for item in h.get(key) or []:
                        m = item.get("message", item)
                        if m.get("threadId") and m["threadId"] not in tids:
                            tids.append(m["threadId"])
                        self.touched.update(item.get("labelIds") or [])      # (labelsAdded, labelsRemoved)
                        if key != "messages":
                            self.touched.update(m.get("labelIds") or [])
            newest = str(got.get("historyId") or newest)
            page = got.get("nextPageToken") or ""
            if not page:
                break
        return tids, newest

    def modify(self, tids: Iterable[str], add: Iterable[str] = (), remove: Iterable[str] = ()) -> None:
        body = {"addLabelIds": list(add), "removeLabelIds": list(remove)}
        for t in tids:
            self._call("POST", f"threads/{urllib.parse.quote(t)}/modify", body=body)

    def trash(self, tids: Iterable[str]) -> None:
        for t in tids:
            self._call("POST", f"threads/{urllib.parse.quote(t)}/trash")

    def untrash(self, tids: Iterable[str]) -> None:
        for t in tids:
            self._call("POST", f"threads/{urllib.parse.quote(t)}/untrash")

    def send(self, raw: bytes, thread_id: str = "") -> Dict[str, str]:
        body = {"raw": b64url(raw), **({"threadId": thread_id} if thread_id else {})}
        got = self._call("POST", "messages/send", body=body)
        return {"id": got.get("id", ""), "thread_id": got.get("threadId", "")}

    def save_draft(self, raw: bytes, thread_id: str = "", draft_id: str = "") -> Dict[str, str]:
        message = {"raw": b64url(raw), **({"threadId": thread_id} if thread_id else {})}
        if draft_id:
            got = self._call("PUT", f"drafts/{urllib.parse.quote(draft_id)}", body={"id": draft_id,
                                                                                   "message": message})
        else:
            got = self._call("POST", "drafts", body={"message": message})
        m = got.get("message") or {}
        return {"id": got.get("id", draft_id), "message_id": m.get("id", ""), "thread_id": m.get("threadId", "")}

    def delete_draft(self, draft_id: str) -> None:
        try:
            self._call("DELETE", f"drafts/{urllib.parse.quote(draft_id)}")
        except NotFoundError:
            pass

    def drafts(self) -> List[Dict[str, str]]:
        got = self._call("GET", "drafts", params={"maxResults": "100"})
        return [{"id": d["id"], "message_id": (d.get("message") or {}).get("id", ""),
                 "thread_id": (d.get("message") or {}).get("threadId", "")} for d in got.get("drafts") or []]

    def attachment(self, message_id: str, attachment_id: str) -> bytes:
        got = self._call("GET", f"messages/{urllib.parse.quote(message_id)}/attachments/"
                                f"{urllib.parse.quote(attachment_id)}")
        return b64url_decode(got.get("data") or "")

    def close(self) -> None:
        try:
            self.session.close()
        except Exception:
            pass


def nonce() -> str:
    return secrets.token_urlsafe(8)


def now() -> float:
    return time.time()
