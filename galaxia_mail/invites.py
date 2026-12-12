"""Answer Google Calendar invitations from a Mail message, using the mailbox's shared Google grant."""

import base64
import binascii
import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, quote, urlsplit

from galaxia_mail.providers.google import credentials

CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar"
CALENDAR_API = "https://www.googleapis.com/calendar/v3"
RESPONSES = {"1": "accepted", "2": "declined", "3": "tentative"}


class InviteError(Exception):
    """The RSVP could not be confirmed in Mail."""


def response_link(href: str) -> tuple[str, str] | None:
    try:
        url = urlsplit(href)
    except ValueError:
        return None
    if (url.scheme != "https" or url.netloc not in ("calendar.google.com", "www.google.com") or
            not re.fullmatch(r"/calendar/(?:u/[0-9]+/)?event", url.path)):
        return None
    query = parse_qs(url.query, keep_blank_values=True)
    ids, choices = query.get("eid", []), query.get("rst", [])
    if (query.get("action") == ["RESPOND"] and len(ids) == len(choices) == 1 and
            re.fullmatch(r"[A-Za-z0-9_-]{1,2048}={0,2}", ids[0]) and choices[0] in RESPONSES):
        return ids[0], choices[0]
    return None


class ResponseLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = set()

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            link = response_link(dict(attrs).get("href") or "")
            if link:
                self.links.add(link)


def event_id(message: dict, eid: str, choice: str) -> str:
    links = ResponseLinks()
    links.feed(message.get("html") or "")
    if (eid, choice) not in links.links:
        raise InviteError("This message doesn't have that Calendar response link.")
    # The URL carries an encoded event ID and a calendar identifier. Always resolve the event on the
    # authenticated recipient's own calendar. The URL's calendar identifier and reply token grant no access here.
    try:
        decoded = base64.urlsafe_b64decode(eid + "=" * (-len(eid) % 4)).decode("utf-8")
        event, space, owner = decoded.partition(" ")
        if space and owner and re.fullmatch(r"[A-Za-z0-9_-]{5,1024}", event):
            return event
    except (binascii.Error, UnicodeDecodeError):
        pass
    raise InviteError("Mail couldn't identify this Calendar event.")


def attendee(event: dict, address: str) -> dict | None:
    if event.get("status") == "cancelled" or (event.get("organizer") or {}).get("self"):
        return None
    return next((a for a in event.get("attendees") or []
                 if a.get("self") and not a.get("organizer") and (a.get("email") or "").lower() == address.lower()), None)


def details(event: dict, guest: dict) -> dict:
    etag = event.get("etag")
    if not etag:
        raise InviteError("Mail couldn't verify the current version of this invitation.")
    organizer = (event.get("organizer") or {}).get("email")
    if not organizer:
        raise InviteError("Google Calendar didn't identify the organizer of this invitation.")
    return {"title": event.get("summary") or "Untitled event", "organizer": organizer,
            "etag": etag, "response": guest.get("responseStatus")}


def invitation(shared, address: str, event: str, choice: str, reviewed_etag: str | None) -> dict:
    """Read the recipient's invitation, or respond to the version the user saw."""
    if reviewed_etag == "":
        raise InviteError("Check the invitation in Mail before responding.")
    from google.auth.exceptions import GoogleAuthError
    from google.auth.transport.requests import AuthorizedSession
    from requests.exceptions import RequestException

    grant = shared.account(address) if shared is not None and address else None
    if not grant or "calendar" not in grant["apps"] or not shared.covers(grant, [CALENDAR_SCOPE]):
        raise InviteError("Connect this email account in Calendar to respond from Mail.")
    client = shared.client_of(grant)
    if client is None:
        raise InviteError("Sign in to Calendar again to respond from Mail.")

    path = f"{CALENDAR_API}/calendars/primary/events/{quote(event, safe='')}"
    response = RESPONSES[choice]
    sign_in = credentials({"client": client, "refresh_token": grant["refresh_token"], "scopes": [CALENDAR_SCOPE]})
    try:
        with AuthorizedSession(sign_in) as session:
            current = session.get(path, timeout=12, allow_redirects=False)
            if current.status_code in (404, 410):
                raise InviteError("Mail couldn't find this invitation on the recipient's Calendar.")
            if current.status_code != 200:
                raise InviteError("Google Calendar couldn't load this invitation.")
            data = current.json()
            guest = attendee(data, address)
            if data.get("id") != event or guest is None:
                raise InviteError("The recipient isn't a guest on this Calendar event.")
            preview = details(data, guest)
            if reviewed_etag is None:
                return preview
            if preview["etag"] != reviewed_etag:
                raise InviteError("The invitation changed. Check the event before responding again.")
            if guest.get("responseStatus") == response:
                return preview
            updated = session.patch(path, params={"sendUpdates": "all"}, headers={"If-Match": reviewed_etag},
                                    json={"attendeesOmitted": True, "attendees": [
                                        {"email": guest["email"], "responseStatus": response}]},
                                    timeout=12, allow_redirects=False)
            if updated.status_code == 412:
                raise InviteError("The invitation changed. Check the event before responding again.")
            if updated.status_code != 200:
                raise InviteError("Google Calendar couldn't save your response.")
            saved_event = updated.json()
            saved = attendee(saved_event, address)
            if saved is not None and saved.get("responseStatus") == response:
                return details(saved_event, saved)
    except (GoogleAuthError, RequestException, ValueError):
        raise InviteError("Mail couldn't confirm the response with Google Calendar.") from None
    raise InviteError("Google Calendar didn't confirm your response.")
