"""Made-up mailboxes, rich enough to show every feature: people at made-up companies (example domains), threads in
each split, newsletters with remote images, a flight and a hotel, attachments (a PDF, pictures), starred, sent,
drafts, spam and trash -- dated relative to when each was first made ("now"). Three boxes, one per account (BOXES):
"work" (the richest; a second address, hiring@, to send from), "personal", and "side" (a small one, for trying "Add
account"). What the app does to a box (archive, star, send, drafts) is kept in the app's data folder (sample.json,
sample-<box>.json), so it stays across restarts. Never offered by the real panel: GALAXIA_MAIL_PROVIDER=sample chooses
it, for a scratch platform and the app's tests."""

import base64
import datetime
import email
import email.policy
import json
import os
import re
import struct
import threading
import time
import zlib
from typing import Dict, Iterable, List, Optional, Tuple

from galaxia_mail.mime import html_to_text, people, person
from galaxia_mail.providers.base import HistoryGone, NotFoundError, Offline, Provider

ME = {"name": "Jordan Lee", "address": "jordan@northwind.example"}
HIRING = {"name": "Northwind Hiring", "address": "hiring@northwind.example"}
HOME = {"name": "Jordan Lee", "address": "jordan.lee@inbox.example"}
SIDE = {"name": "Jordan Lee", "address": "jordan@fernwood.example"}
P = {
    "maya": {"name": "Maya Chen", "address": "maya.chen@northwind.example"},
    "priya": {"name": "Priya Raman", "address": "priya@northwind.example"},
    "tomas": {"name": "Tomás Rivera", "address": "tomas@northwind.example"},
    "nina": {"name": "Nina Okafor", "address": "nina.okafor@northwind.example"},
    "people": {"name": "Northwind People Team", "address": "people@northwind.example"},
    "leo": {"name": "Leo Park", "address": "leo@lumen-studio.example"},
    "dana": {"name": "Dana Whitfield", "address": "dana@harborlegal.example"},
    "sam": {"name": "Sam Ortiz", "address": "sam.ortiz@example.org"},
    "aiko": {"name": "Aiko Tanaka", "address": "aiko.tanaka@example.net"},
    "skyline": {"name": "Skyline Air", "address": "trips@skyline-air.example"},
    "larkspur": {"name": "Larkspur Hotel Denver", "address": "stay@larkspurhotel.example"},
    "byte": {"name": "The Weekly Byte", "address": "hello@weeklybyte.example"},
    "trail": {"name": "Trailhead Outfitters", "address": "deals@trailhead-outfitters.example"},
    "brief": {"name": "Morning Brief", "address": "brief@morningbrief.example"},
    "forge": {"name": "Forge", "address": "notifications@forge.example"},
    "bank": {"name": "Granite Bank", "address": "alerts@granitebank.example"},
    "meetly": {"name": "Meetly", "address": "no-reply@meetly.example"},
    "circle": {"name": "Circle", "address": "notify@circle.example"},
    "bean": {"name": "Bean & Leaf", "address": "receipts@beanleaf.example"},
    "prize": {"name": "Prize Desk", "address": "winner@prize-desk.example"},
    "secure": {"name": "Account Security", "address": "verify@secure-login.example"},
    "ana": {"name": "Ana Lee", "address": "ana.lee@inbox.example"},
    "rosa": {"name": "Rosa Díaz", "address": "rosa@pagesclub.example"},
    "pine": {"name": "Pine & Paper", "address": "orders@pineandpaper.example"},
    "maple": {"name": "Maple Court Management", "address": "office@maplecourt.example"},
    "kitchen": {"name": "Small Kitchen", "address": "hello@smallkitchen.example"},
    "press": {"name": "Ink & Ridge Printing", "address": "quotes@inkridge.example"},
    "wren": {"name": "Wren Hollis", "address": "wren@fernwood.example"},
}
USER_LABELS = [("Label_projects", "Projects", "#2a78d6"), ("Label_receipts", "Receipts", "#1baf7a"),
               ("Label_travel", "Travel", "#eb6834"), ("Label_hiring", "Hiring", "#6250d6")]
# each box: its owner, its file, its ids' prefix, its labels and the addresses it sends from (Gmail's sendAs)
BOXES = {
    "work": {"me": ME, "file": "sample.json", "prefix": "m", "label": "Work",
             "labels": USER_LABELS, "send_as": [ME, HIRING]},
    "personal": {"me": HOME, "file": "sample-personal.json", "prefix": "pm", "label": "Personal",
                 "labels": [("Label_family", "Family", "#d4475e"), ("Label_receipts", "Receipts", "#1baf7a")],
                 "send_as": [HOME]},
    "side": {"me": SIDE, "file": "sample-side.json", "prefix": "sm", "label": "Fernwood",
             "labels": [("Label_books", "Books", "#b06000")], "send_as": [SIDE]},
}
SYSTEM = ["INBOX", "SENT", "DRAFT", "SPAM", "TRASH", "STARRED", "UNREAD", "IMPORTANT", "CATEGORY_PERSONAL",
          "CATEGORY_SOCIAL", "CATEGORY_PROMOTIONS", "CATEGORY_UPDATES", "CATEGORY_FORUMS"]
MIN, HOUR, DAY = 60, 3600, 86400
FILE = "sample.json"


# -- small made-up files: a PDF of text lines, a PNG picture

def make_pdf(title: str, lines: List[str]) -> bytes:
    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1", "replace").decode(
            "latin-1")
    ops = ["BT", "/F1 20 Tf", "72 720 Td", f"({esc(title)}) Tj", "/F1 12 Tf"]
    for ln in lines:
        ops += ["0 -22 Td", f"({esc(ln)}) Tj"]
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> "
            b"/Contents 4 0 R >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


def make_png(w: int, h: int, kind: str) -> bytes:
    """A small picture: "lake" (hills over water at dusk) or "trail" (a ridge in the morning)."""
    rows = bytearray()
    for y in range(h):
        rows.append(0)
        t = y / h
        for x in range(w):
            u = x / w
            if kind == "lake":
                ridge = 0.55 + 0.08 * __import__("math").sin(u * 7.0) + 0.05 * __import__("math").sin(u * 17.0 + 1)
                if t < ridge:
                    c = (int(250 - 90 * t), int(170 - 40 * t), int(120 + 80 * t))
                elif t < ridge + 0.04:
                    c = (60, 70, 96)
                else:
                    k = (t - ridge) * 1.6
                    c = (int(70 + 40 * k), int(90 + 30 * k), int(130 + 20 * k))
            else:
                ridge = 0.62 - 0.22 * (1 - abs(u - 0.6) * 1.8)
                if t < ridge:
                    c = (int(160 + 70 * t), int(205 + 30 * t), int(240 - 10 * t))
                else:
                    k = (t - ridge)
                    c = (int(46 + 60 * k), int(102 + 50 * k), int(72 + 20 * k))
            rows += bytes(max(0, min(255, v)) for v in c)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b"")


def _flight_day(now: float) -> datetime.datetime:
    d = datetime.datetime.fromtimestamp(now) + datetime.timedelta(days=9)
    return d.replace(hour=8, minute=5, second=0, microsecond=0)


NEWSLETTER = """<table role="presentation" width="100%" style="background:#f3f1ec;padding:24px 0;font-family:Georgia,serif">
<tr><td align="center"><table width="560" style="background:#ffffff;border-radius:6px;padding:28px">
<tr><td><img src="https://images.weeklybyte.example/masthead.png" width="504" alt="The Weekly Byte" style="display:block"></td></tr>
<tr><td style="font-size:26px;line-height:1.25;color:#1d1d1b;padding:18px 0 6px">{title}</td></tr>
<tr><td style="font:15px/1.6 Helvetica,Arial,sans-serif;color:#3b3a36">{body}</td></tr>
<tr><td style="padding-top:18px"><a href="https://weeklybyte.example/read/{slug}" style="background:#1d1d1b;color:#fff;padding:10px 16px;border-radius:4px;text-decoration:none;font:14px Helvetica,Arial">Read the issue</a></td></tr>
<tr><td style="font:12px Helvetica,Arial;color:#8a877f;padding-top:24px">You get this because you subscribed at weeklybyte.example. <a href="https://weeklybyte.example/unsubscribe" style="color:#8a877f">Unsubscribe</a></td></tr>
</table></td></tr></table>"""

PROMO = """<div style="font-family:Helvetica,Arial,sans-serif;max-width:560px;margin:0 auto;background:#fffdf7">
<img src="https://cdn.trailhead-outfitters.example/hero-fall.jpg" alt="Fall layers, 30% off" width="560" style="display:block;width:100%">
<h1 style="font-size:28px;color:#2f4a2c;margin:20px 20px 6px">Fall layers are here</h1>
<p style="font-size:15px;color:#4a4a42;margin:0 20px 16px">Members save 30% on insulated jackets and base layers through Sunday. Free returns, as always.</p>
<p style="margin:0 20px 24px"><a href="https://trailhead-outfitters.example/fall" style="color:#fff;background:#2f4a2c;padding:10px 18px;border-radius:20px;text-decoration:none">Shop the sale</a></p>
<p style="font-size:11px;color:#9a988f;margin:0 20px 20px">Trailhead Outfitters, 400 Ridge Rd, Example City. <a href="https://trailhead-outfitters.example/unsubscribe">Unsubscribe</a></p></div>"""

FLIGHT = """<div style="font-family:Helvetica,Arial,sans-serif;max-width:560px;margin:0 auto;color:#1f2a37">
<div style="background:#0f4c81;color:#fff;padding:18px 22px;border-radius:8px 8px 0 0;font-size:18px;font-weight:bold">Skyline Air</div>
<div style="border:1px solid #d9e2ec;border-top:0;padding:20px 22px;border-radius:0 0 8px 8px">
<p style="margin:0 0 12px;font-size:15px">Hi Jordan, you're all set. Your confirmation code is <b>DL7Q2X</b>.</p>
<table style="width:100%;border-collapse:collapse;font-size:14px">
<tr><td style="padding:8px 0;color:#627d98">Flight</td><td style="padding:8px 0"><b>SK 482</b></td></tr>
<tr><td style="padding:8px 0;color:#627d98">Departs</td><td style="padding:8px 0">{day}, 8:05 AM &middot; Oakland (OAK)</td></tr>
<tr><td style="padding:8px 0;color:#627d98">Arrives</td><td style="padding:8px 0">{day}, 11:40 AM &middot; Denver (DEN)</td></tr>
<tr><td style="padding:8px 0;color:#627d98">Seat</td><td style="padding:8px 0">14C, Economy</td></tr>
</table>
<p style="margin:16px 0 0"><a href="https://skyline-air.example/trips/DL7Q2X" style="color:#0f4c81">Manage your trip</a></p>
</div></div>"""


class Sample(Provider):
    name = "sample"

    def __init__(self, folder: Optional[str] = None, now: Optional[float] = None, box: str = "work"):
        if box not in BOXES:
            raise ValueError(f"no sample box {box!r}")
        self.box = box
        self.me = dict(BOXES[box]["me"])
        self.path = os.path.join(folder, BOXES[box]["file"]) if folder else None
        self.offline = False             # (the backend's sample/offline: its changes out of reach, as Gmail's offline)
        self.lock = threading.RLock()
        self.files: Dict[str, bytes] = {}
        got = None
        if self.path and os.path.isfile(self.path):
            try:
                with open(self.path) as f:
                    got = json.load(f)
            except (OSError, ValueError):
                got = None
        if got and got.get("v") == 2:
            self.state = got
        else:                                   # (new, or from before the boxes: made again)
            self.state = {"v": 2, "made": now or time.time(), "threads": {}, "drafts": {}, "history": [],
                          "version": 100, "n": 0, "labels": [list(x) for x in BOXES[box]["labels"]], "files": {}}
            self._seed()
            self._save()
        self._make_files()

    def forget(self) -> None:
        """The box's file deleted (its account removed)."""
        if self.path:
            try:
                os.remove(self.path)
            except OSError:
                pass

    # -- the made-up mailbox

    def _mid(self) -> str:
        self.state["n"] += 1
        return f"{BOXES[self.box]['prefix']}{self.state['n']:04d}"

    def _msg(self, tid: str, frm: dict, to: List[dict], ago: float, subject: str, text: str = "", html: str = "",
             labels: Iterable[str] = (), cc: List[dict] = (), atts: List[dict] = (), unsub: str = "") -> dict:
        mid = self._mid()
        return {"id": mid, "thread_id": tid, "labels": list(labels), "from": dict(frm), "to": [dict(p) for p in to],
                "cc": [dict(p) for p in cc], "bcc": [], "reply_to": [], "subject": subject,
                "date": self.state["made"] - ago, "snippet": "", "text": text or html_to_text(html), "html": html,
                "attachments": [dict(a) for a in atts], "message_id": f"<{mid}@sample.example>", "references": "",
                "in_reply_to": "", "list_unsubscribe": unsub}

    def _thread(self, tid: str, msgs: List[dict]) -> None:
        refs = []
        for m in msgs:
            if refs:
                m["in_reply_to"] = refs[-1]
                m["references"] = " ".join(refs)
            refs.append(m["message_id"])
            m["snippet"] = " ".join((m["text"] or "").split())[:140]
        self.state["threads"][tid] = {"id": tid, "messages": msgs, "v": self.state["version"]}

    def _seed(self) -> None:
        {"work": self._seed_work, "personal": self._seed_personal, "side": self._seed_side}[self.box]()

    def _seed_personal(self) -> None:
        m, t = self._msg, self._thread
        human = ["INBOX", "IMPORTANT", "CATEGORY_PERSONAL"]
        t("p-dinner", [m("p-dinner", P["ana"], [HOME], 70 * MIN, "Sunday dinner at Mom's?",
                         "Hey! Are you coming Sunday? Mom's making dumplings. Could you bring dessert, and maybe the "
                         "photos from the hike?\n\nAna", labels=human + ["UNREAD", "Label_family"])])
        t("p-run", [
            m("p-run", P["sam"], [HOME], 30 * HOUR, "Saturday trail run",
              "Up for the ridge loop on Saturday? 7am at the trailhead lot, about 9 miles.\n\nSam", labels=human),
            m("p-run", HOME, [P["sam"]], 29 * HOUR, "Re: Saturday trail run", "In! I'll bring coffee.",
              labels=["SENT"]),
            m("p-run", P["sam"], [HOME], 5 * HOUR, "Re: Saturday trail run",
              "Rain's forecast now. Push to Sunday morning, same time?\n\nSam", labels=human + ["UNREAD"]),
        ])
        t("p-books", [m("p-books", P["rosa"], [HOME], 2 * DAY, "Book club: next pick",
                        "Three options for December: a short novel, a memoir, or the essay collection. Vote by Friday?"
                        "\n\nRosa", labels=["INBOX", "CATEGORY_PERSONAL"])])
        t("p-shipped", [m("p-shipped", P["pine"], [HOME], 6 * HOUR, "Your order has shipped",
                          "Your order #PP-3381 (a notebook and two pens) shipped today and should arrive Thursday.",
                          labels=["INBOX", "CATEGORY_UPDATES", "Label_receipts"])])
        t("p-water", [m("p-water", P["maple"], [HOME], 20 * HOUR, "Building notice: water off Thursday 10-12",
                        "Plumbers will work on the riser on Thursday. Water will be off from 10am to noon.",
                        labels=["INBOX", "UNREAD", "CATEGORY_UPDATES"])])
        t("p-soups", [m("p-soups", P["kitchen"], [HOME], 9 * HOUR, "Small Kitchen: five weeknight soups",
                        "Five soups that take thirty minutes or less, starting with a lemony white bean.",
                        labels=["INBOX", "CATEGORY_PROMOTIONS"], unsub="<https://smallkitchen.example/unsub>")])
        t("p-hike", [m("p-hike", HOME, [P["ana"]], 3 * DAY, "Photos from the hike",
                       "A few from Saturday. The lake one is my favourite.", labels=["SENT"])])

    def _seed_side(self) -> None:
        m, t = self._msg, self._thread
        t("s-quote", [m("s-quote", P["press"], [SIDE], 3 * HOUR, "Quote: 200 copies, saddle-stitched",
                        "Hi Jordan,\n\n200 copies, 32 pages, saddle-stitched: $640, ready in ten working days.\n\n"
                        "Ink & Ridge", labels=["INBOX", "IMPORTANT", "UNREAD", "CATEGORY_PERSONAL"])])
        t("s-cover", [m("s-cover", P["wren"], [SIDE], 26 * HOUR, "Cover sketches",
                        "Two directions for the cover. I like the second, but tell me what you think.\n\nWren",
                        labels=["INBOX", "IMPORTANT", "CATEGORY_PERSONAL", "Label_books"])])

    def _seed_work(self) -> None:
        now = self.state["made"]
        m, t = self._msg, self._thread
        fd = _flight_day(now)
        day = fd.strftime("%a, %b %-d")
        inbox_human = ["INBOX", "IMPORTANT", "CATEGORY_PERSONAL"]
        t("t-budget", [
            m("t-budget", P["maya"], [ME], 3 * HOUR + 40 * MIN, "Q3 budget: final numbers",
              "Hi Jordan,\n\nFinance closed the Q3 numbers this morning. We're at $412k against a $430k plan, so we "
              "have about $18k of room.\n\nTwo things I need from you:\n1. Do we keep the $18k for the team offsite, "
              "or move it to the contractor line?\n2. Can you sign off on the vendor list by Thursday?\n\nThe full "
              "sheet is attached.\n\nThanks,\nMaya",
              labels=inbox_human, atts=[{"id": "a-budget", "name": "Q3-budget.pdf", "mime": "application/pdf",
                                         "size": 0, "cid": "", "inline": False}]),
            m("t-budget", ME, [P["maya"]], 2 * HOUR + 50 * MIN, "Re: Q3 budget: final numbers",
              "Thanks Maya. Leaning towards keeping it for the offsite. Let me check with Nina and come back to you "
              "today.", labels=["SENT"]),
            m("t-budget", P["maya"], [ME], 25 * MIN, "Re: Q3 budget: final numbers",
              "Sounds good. If we keep it, I'll need the headcount for the offsite by Wednesday so I can book the "
              "venue. Nina already said she's fine either way.\n\nMaya", labels=inbox_human + ["UNREAD"]),
        ])
        t("t-review", [m("t-review", P["priya"], [ME], 2 * HOUR, "Design review: Thursday 2pm",
                         "Hi Jordan,\n\nI booked the design review for Thursday at 2pm in Juniper (and on video). "
                         "Agenda:\n- Onboarding flow, v2\n- Empty states\n- Open questions on the settings page\n\n"
                         "Could you bring the usage numbers for the onboarding funnel? Join link: "
                         "https://meet.example.com/prj-review\n\nPriya",
                         labels=inbox_human + ["UNREAD", "Label_projects"])])
        t("t-photos", [m("t-photos", P["leo"], [ME], 5 * HOUR, "Offsite photos",
                         "A few from the lake day. The full album is on the team drive.\n\nLeo",
                         labels=["INBOX", "CATEGORY_PERSONAL"],
                         atts=[{"id": "a-lake", "name": "lake.png", "mime": "image/png", "size": 0, "cid": "",
                                "inline": False},
                               {"id": "a-trail", "name": "trail.png", "mime": "image/png", "size": 0, "cid": "",
                                "inline": False}])])
        t("t-flight", [m("t-flight", P["skyline"], [ME], 26 * HOUR, f"Your trip to Denver on {day}",
                         html=FLIGHT.format(day=day),
                         labels=["INBOX", "STARRED", "CATEGORY_UPDATES", "Label_travel"],
                         atts=[{"id": "a-pass", "name": "boarding-pass-DL7Q2X.pdf", "mime": "application/pdf",
                                "size": 0, "cid": "", "inline": False}])])
        t("t-hotel", [m("t-hotel", P["larkspur"], [ME], 25 * HOUR, "Reservation confirmed: Larkspur Hotel Denver",
                        f"Hi Jordan,\n\nYour stay is confirmed.\nCheck-in: {day}, from 3:00 PM\nCheck-out: two nights "
                        "later, by 11:00 AM\nRoom: King, non-smoking\nConfirmation: LKD-55821\n\nWe look forward to "
                        "seeing you.\nLarkspur Hotel Denver",
                        labels=["INBOX", "CATEGORY_UPDATES", "Label_travel"])])
        t("t-contract", [
            m("t-contract", ME, [P["dana"]], 4 * DAY, "Contract draft",
              "Hi Dana, attaching our comments on section 4 (liability). The rest looks fine to us.", labels=["SENT"]),
            m("t-contract", P["dana"], [ME], 3 * DAY, "Re: Contract draft",
              "Thanks Jordan. I've folded those in. One question on the payment terms: net 30 or net 45?",
              labels=["IMPORTANT", "CATEGORY_PERSONAL"]),
            m("t-contract", P["dana"], [ME], 7 * HOUR, "Re: Contract draft",
              "Jordan, here's v3 with net 30 and the new liability cap. If you're happy with it, I'll send it to "
              "their counsel on Friday.\n\nDana Whitfield\nHarbor Legal",
              labels=inbox_human + ["STARRED", "UNREAD"],
              atts=[{"id": "a-contract", "name": "contract-v3.pdf", "mime": "application/pdf", "size": 0, "cid": "",
                     "inline": False}]),
        ])
        t("t-coffee", [m("t-coffee", P["sam"], [ME], 9 * HOUR, "Coffee next week?",
                         "Hey! I'm in town Tuesday to Thursday next week. Coffee at the usual place? Mornings are "
                         "best for me.\n\nSam", labels=inbox_human + ["UNREAD"])])
        t("t-limits", [
            m("t-limits", P["tomas"], [ME, P["nina"]], 2 * DAY, "API rate limits",
              "We hit the partner API's rate limit twice yesterday. Proposal: a retry budget per client and a "
              "shared token bucket.", labels=["CATEGORY_PERSONAL"]),
            m("t-limits", P["nina"], [P["tomas"], ME], 2 * DAY - 3 * HOUR, "Re: API rate limits",
              "Makes sense. Tomás, can you write it up?\n\nOn Monday, Tomás Rivera wrote:\n> We hit the partner "
              "API's rate limit twice yesterday.\n> Proposal: a retry budget per client and a shared token bucket.",
              labels=["CATEGORY_PERSONAL"]),
            m("t-limits", P["tomas"], [ME, P["nina"]], 11 * HOUR, "Re: API rate limits",
              "Write-up is in the design doc. Short version: 20 retries per client per minute, then back off. "
              "Rolling out to staging tomorrow, no action needed from you.\n\nOn Tuesday, Nina Okafor wrote:\n> "
              "Makes sense. Tomás, can you write it up?", labels=["INBOX", "CATEGORY_PERSONAL"]),
        ])
        t("t-onehalf", [m("t-onehalf", P["nina"], [ME], 30 * HOUR, "Notes from our 1:1",
                          "Quick notes:\n- You'll own the onboarding metrics from next sprint.\n- Hiring: two "
                          "interviews next week, I'll send times.\n- Offsite: decision on budget by Friday.\n\nNina",
                          labels=["INBOX", "CATEGORY_PERSONAL"])])
        t("t-aiko", [m("t-aiko", P["aiko"], [HIRING], 2 * DAY + 4 * HOUR, "Following up on my application",
                       "Hello Jordan,\n\nThank you again for the conversation last week about the product analyst "
                       "role. I wanted to check whether there is any update on next steps.\n\nBest regards,\nAiko "
                       "Tanaka", labels=["INBOX", "IMPORTANT", "CATEGORY_PERSONAL", "Label_hiring"])])
        t("t-slides", [m("t-slides", ME, [P["priya"]], 4 * DAY + 2 * HOUR, "Slides for Monday",
                         "Hi Priya, could you send me the slides for Monday's review when they're ready? I'd like to "
                         "add the funnel numbers.\n\nThanks,\nJordan", labels=["SENT"])])
        t("t-hiring", [
            m("t-hiring", P["nina"], [ME, P["tomas"]], 6 * HOUR, "Hiring plan for Q4",
              "Proposal for Q4: one analyst, one backend engineer. Jordan, can you own the analyst loop? Tomás, "
              "the backend one. Please reply by Friday if you see problems.", labels=inbox_human + ["Label_hiring"]),
        ])
        t("t-lunch", [m("t-lunch", P["people"], [ME], 20 * HOUR, "Lunch & learn next Friday: security basics",
                        "Join us next Friday at noon in the big room for a lunch & learn on security basics. Lunch "
                        "provided. No need to reply.\n\nNorthwind People Team", labels=["INBOX", "CATEGORY_UPDATES"])])
        t("t-invoice", [m("t-invoice", P["leo"], [ME], 3 * DAY, "Invoice #2041 from Lumen Studio",
                          "Hi Jordan, attached is the invoice for the September photo work. Due in 30 days.\n\nLeo",
                          labels=["INBOX", "CATEGORY_UPDATES", "Label_receipts"],
                          atts=[{"id": "a-invoice", "name": "invoice-2041.pdf", "mime": "application/pdf",
                                 "size": 0, "cid": "", "inline": False}])])
        for i, (ago, title, slug, body) in enumerate([
                (8 * HOUR, "Why small teams ship faster", "small-teams",
                 "This week: three teams that cut their release cycle in half, and what they stopped doing. Plus, "
                 "a reader question on code review etiquette."),
                (7 * DAY + 8 * HOUR, "The quiet comeback of the database", "databases",
                 "Embedded databases are everywhere again. We look at why, and at the trade-offs nobody mentions.")]):
            t(f"t-byte{i}", [m(f"t-byte{i}", P["byte"], [ME], ago, f"The Weekly Byte: {title}",
                               html=NEWSLETTER.format(title=title, body=body, slug=slug),
                               labels=["INBOX", "CATEGORY_PROMOTIONS"] + (["UNREAD"] if i == 0 else []),
                               unsub="<https://weeklybyte.example/unsubscribe>")])
        t("t-trail", [m("t-trail", P["trail"], [ME], 13 * HOUR, "Fall layers are here: 30% off for members",
                        html=PROMO, labels=["INBOX", "CATEGORY_PROMOTIONS", "UNREAD"],
                        unsub="<https://trailhead-outfitters.example/unsubscribe>")])
        t("t-brief", [m("t-brief", P["brief"], [ME], 4 * HOUR, "Morning Brief: rates, rain and a rocket",
                        "Good morning. Rates held steady overnight, rain is due by the afternoon, and a reusable "
                        "rocket landed on its third try. Five minutes of reading, below.",
                        labels=["INBOX", "CATEGORY_PROMOTIONS"])])
        t("t-pr", [
            m("t-pr", P["forge"], [ME], 90 * MIN, "[northwind/api] Review requested: Add retry budget (#482)",
              "Tomás Rivera requested your review on #482: Add retry budget.\n\n+212 -38 in 6 files\n\n"
              "View it on Forge: https://forge.example/northwind/api/pull/482",
              labels=["INBOX", "CATEGORY_UPDATES", "UNREAD"]),
            m("t-pr", P["forge"], [ME], 40 * MIN, "Re: [northwind/api] Review requested: Add retry budget (#482)",
              "Nina Okafor approved these changes.\n\nView it on Forge: https://forge.example/northwind/api/pull/482",
              labels=["INBOX", "CATEGORY_UPDATES", "UNREAD"])])
        t("t-bank", [m("t-bank", P["bank"], [ME], 31 * HOUR, "Your November statement is ready",
                       "Your statement for the account ending 4410 is ready to view in online banking. This is an "
                       "automated message; please don't reply.", labels=["INBOX", "CATEGORY_UPDATES"])])
        t("t-meetly", [m("t-meetly", P["meetly"], [ME], 15 * HOUR, "New booking: Intro call with R. Gomez",
                         "R. Gomez booked an intro call with you on Wednesday at 10:30 AM (30 minutes). Video link "
                         "is in the invitation.", labels=["INBOX", "CATEGORY_UPDATES", "UNREAD"])])
        t("t-circle", [m("t-circle", P["circle"], [ME], 18 * HOUR, "3 people viewed your profile this week",
                         "See who's been looking: a recruiter at Example Labs and two others.",
                         labels=["INBOX", "CATEGORY_SOCIAL"])])
        t("t-bean", [m("t-bean", P["bean"], [ME], 2 * DAY, "Your receipt from Bean & Leaf",
                       "Oat flat white  $4.75\nAlmond croissant  $3.90\nTotal  $8.65\n\nThanks for stopping by.",
                       labels=["CATEGORY_UPDATES", "Label_receipts"])])
        t("t-vendors", [m("t-vendors", P["maya"], [ME], 9 * DAY, "Vendor invoices for October",
                          "All October vendor invoices are paid. Nothing for you to do; filing this for reference.",
                          labels=["CATEGORY_PERSONAL", "Label_receipts"])])
        t("t-prize", [m("t-prize", P["prize"], [ME], 6 * HOUR, "You've won a cruise!!! Claim now",
                        "Congratulations!!! Click the link to claim your free cruise before midnight.",
                        labels=["SPAM", "UNREAD"])])
        t("t-secure", [m("t-secure", P["secure"], [ME], 30 * HOUR, "Urgent: verify your account",
                         "Your account will be suspended. Verify your password at the link below.",
                         labels=["SPAM"])])
        t("t-old", [m("t-old", P["brief"], [ME], 12 * DAY, "Morning Brief: a slow news day",
                      "Not much happened. Enjoy your coffee.", labels=["TRASH", "CATEGORY_PROMOTIONS"])])
        dm = self._msg("t-offsite-draft", ME, [P["nina"]], 2 * DAY, "Team offsite ideas",
                       "Hi Nina,\n\nA few ideas for the offsite:\n- A morning at the lake\n- Workshop on the "
                       "roadmap\n- Dinner in town\n\n", labels=["DRAFT"])
        t("t-offsite-draft", [dm])
        self.state["drafts"]["r-offsite"] = {"message": dm["id"], "thread": "t-offsite-draft"}

    def _make_files(self) -> None:
        fd = _flight_day(self.state["made"])
        self.files["a-budget"] = make_pdf("Q3 budget", [
            "Northwind, Q3 budget (final)", "Plan: $430,000", "Actual: $412,000", "Room: $18,000",
            "Open: offsite ($18,000) or contractor line", "Vendor sign-off due Thursday"])
        self.files["a-pass"] = make_pdf("Boarding pass", [
            "Skyline Air  SK 482", "Passenger: Jordan Lee", f"Date: {fd.strftime('%A, %B %-d')}",
            "Oakland (OAK) 8:05 AM  ->  Denver (DEN) 11:40 AM", "Seat 14C   Group 3   Gate B7",
            "Confirmation DL7Q2X"])
        self.files["a-contract"] = make_pdf("Services agreement, v3", [
            "Between Northwind and Lumen Studio", "4. Liability: capped at fees paid in the last 12 months",
            "6. Payment: net 30", "9. Term: one year, renewing unless ended with 30 days' notice"])
        self.files["a-invoice"] = make_pdf("Invoice #2041", [
            "Lumen Studio", "Billed to: Northwind", "September photo work: $2,400.00", "Due in 30 days"])
        self.files["a-lake"] = make_png(360, 240, "lake")
        self.files["a-trail"] = make_png(360, 240, "trail")
        for t in self.state["threads"].values():
            for msg in t["messages"]:
                for a in msg["attachments"]:
                    if a["id"] in self.files:
                        a["size"] = len(self.files[a["id"]])

    def _save(self) -> None:
        if not self.path:
            return
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.state, f)
        os.replace(tmp, self.path)

    def _changed(self, tids: Iterable[str]) -> None:
        self.state["version"] += 1
        for tid in tids:
            if tid in self.state["threads"]:
                self.state["threads"][tid]["v"] = self.state["version"]
            self.state["history"].append([self.state["version"], tid])
        self.state["history"] = self.state["history"][-2000:]
        self._save()

    # -- the provider's calls

    def account(self) -> Dict[str, str]:
        return dict(self.me)

    def send_as(self) -> List[dict]:
        return [{"address": x["address"], "name": x["name"], "primary": k == 0, "default": k == 0, "signature": ""}
                for k, x in enumerate(BOXES[self.box]["send_as"])]

    def labels(self) -> List[dict]:
        out = [{"id": x, "name": x, "type": "system", "color": ""} for x in SYSTEM]
        out += [{"id": i, "name": n, "type": "user", "color": c} for i, n, c in self.state["labels"]]
        return out

    def create_label(self, name: str) -> dict:
        with self.lock:
            for i, n, c in self.state["labels"]:
                if n.lower() == name.lower():
                    return {"id": i, "name": n, "type": "user", "color": c}
            lid = "Label_" + re.sub(r"\W+", "_", name.lower()).strip("_") + f"_{len(self.state['labels'])}"
            self.state["labels"].append([lid, name, ""])
            self._save()
            return {"id": lid, "name": name, "type": "user", "color": ""}

    def _labels_of(self, t: dict) -> set:
        return set().union(*[set(m["labels"]) for m in t["messages"]]) if t["messages"] else set()

    def list_threads(self, query: str = "", labels: Iterable[str] = (), most: int = 50,
                     page: str = "") -> Tuple[List[Tuple[str, str]], str]:
        with self.lock:
            want = set(labels)
            if want & {"SPAM", "TRASH"}:
                query = f"{query} in:anywhere".strip()          # (a label asked for: its threads, spam and trash too)
            match = _matcher(query, self._label_names())
            hits = []
            for t in self.state["threads"].values():
                shown = [m for m in t["messages"] if "DRAFT" not in m["labels"]] or t["messages"]
                has = self._labels_of(t)
                if want and not want <= has:
                    continue
                if not match(t, has):
                    continue
                hits.append((max(m["date"] for m in shown), t["id"], str(t["v"])))
            hits.sort(reverse=True)
            start = int(page or 0)
            got = hits[start:start + most]
            nxt = str(start + most) if start + most < len(hits) else ""
            return [(tid, v) for _, tid, v in got], nxt

    def label_counts(self, ids: Iterable[str]) -> Dict[str, Dict[str, int]]:
        with self.lock:
            out = {}
            known = set(SYSTEM) | {i for i, _, _ in self.state["labels"]}
            for lid in ids:
                if lid not in known:
                    continue
                total = unread = messages = 0
                for t in self.state["threads"].values():
                    has = self._labels_of(t)
                    if lid in has:
                        total += 1
                        unread += "UNREAD" in has
                        messages += sum(lid in m["labels"] for m in t["messages"])
                out[lid] = {"total": total, "unread": unread, "messages": messages}
            return out

    def _label_names(self) -> Dict[str, str]:
        return {n.lower(): i for i, n, _ in self.state["labels"]}

    def thread(self, tid: str) -> dict:
        with self.lock:
            t = self.state["threads"].get(tid)
            if t is None:
                raise NotFoundError(f"no thread {tid}")
            return json.loads(json.dumps({"id": tid, "history": str(t["v"]), "messages": t["messages"]}))

    def cursor(self) -> str:
        return str(self.state["version"])

    def changes(self, cursor: str) -> Tuple[List[str], str]:
        if self.offline:
            raise Offline("The sample mailbox is out of reach (sample/offline).")
        with self.lock:
            try:
                since = int(cursor)
            except (TypeError, ValueError):
                raise HistoryGone("no cursor") from None
            hist = self.state["history"]
            if hist and since < hist[0][0] - 1 and since < self.state["version"] - 2000:
                raise HistoryGone("too old")
            tids = []
            for v, tid in hist:
                if v > since and tid not in tids:
                    tids.append(tid)
            return tids, str(self.state["version"])

    def modify(self, tids: Iterable[str], add: Iterable[str] = (), remove: Iterable[str] = ()) -> None:
        with self.lock:
            tids = list(tids)
            for tid in tids:
                t = self.state["threads"].get(tid)
                if t is None:
                    raise NotFoundError(f"no thread {tid}")
                for m in t["messages"]:
                    if "DRAFT" in m["labels"]:
                        continue
                    ls = [x for x in m["labels"] if x not in set(remove)]
                    for a in add:
                        if a == "INBOX" and "SENT" in ls and len(t["messages"]) > 1 and m["from"] == self.me:
                            continue
                        if a not in ls:
                            ls.append(a)
                    m["labels"] = ls
            self._changed(tids)

    def trash(self, tids: Iterable[str]) -> None:
        self.modify(tids, add=["TRASH"], remove=["INBOX"])

    def untrash(self, tids: Iterable[str]) -> None:
        self.modify(tids, remove=["TRASH"])

    def _from_raw(self, raw: bytes, tid: str, labels: List[str]) -> dict:
        msg = email.message_from_bytes(raw, policy=email.policy.default)
        text, html, atts = "", "", []
        for part in msg.walk():
            if part.is_multipart():
                continue
            ctype = part.get_content_type()
            if part.get_filename():
                data = part.get_payload(decode=True) or b""
                aid = f"x{self._mid()}"
                self.state["files"][aid] = base64.b64encode(data).decode()
                atts.append({"id": aid, "name": part.get_filename(), "mime": ctype, "size": len(data), "cid": "",
                             "inline": False})
            elif ctype == "text/plain" and not text:
                text = part.get_content()
            elif ctype == "text/html" and not html:
                html = part.get_content()
        mid = self._mid()
        return {"id": mid, "thread_id": tid, "labels": labels, "from": person(str(msg.get("From", ""))),
                "to": people(str(msg.get("To", ""))), "cc": people(str(msg.get("Cc", ""))),
                "bcc": people(str(msg.get("Bcc", ""))), "reply_to": [], "subject": str(msg.get("Subject", "")),
                "date": time.time(), "snippet": " ".join((text or html_to_text(html)).split())[:140],
                "text": text or html_to_text(html), "html": html, "attachments": atts,
                "message_id": str(msg.get("Message-ID", f"<{mid}@sample.example>")),
                "references": str(msg.get("References", "")), "in_reply_to": str(msg.get("In-Reply-To", "")),
                "list_unsubscribe": ""}

    def send(self, raw: bytes, thread_id: str = "") -> Dict[str, str]:
        with self.lock:
            tid = thread_id if thread_id in self.state["threads"] else f"t-{self._mid()}"
            m = self._from_raw(raw, tid, ["SENT"])
            self.state["threads"].setdefault(tid, {"id": tid, "messages": [], "v": 0})["messages"].append(m)
            self._changed([tid])
            return {"id": m["id"], "thread_id": tid}

    def save_draft(self, raw: bytes, thread_id: str = "", draft_id: str = "") -> Dict[str, str]:
        with self.lock:
            old = self.state["drafts"].get(draft_id) if draft_id else None
            if old:
                t = self.state["threads"].get(old["thread"])
                if t:
                    t["messages"] = [x for x in t["messages"] if x["id"] != old["message"]]
                tid = old["thread"]
            else:
                tid = thread_id if thread_id in self.state["threads"] else f"t-{self._mid()}"
                draft_id = draft_id or f"r{self._mid()}"
            m = self._from_raw(raw, tid, ["DRAFT"])
            self.state["threads"].setdefault(tid, {"id": tid, "messages": [], "v": 0})["messages"].append(m)
            self.state["drafts"][draft_id] = {"message": m["id"], "thread": tid}
            self._changed([tid])
            return {"id": draft_id, "message_id": m["id"], "thread_id": tid}

    def delete_draft(self, draft_id: str) -> None:
        with self.lock:
            d = self.state["drafts"].pop(draft_id, None)
            if not d:
                return
            t = self.state["threads"].get(d["thread"])
            if t:
                t["messages"] = [x for x in t["messages"] if x["id"] != d["message"]]
                if not t["messages"]:
                    del self.state["threads"][d["thread"]]
            self._changed([d["thread"]])

    def drafts(self) -> List[Dict[str, str]]:
        with self.lock:
            return [{"id": k, "message_id": v["message"], "thread_id": v["thread"]}
                    for k, v in self.state["drafts"].items()]

    def attachment(self, message_id: str, attachment_id: str) -> bytes:
        if attachment_id in self.files:
            return self.files[attachment_id]
        got = self.state["files"].get(attachment_id)
        if got is None:
            raise NotFoundError("no such attachment")
        return base64.b64decode(got)

    def reset(self) -> None:
        """The mailbox made again, as it was first made (now): what each browser test starts from."""
        with self.lock:
            self.state = {"v": 2, "made": time.time(), "threads": {}, "drafts": {}, "history": [],
                          "version": self.state["version"] + 1, "n": 0,
                          "labels": [list(x) for x in BOXES[self.box]["labels"]], "files": {}}
            self._seed()
            self._save()
            self._make_files()

    # -- for trying it and its tests: a new message arriving

    def deliver(self, frm: dict, subject: str, text: str, labels: Iterable[str] = ("INBOX", "UNREAD"),
                thread_id: str = "", html: str = "") -> Dict[str, str]:
        with self.lock:
            tid = thread_id if thread_id in self.state["threads"] else f"t-{self._mid()}"
            t = self.state["threads"].setdefault(tid, {"id": tid, "messages": [], "v": 0})
            m = self._msg(tid, frm, [self.me], 0, subject, text, html, labels)
            m["date"] = time.time()
            if t["messages"]:
                last = t["messages"][-1]
                m["in_reply_to"] = last["message_id"]
                m["references"] = (last.get("references", "") + " " + last["message_id"]).strip()
            m["snippet"] = " ".join(m["text"].split())[:140]
            t["messages"].append(m)
            self._changed([tid])
            return {"id": m["id"], "thread_id": tid}


# -- Gmail's search syntax, the part the sample understands

TOKEN = re.compile(r'(-?)(\w+:)?("[^"]*"|\S+)')


def _matcher(query: str, label_names: Dict[str, str]):
    alts = [x for x in re.split(r"\s+OR\s+", re.sub(r"[()]", " ", query or "")) if x.strip()]
    if len(alts) > 1:
        each = [_matcher(a, label_names) for a in alts]
        return lambda t, has: any(m(t, has) for m in each)
    terms = []
    for neg, field, value in TOKEN.findall(query or ""):
        terms.append((bool(neg), (field or "").rstrip(":").lower(), value.strip('"').lower()))
    scoped = any(f == "in" and v in ("spam", "trash", "anywhere") for _, f, v in terms) or \
        any(f == "is" and v in ("spam", "trash") for _, f, v in terms)
    now = time.time()

    def age(v: str) -> float:
        m = re.match(r"(\d+)([dmy])", v)
        if not m:
            return 0
        return int(m.group(1)) * {"d": DAY, "m": 30 * DAY, "y": 365 * DAY}[m.group(2)]

    def day(v: str) -> float:
        try:
            return datetime.datetime.strptime(v.replace("-", "/"), "%Y/%m/%d").timestamp()
        except ValueError:
            return 0

    def test(t: dict, has: set, field: str, v: str) -> bool:
        ms = [m for m in t["messages"] if "DRAFT" not in m["labels"]] or t["messages"]
        last = max(m["date"] for m in ms)
        if field == "from":
            return any(v in (m["from"]["address"] + " " + m["from"]["name"]).lower() for m in ms)
        if field == "to":
            return any(v in " ".join(p["address"] + " " + p["name"] for p in m["to"] + m["cc"]).lower() for m in ms)
        if field == "subject":
            return any(v in m["subject"].lower() for m in ms)
        if field in ("in", "is", "label"):
            names = {"inbox": "INBOX", "sent": "SENT", "drafts": "DRAFT", "draft": "DRAFT", "spam": "SPAM",
                     "trash": "TRASH", "starred": "STARRED", "unread": "UNREAD", "important": "IMPORTANT"}
            if v == "anywhere":
                return True
            if v == "read":
                return "UNREAD" not in has
            lid = names.get(v) or label_names.get(v.replace("-", " ")) or label_names.get(v) or v.upper()
            return lid in has
        if field == "category":
            return f"CATEGORY_{'PERSONAL' if v == 'primary' else v.upper()}" in has
        if field == "has":
            return v.startswith("attachment") and any(m["attachments"] for m in ms)
        if field == "newer_than":
            return last >= now - age(v)
        if field == "older_than":
            return last < now - age(v)
        if field == "after":
            return last >= day(v)
        if field == "before":
            return last < day(v)
        hay = " ".join(m["subject"] + " " + m["from"]["name"] + " " + m["from"]["address"] + " " + m["text"] + " " +
                       " ".join(a["name"] for a in m["attachments"]) for m in ms).lower()
        return v in hay

    def match(t: dict, has: set) -> bool:
        if not scoped and has & {"SPAM", "TRASH"}:
            return False
        for neg, field, v in terms:
            if test(t, has, field, v) == neg:
                return False
        return True
    return match
