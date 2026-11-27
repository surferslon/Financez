import fcntl
import json
import logging
import os
from contextlib import contextmanager
from dataclasses import dataclass, field
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

import settings
from infra.db import session
from infra.errors import ValidationError
from domains.accounts.models import Account
from domains.accounts.services import list_account_groups
from domains.configs.services import list_currencies
from domains.currencies.models import Currency
from domains.entries.balances import save_entry
from domains.entries.entities import Entry
from domains.entries.models import Entry as EntryModel
from domains.entries.validation import EntryRules
from domains.users.services import password_hash
from sqlalchemy import select

logger = logging.getLogger(__name__)


class ClientApi:
    TIMEOUT = 3

    def __init__(self, url, token):
        self.url = url.rstrip("/")
        self.token = token

    def is_secure(self):
        """Password hashes must not travel unencrypted over the network."""
        parts = urlsplit(self.url)
        return parts.scheme == "https" or parts.hostname in ("localhost", "127.0.0.1")

    def put_user(self, username, data):
        self._call("PUT", self._user_path(username), data)

    def get_entries(self, username):
        return self._call("GET", f"{self._user_path(username)}/entries")

    def delete_entries(self, username, ids):
        self._call("POST", f"{self._user_path(username)}/entries/delete", {"ids": ids})

    def _user_path(self, username):
        return f"/api/users/{quote(username, safe='')}"

    def _call(self, method, path, payload=None):
        request = Request(
            self.url + path,
            data=None if payload is None else json.dumps(payload).encode(),
            method=method,
            headers={"Content-Type": "application/json"},
        )
        request.add_unredirected_header("Authorization", f"Bearer {self.token}")
        with urlopen(request, timeout=self.TIMEOUT) as response:
            body = response.read()
        return json.loads(body) if body else None


@dataclass
class SyncResult:
    imported: list = field(default_factory=list)
    failed: list = field(default_factory=list)
    # why the exchange was aborted
    error: str = ""
    # nothing was done, because another sync is running
    busy: bool = False


@contextmanager
def _exclusive_lock():
    """Yield False if somebody else holds the lock. It is released by the system if a process dies."""
    path = os.path.join(os.path.dirname(settings.DATABASE_PATH), "sync.lock")
    with open(path, "a") as lock_file:
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


class ClientSyncService:
    def __init__(self, user, api=None, on_progress=None):
        """`on_progress` is called with a short description of every step of a sync."""
        self.user = user
        self.on_progress = on_progress
        self.api = api or ClientApi(settings.CLIENT_URL, settings.CLIENT_SYNC_TOKEN)

    def is_enabled(self):
        if not (settings.CLIENT_URL and settings.CLIENT_SYNC_TOKEN):
            logger.info("Client sync is disabled: CLIENT_URL or CLIENT_SYNC_TOKEN is not set")
            return False
        if not self.api.is_secure():
            logger.error("Client sync is disabled: CLIENT_URL has to use https")
            return False
        return True

    def sync(self):
        result = SyncResult()
        if not self.is_enabled():
            return result
        username = self.user.username
        # two syncs at the same time would import the entries of the client twice
        with _exclusive_lock() as locked:
            if not locked:
                result.busy = True
                logger.info("Sync of %r skipped, another sync is running", username)
                return result
            logger.info("Sync of %r with %s started", username, self.api.url)
            try:
                self._exchange_with_client(username, result)
            except Exception as error:
                result.error = str(error) or type(error).__name__
                logger.exception("Sync of %r failed, %d entries were imported before the error", username, len(result.imported))
        return result

    def _progress(self, message):
        if self.on_progress is None:
            return
        try:
            self.on_progress(message)
        except Exception:
            # Showing the progress must not abort the exchange, imported entries would stay on the client
            logger.exception("Could not report the progress of the sync")

    def _exchange_with_client(self, username, result):
        self._progress("sending accounts and currencies")
        data = self._user_data()
        self.api.put_user(username, data)
        logger.info("Sent user %r with %d accounts, %d currencies", username, len(data["accounts"]), len(data["currencies"]))
        imported_ids = []
        self._progress("receiving entries")
        entries = self.api.get_entries(username)
        logger.info("Received %d entries", len(entries))
        for number, data in enumerate(entries, 1):
            self._progress(f"importing entry {number} of {len(entries)}")
            try:
                result.imported.append(self._import_entry(data))
                imported_ids.append(data["id"])
                logger.info("Imported client entry %s as entry %s", data["id"], result.imported[-1].id)
            except Exception:
                result.failed.append(data)
                logger.exception("Could not import client entry %s", data.get("id"))
        # Only delete after the entries are committed here
        if imported_ids:
            self._progress("removing the imported entries from the client")
            self.api.delete_entries(username, imported_ids)
            logger.info("Removed %d imported entries from the client", len(imported_ids))
        logger.info("Sync of %r finished: %d imported, %d failed", username, len(result.imported), len(result.failed))

    def _user_data(self):
        accounts = []
        for group in list_account_groups(self.user):
            accounts.extend(self._flatten(group.accounts, group.label))
        currencies = [{"id": c.id, "name": c.name, "selected": c.selected} for c in sorted(list_currencies(self.user), key=lambda c: c.id)]
        return {"password_hash": password_hash(self.user), "accounts": accounts, "currencies": currencies}

    def _flatten(self, accounts, group, depth=0):
        for account in accounts:
            yield {"id": account.id, "name": account.name, "group": group, "depth": depth}
            yield from self._flatten(account.children, group, depth + 1)

    def _import_entry(self, data):
        date = EntryRules.date(data["date"])
        total = EntryRules.total(data["total"])
        comment = EntryRules.comment(data["comment"])
        with session() as db_session:
            account_dr = self._owned(db_session, Account, data["acc_dr"])
            account_cr = self._owned(db_session, Account, data["acc_cr"])
            currency = self._owned(db_session, Currency, data["currency"])
            model = EntryModel(
                user_id=self.user.id,
                date=date,
                acc_dr_id=account_dr.id,
                acc_cr_id=account_cr.id,
                currency_id=currency.id,
                total=total,
                comment=comment,
            )
            save_entry(db_session, model)
            return Entry(id=model.id, date=date, debit=account_dr.name, credit=account_cr.name, total=total, comment=comment)

    def _owned(self, db_session, model_class, pk):
        model = db_session.scalar(select(model_class).where(model_class.id == int(pk), model_class.user_id == self.user.id))
        if model is None:
            raise ValidationError(f"Unknown {model_class.__name__.lower()}: {pk!r}")
        return model
