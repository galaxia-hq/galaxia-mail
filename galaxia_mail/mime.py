"""Mail's messages as the app keeps them, made from Gmail's JSON and made into what Gmail sends.

A message, as every part of the app (and each provider) has it:

    {id, thread_id, labels: [...], from: {name, address}, to: [...], cc: [...], bcc: [...], reply_to: [...],
     subject, date (seconds), snippet, text, html, attachments: [{id, name, mime, size, cid, inline}],
     message_id, references, in_reply_to, list_unsubscribe}

`parse_gmail(m)` reads one of Gmail's `users.messages` resources (format=full); `build(compose, ...)` writes the RFC 5322
message Gmail's `messages.send` and `drafts.create` take (as bytes: the caller base64url-encodes it)."""

import base64
import email.utils
import html as htmllib
import re
from email.message import EmailMessage
from email.policy import SMTP
from typing import Dict, Iterable, List, Optional, Tuple

TEXT_CUT = 200_000          # the most of a body's text kept


def b64url_decode(data: str) -> bytes:
    data = data or ""
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def person(value: str) -> Dict[str, str]:
    name, address = email.utils.parseaddr(value or "")
    return {"name": name.strip().strip('"'), "address": address.strip().lower()}


def people(value: str) -> List[Dict[str, str]]:
    return [{"name": n.strip().strip('"'), "address": a.strip().lower()}
            for n, a in email.utils.getaddresses([value or ""]) if a]


def said(p: Dict[str, str]) -> str:
    """A person as a header says them: "Maya Chen <maya@example.com>"."""
    if not p:
        return ""
    return email.utils.formataddr((p.get("name") or "", p.get("address") or "")) if p.get("name") else p["address"]


def name_of(p: Optional[Dict[str, str]]) -> str:
    if not p:
        return ""
    return p.get("name") or (p.get("address") or "").split("@")[0]


def _charset(headers: Dict[str, str]) -> str:
    m = re.search(r'charset="?([\w.:-]+)"?', headers.get("content-type", ""), re.I)
    return m.group(1) if m else "utf-8"


def _decode(data: bytes, charset: str) -> str:
    try:
        return data.decode(charset or "utf-8", "replace")
    except LookupError:
        return data.decode("utf-8", "replace")


def parse_gmail(m: dict) -> dict:
    """One of Gmail's message resources (format=full) as the app keeps a message."""
    payload = m.get("payload") or {}
    headers = {h["name"].lower(): h["value"] for h in payload.get("headers") or []}
    texts: List[str] = []
    htmls: List[str] = []
    atts: List[dict] = []

    def walk(part: dict) -> None:
        ph = {h["name"].lower(): h["value"] for h in part.get("headers") or []}
        mime = (part.get("mimeType") or "").lower()
        body = part.get("body") or {}
        disp = ph.get("content-disposition", "").lower()
        name = part.get("filename") or ""
        if mime.startswith("multipart/"):
            for p in part.get("parts") or []:
                walk(p)
            return
        cid = ph.get("content-id", "").strip().strip("<>")
        if name or body.get("attachmentId") and mime not in ("text/plain", "text/html") or disp.startswith("attachment"):
            atts.append({"id": body.get("attachmentId") or "", "name": name or "attachment", "mime": mime,
                         "size": int(body.get("size") or 0), "cid": cid,
                         "inline": bool(cid) and not disp.startswith("attachment"),
                         **({"data": body["data"]} if body.get("data") and not body.get("attachmentId") else {})})
            return
        data = b64url_decode(body.get("data") or "")
        if mime == "text/plain":
            texts.append(_decode(data, _charset(ph)))
        elif mime == "text/html":
            htmls.append(_decode(data, _charset(ph)))

    walk(payload)
    date = int(m.get("internalDate") or 0) / 1000.0
    if not date and headers.get("date"):
        try:
            date = email.utils.parsedate_to_datetime(headers["date"]).timestamp()
        except (TypeError, ValueError):
            date = 0.0
    text = "\n".join(texts)[:TEXT_CUT]
    html = "\n".join(htmls)
    if not text and html:
        text = html_to_text(html)[:TEXT_CUT]
    return {
        "id": m.get("id", ""), "thread_id": m.get("threadId", ""), "labels": list(m.get("labelIds") or []),
        "from": person(headers.get("from", "")), "to": people(headers.get("to", "")),
        "cc": people(headers.get("cc", "")), "bcc": people(headers.get("bcc", "")),
        "reply_to": people(headers.get("reply-to", "")), "subject": headers.get("subject", ""),
        "date": date, "snippet": htmllib.unescape(m.get("snippet") or ""), "text": text, "html": html,
        "attachments": atts, "message_id": headers.get("message-id", ""),
        "references": headers.get("references", ""), "in_reply_to": headers.get("in-reply-to", ""),
        "list_unsubscribe": headers.get("list-unsubscribe", ""),
    }


_BLOCK = re.compile(r"</?(p|div|br|tr|li|h[1-6]|blockquote|table|section|article|ul|ol)\b[^>]*>", re.I)


def html_to_text(html: str) -> str:
    """HTML's words, for a snippet, a search or an agent: tags gone, blocks on lines of their own."""
    s = re.sub(r"(?is)<(script|style|head|title)\b.*?</\1>", " ", html or "")
    s = re.sub(r"(?i)<li\b[^>]*>", "\n- ", s)
    s = _BLOCK.sub("\n", s)
    s = re.sub(r"(?s)<[^>]+>", "", s)
    s = htmllib.unescape(s)
    s = re.sub(r"[ \t\r\f\v ]+", " ", s)
    s = re.sub(r" *\n *", "\n", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def text_to_html(text: str) -> str:
    """Plain text as simple HTML: lines kept, links linked."""
    out = []
    for para in re.split(r"\n{2,}", (text or "").strip()):
        esc = htmllib.escape(para).replace("\n", "<br>")
        esc = re.sub(r"(https?://[^\s<]+)", r'<a href="\1">\1</a>', esc)
        out.append(f"<p>{esc}</p>")
    return "".join(out)


def reply_subject(subject: str, forward: bool = False) -> str:
    s = (subject or "").strip()
    if forward:
        return s if re.match(r"(?i)^fwd?:", s) else f"Fwd: {s}"
    return s if re.match(r"(?i)^re:", s) else f"Re: {s}"


def quote_text(m: dict) -> str:
    when = email.utils.format_datetime(email.utils.localtime(_dt(m["date"]))) if m.get("date") else ""
    head = f"On {when}, {said(m.get('from') or {})} wrote:"
    body = "\n".join("> " + ln for ln in (m.get("text") or "").splitlines())
    return f"{head}\n{body}"


def forward_text(m: dict) -> str:
    rows = ["---------- Forwarded message ---------", f"From: {said(m.get('from') or {})}",
            f"Date: {email.utils.format_datetime(email.utils.localtime(_dt(m['date'])))}" if m.get("date") else "",
            f"Subject: {m.get('subject') or ''}", f"To: {', '.join(said(p) for p in m.get('to') or [])}", "",
            m.get("text") or ""]
    return "\n".join(r for r in rows if r is not None)


def _dt(ts: float):
    import datetime
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc)


def addresses(value) -> List[Dict[str, str]]:
    """Recipients as the panel or an agent gives them: a list of {name, address} or strings, or one string with
    commas."""
    if not value:
        return []
    if isinstance(value, str):
        return people(value)
    out = []
    for v in value:
        if isinstance(v, dict) and v.get("address"):
            out.append({"name": str(v.get("name") or ""), "address": str(v["address"]).strip().lower()})
        elif isinstance(v, str) and v.strip():
            out.extend(people(v))
    return out


VALID = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")


def build(compose: dict, sender: Dict[str, str], attachments: Iterable[Tuple[str, str, bytes]] = ()) -> bytes:
    """The message to send (or keep as a draft): `compose` {to, cc, bcc, subject, text, html, in_reply_to,
    references}, from `sender`, with `attachments` [(name, mime, data)]."""
    msg = EmailMessage(policy=SMTP)
    msg["From"] = said(sender)
    for k in ("to", "cc", "bcc"):
        got = addresses(compose.get(k))
        if got:
            msg[k.capitalize()] = ", ".join(said(p) for p in got)
    msg["Subject"] = compose.get("subject") or ""
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg["Message-ID"] = email.utils.make_msgid(domain=(sender.get("address") or "mail.local").split("@")[-1])
    if compose.get("in_reply_to"):
        msg["In-Reply-To"] = compose["in_reply_to"]
        refs = (compose.get("references") or "").split()
        if compose["in_reply_to"] not in refs:
            refs.append(compose["in_reply_to"])
        msg["References"] = " ".join(refs)
    text = compose.get("text") or ""
    html = compose.get("html") or ""
    if not text and html:
        text = html_to_text(html)
    msg.set_content(text or "")
    if html:
        msg.add_alternative(html, subtype="html")
    for name, mime, data in attachments:
        main, _, sub = (mime or "application/octet-stream").partition("/")
        msg.add_attachment(data, maintype=main, subtype=sub or "octet-stream", filename=name)
    return msg.as_bytes()
