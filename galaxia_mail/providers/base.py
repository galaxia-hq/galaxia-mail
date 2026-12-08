"""The interface every provider gives the backend. Ids are the provider's own (Gmail's thread and message ids);
labels are Gmail's names for the system ones (INBOX, SENT, DRAFT, SPAM, TRASH, STARRED, UNREAD, IMPORTANT,
CATEGORY_*), which another provider maps to. A thread is {id, history, messages: [message (mime.py's shape)]}."""

from typing import Dict, Iterable, List, Optional, Tuple

SYSTEM_LABELS = ("INBOX", "SENT", "DRAFT", "SPAM", "TRASH", "STARRED", "UNREAD", "IMPORTANT", "CHAT",
                 "CATEGORY_PERSONAL", "CATEGORY_SOCIAL", "CATEGORY_PROMOTIONS", "CATEGORY_UPDATES", "CATEGORY_FORUMS")


class ProviderError(Exception):
    """The provider refused or failed: `kind` says which (offline, auth, gone, not_found, error)."""
    kind = "error"


class Offline(ProviderError):
    kind = "offline"


class AuthExpired(ProviderError):
    """The sign-in no longer works (the token expired or was revoked): the user signs in again."""
    kind = "auth"


class HistoryGone(ProviderError):
    """The change cursor is too old: everything is read again."""
    kind = "gone"


class NotFoundError(ProviderError):
    kind = "not_found"


class Provider:
    name = "base"

    def account(self) -> Dict[str, str]:
        """{address, name} of the signed-in user."""
        raise NotImplementedError

    def send_as(self) -> List[dict]:
        """The addresses the user may send from in this mailbox (Gmail's sendAs list): [{address, name, primary,
        default, signature}]. By default only its own."""
        me = self.account()
        return [{"address": me.get("address", ""), "name": me.get("name", ""), "primary": True, "default": True,
                 "signature": ""}]

    def labels(self) -> List[dict]:
        """[{id, name, type: "system" | "user", color}]."""
        raise NotImplementedError

    def create_label(self, name: str) -> dict:
        raise NotImplementedError

    def list_threads(self, query: str = "", labels: Iterable[str] = (), most: int = 50,
                     page: str = "") -> Tuple[List[Tuple[str, str]], str]:
        """([(thread id, its history mark)], the next page's token or "") -- newest first. `query`: Gmail's search
        syntax."""
        raise NotImplementedError

    def thread(self, tid: str) -> dict:
        raise NotImplementedError

    def label_counts(self, ids: Iterable[str]) -> Dict[str, Dict[str, int]]:
        """The mailbox's own numbers for each label in `ids` (Gmail's labels.get, one call each): {id: {total:
        threads, unread: threads with unread mail, messages}}. A label not there is left out. Not given by a
        provider (NotImplementedError): Mail counts what it keeps."""
        raise NotImplementedError

    def cursor(self) -> str:
        """Where the mailbox is now: what `changes` takes next."""
        raise NotImplementedError

    def changes(self, cursor: str) -> Tuple[List[str], str]:
        """(the threads changed since `cursor`, the new cursor). HistoryGone: too old. A provider whose history
        names the labels each change touched leaves them in `self.touched` (a set), for the numbers of those
        labels to be asked again."""
        raise NotImplementedError

    def modify(self, tids: Iterable[str], add: Iterable[str] = (), remove: Iterable[str] = ()) -> None:
        raise NotImplementedError

    def trash(self, tids: Iterable[str]) -> None:
        raise NotImplementedError

    def untrash(self, tids: Iterable[str]) -> None:
        raise NotImplementedError

    def send(self, raw: bytes, thread_id: str = "") -> Dict[str, str]:
        """The message sent -> {id, thread_id}."""
        raise NotImplementedError

    def save_draft(self, raw: bytes, thread_id: str = "", draft_id: str = "") -> Dict[str, str]:
        """A draft kept in the mailbox's Drafts (made, or `draft_id`'s replaced) -> {id, message_id, thread_id}."""
        raise NotImplementedError

    def delete_draft(self, draft_id: str) -> None:
        raise NotImplementedError

    def drafts(self) -> List[Dict[str, str]]:
        """[{id, message_id, thread_id}]"""
        raise NotImplementedError

    def attachment(self, message_id: str, attachment_id: str) -> bytes:
        raise NotImplementedError

    def close(self) -> None:
        pass
