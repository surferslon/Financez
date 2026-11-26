import json
import logging
from dataclasses import dataclass, field
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from accounts.models import Account
from accounts.utils import make_account_tree
from currencies.models import Currency
from django.conf import settings
from django.db import transaction
from entries.models import Entry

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


class ClientSyncService:
    def __init__(self, user, api=None):
        self.user = user
        self.api = api or ClientApi(settings.CLIENT_URL, settings.CLIENT_SYNC_TOKEN)

    def is_enabled(self):
        if not (settings.CLIENT_URL and settings.CLIENT_SYNC_TOKEN):
            logger.info("Client sync is disabled: CLIENT_URL or CLIENT_SYNC_TOKEN is not set")
            return False
        if not self.api.is_secure():
            logger.error("Client sync is disabled: CLIENT_URL has to use https")
            return False
        return self.user.is_authenticated

    def sync(self):
        result = SyncResult()
        if not self.is_enabled():
            return result
        username = self.user.get_username()
        logger.info("Sync of %r with %s started", username, self.api.url)
        try:
            self._exchange_with_client(username, result)
        except Exception:
            logger.exception("Sync of %r failed, %d entries were imported before the error", username, len(result.imported))
        return result

    def _exchange_with_client(self, username, result):
        data = self._user_data()
        self.api.put_user(username, data)
        logger.info("Sent user %r with %d accounts, %d currencies", username, len(data["accounts"]), len(data["currencies"]))
        imported_ids = []
        entries = self.api.get_entries(username)
        logger.info("Received %d entries", len(entries))
        for data in entries:
            try:
                result.imported.append(self._import_entry(data))
                imported_ids.append(data["id"])
                logger.info("Imported client entry %s as entry %s", data["id"], result.imported[-1].pk)
            except Exception:
                result.failed.append(data)
                logger.exception("Could not import client entry %s", data.get("id"))
        # Only delete after the entries are committed here
        if imported_ids:
            self.api.delete_entries(username, imported_ids)
            logger.info("Removed %d imported entries from the client", len(imported_ids))
        logger.info("Sync of %r finished: %d imported, %d failed", username, len(result.imported), len(result.failed))

    def _user_data(self):
        tree = make_account_tree(self.user)
        accounts = []
        for results, label in Account.RESULT_TYPES:
            nodes = [node for node in tree if node["results"] == results]
            accounts.extend(self._flatten(nodes, str(label).capitalize()))
        currencies = list(Currency.objects.filter(user=self.user).values("id", "name", "selected"))
        return {"password_hash": self.user.password, "accounts": accounts, "currencies": currencies}

    def _flatten(self, nodes, group, depth=0):
        for node in nodes:
            yield {"id": node["pk"], "name": node["name"], "group": group, "depth": depth}
            yield from self._flatten(node.get("subaccs", []), group, depth + 1)

    @transaction.atomic
    def _import_entry(self, data):
        entry = Entry(
            user=self.user,
            date=data["date"],
            acc_dr=Account.objects.get(pk=data["acc_dr"], user=self.user),
            acc_cr=Account.objects.get(pk=data["acc_cr"], user=self.user),
            currency=Currency.objects.get(pk=data["currency"], user=self.user),
            total=data["total"],
            comment=data["comment"],
        )
        entry.full_clean()
        entry.save()
        return entry
