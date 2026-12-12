"""Mail handles RSVP links locally, with a shared Calendar grant for the mailbox that received them."""

import unittest
from unittest.mock import Mock, patch

from galaxia_mail import invites, mime

from test_shared_signin import CAL, MAIL, ME, SharedSignInTest

EVENT = "fixtureevent001"
EID = mime.b64url(f"{EVENT} organizer@example.test".encode())
YES = f"https://calendar.google.com/calendar/event?action=RESPOND&amp;eid={EID}&amp;rst=1"
POST = {"eid": EID, "choice": "1"}
ETAG = '"current"'
PREVIEW = {"title": "Actual Calendar event", "organizer": "organizer@example.test",
           "etag": ETAG, "response": "needsAction"}


class LinksTest(unittest.TestCase):
    def test_only_a_google_calendar_response_link_can_identify_the_event(self):
        self.assertEqual(invites.event_id({"html": f'<a href="{YES}">Yes</a>'}, EID, "1"), EVENT)
        for href in (YES.replace("calendar.google.com", "another.example.test"),
                     YES.replace("rst=1", "rst=1&amp;rst=2"),
                     YES.replace("action=RESPOND", "action=VIEW")):
            with self.subTest(href=href), self.assertRaises(invites.InviteError):
                invites.event_id({"html": f'<a href="{href}">Yes</a>'}, EID, "1")


class InviteResponseTest(SharedSignInTest):
    def setUp(self):
        super().setUp()
        self.invite = self.g.deliver("Host <organizer@example.test>", "Calendar invite", "Invitation",
                                     html=f'<a href="{YES}">Yes</a>')
        self.cal.set_client(self.g.client())
        self.cal.save(ME, "rt-good", MAIL + CAL, self.g.client())
        self.start()
        self.app.sync()
        thread = self.ask("GET", "thread", query={"id": self.invite["threadId"]})
        self.body = {**POST, "message": thread["thread"]["messages"][0]["id"]}
        receiving = {"email": ME, "self": True, "responseStatus": "needsAction"}
        guest = {"email": "guest@example.test", "responseStatus": "tentative"}
        self.event = {"id": EVENT, "etag": ETAG, "summary": PREVIEW["title"],
                      "organizer": {"email": PREVIEW["organizer"]}, "attendees": [receiving, guest]}
        self.session = Mock()
        self.session.get.return_value = Mock(status_code=200, **{"json.return_value": self.event})
        self.session.patch.return_value = Mock(status_code=200, **{"json.return_value": {
            **self.event, "etag": '"updated"', "attendees": [{**receiving, "responseStatus": "accepted"}, guest]}})
        session_patch = patch("google.auth.transport.requests.AuthorizedSession")
        self.sessions = session_patch.start()
        self.addCleanup(session_patch.stop)
        self.sessions.return_value.__enter__.return_value = self.session

    def respond(self, **changes):
        return self.fake.json(self.inst, "POST", "invite/respond", {**self.body, "etag": ETAG, **changes})

    def test_preview_returns_calendar_details_without_responding(self):
        self.assertEqual(self.fake.json(self.inst, "POST", "invite/preview", self.body), (200, PREVIEW))
        self.session.patch.assert_not_called()

    def test_reply_requires_the_reviewed_version_even_when_already_accepted(self):
        self.assertEqual(self.respond(etag="")[0], 403)
        self.sessions.assert_not_called()
        self.event.update(etag='"different"', summary="Changed Calendar event")
        self.assertEqual(self.respond(), (403, {"error": "refused",
                                               "message": "The invitation changed. Check the event before responding again."}))
        self.event["attendees"][0]["responseStatus"] = "accepted"
        self.assertEqual(self.respond()[0], 403)
        self.session.patch.assert_not_called()

    def test_uses_the_receiving_accounts_calendar_and_updates_only_its_attendee(self):
        self.assertEqual(self.respond(), (200, {**PREVIEW, "etag": '"updated"', "response": "accepted"}))
        path = f"{invites.CALENDAR_API}/calendars/primary/events/{EVENT}"
        self.session.get.assert_called_once_with(path, timeout=12, allow_redirects=False)
        self.session.patch.assert_called_once_with(path, params={"sendUpdates": "all"},
            headers={"If-Match": '"current"'}, json={"attendeesOmitted": True, "attendees": [
                {"email": ME, "responseStatus": "accepted"}]}, timeout=12, allow_redirects=False)
        self.assertEqual(self.sessions.call_args.args[0].scopes, CAL)

    def test_a_different_link_or_a_disconnected_calendar_cannot_write(self):
        self.assertEqual(self.respond(choice="2")[0], 403)
        self.cal.leave(ME)
        self.assertEqual(self.respond()[0], 403)
        self.sessions.assert_not_called()

    def test_no_write_for_a_forwarded_invite_or_an_unmatched_event(self):
        for change in ({"attendees": [{"email": "other@example.test", "self": True}]},
                       {"id": "anotherfixture"}, {"status": "cancelled"}, {"organizer": {}}):
            with self.subTest(change=change):
                self.session.get.return_value.json.return_value = {**self.event, **change}
                self.assertEqual(self.respond()[0], 403)
        self.session.patch.assert_not_called()

    def test_an_already_saved_response_needs_no_write(self):
        self.event["attendees"][0]["responseStatus"] = "accepted"
        self.assertEqual(self.respond(), (200, {**PREVIEW, "response": "accepted"}))
        self.session.patch.assert_not_called()

    def test_a_concurrent_change_or_unconfirmed_response_is_reported(self):
        self.session.patch.return_value.status_code = 412
        self.assertEqual(self.respond()[0], 403)
        self.session.patch.return_value.status_code = 200
        self.session.patch.return_value.json.return_value = self.event
        self.assertEqual(self.respond()[0], 403)
