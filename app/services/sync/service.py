import fcntl
import logging
import os
from contextlib import contextmanager
from dataclasses import dataclass, field

import settings
from infra.db import session
from infra.errors import ValidationError
from domains.accounts.models import Account
from domains.accounts.services import list_account_groups
from domains.configs.services import list_currencies
from domains.currencies.models import Currency
from domains.entries.balances import update_balance
from domains.entries.entities import Entry
from domains.entries.models import Entry as EntryModel
from domains.entries.validation import EntryRules
from domains.users.services import password_hash
from services.sync.api import ClientApi
from sqlalchemy import select

logger = logging.getLogger(__name__)


@dataclass
class SyncResult:
    # the entries of the client to be confirmed, with their client ids
    pending: list = field(default_factory=list)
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
        """Fetch the entries of the client and import all of them."""
        result = self.fetch()
        if result.pending and not result.error:
            imported = self.import_entries([entry.id for entry in result.pending])
            result.imported, result.failed, result.error = imported.imported, imported.failed, imported.error
        return result

    def fetch(self):
        """Send the accounts to the client and return its entries in `pending`, with the client ids as ids."""
        return self._locked("fetch", self._fetch)

    def import_entries(self, ids):
        """Import the entries of the client with these ids, and remove them from the client."""
        return self._locked("import", lambda username, result: self._import(username, result, set(ids)))

    def discard(self, ids):
        """Remove the entries of the client with these ids without importing them."""
        return self._locked("discard", lambda username, result: self._discard(username, list(ids)))

    def _locked(self, name, action):
        result = SyncResult()
        if not self.is_enabled():
            return result
        username = self.user.username
        # two syncs at the same time would import the entries of the client twice
        with _exclusive_lock() as locked:
            if not locked:
                result.busy = True
                logger.info("Sync %s of %r skipped, another sync is running", name, username)
                return result
            logger.info("Sync %s of %r with %s started", name, username, self.api.url)
            try:
                action(username, result)
            except Exception as error:
                result.error = str(error) or type(error).__name__
                logger.exception("Sync %s of %r failed, %d entries were imported before the error", name, username, len(result.imported))
        return result

    def _progress(self, message):
        if self.on_progress is None:
            return
        try:
            self.on_progress(message)
        except Exception:
            logger.exception("Could not report the progress of the sync")

    def _fetch(self, username, result):
        self._progress("sending accounts and currencies")
        data = self._user_data()
        self.api.put_user(username, data)
        logger.info("Sent user %r with %d accounts, %d currencies", username, len(data["accounts"]), len(data["currencies"]))
        accounts, models = self._receive(username, result)
        result.pending = [self._entity(model, accounts, client_id) for client_id, model in models]
        logger.info("Sync fetch of %r finished: %d pending, %d failed", username, len(result.pending), len(result.failed))

    def _receive(self, username, result):
        """The names of the accounts, and the valid entries of the client as pairs of the client id and the model."""
        self._progress("receiving entries")
        entries = self.api.get_entries(username)
        logger.info("Received %d entries", len(entries))
        accounts, currencies = self._owned_ids()
        models = []
        for number, data in enumerate(entries, 1):
            self._progress(f"checking entry {number} of {len(entries)}")
            try:
                models.append((data["id"], self._entry_model(data, accounts, currencies)))
            except Exception:
                result.failed.append(data)
                logger.exception("Could not import client entry %s", data.get("id"))
        return accounts, models

    def _import(self, username, result, ids):
        # received again, the client may have changed since the fetch
        accounts, models = self._receive(username, result)
        models = [(client_id, model) for client_id, model in models if client_id in ids]
        if models:
            self._progress(f"importing {len(models)} entries")
            result.imported = self._save([model for _, model in models], accounts)
            for (client_id, _), entry in zip(models, result.imported):
                logger.info("Imported client entry %s as entry %s", client_id, entry.id)
            # Only delete after the entries are committed here
            self._discard(username, [client_id for client_id, _ in models])
        logger.info("Sync import of %r finished: %d imported, %d failed", username, len(result.imported), len(result.failed))

    def _discard(self, username, ids):
        if not ids:
            return
        self._progress("removing the entries from the client")
        self.api.delete_entries(username, ids)
        logger.info("Removed %d entries from the client", len(ids))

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

    def _owned_ids(self):
        """The names of the accounts of the user by id, and the ids of their currencies."""
        with session() as db_session:
            accounts = {a.id: a.name for a in db_session.scalars(select(Account).where(Account.user_id == self.user.id))}
            return accounts, set(db_session.scalars(select(Currency.id).where(Currency.user_id == self.user.id)))

    def _entry_model(self, data, accounts, currencies):
        return EntryModel(
            user_id=self.user.id,
            date=EntryRules.date(data["date"]),
            acc_dr_id=self._owned_id(data["acc_dr"], accounts, "account"),
            acc_cr_id=self._owned_id(data["acc_cr"], accounts, "account"),
            currency_id=self._owned_id(data["currency"], currencies, "currency"),
            total=EntryRules.total(data["total"]),
            comment=EntryRules.comment(data["comment"]),
        )

    @staticmethod
    def _owned_id(pk, owned, name):
        if int(pk) not in owned:
            raise ValidationError(f"Unknown {name}: {pk!r}")
        return int(pk)

    def _save(self, models, accounts):
        """Insert the entries and update the balances of their accounts, all at once."""
        with session() as db_session:
            for model in models:
                db_session.add(model)
            db_session.flush()
            balances = {(model.acc_dr_id, model.currency_id) for model in models}
            balances |= {(model.acc_cr_id, model.currency_id) for model in models}
            for account_id, currency_id in sorted(balances):
                update_balance(db_session, account_id, currency_id)
            return [self._entity(model, accounts, model.id) for model in models]

    @staticmethod
    def _entity(model, accounts, id):
        return Entry(
            id=id,
            date=model.date,
            debit=accounts[model.acc_dr_id],
            credit=accounts[model.acc_cr_id],
            total=model.total,
            comment=model.comment,
        )
