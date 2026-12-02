from datetime import date
from decimal import Decimal

import pytest

import settings
from domains.accounts.models import Account
from domains.configs.services import selected_currency
from domains.entries.services import EntryService
from services.sync.service import ClientSyncService

from tests.factories import make_account, make_user


class FakeClient:
    url = "https://client.test"

    def __init__(self, entries=()):
        self.entries = list(entries)
        self.sent = None
        self.deleted = []

    def is_secure(self):
        return True

    def put_user(self, username, data):
        self.sent = (username, data)

    def get_entries(self, username):
        return self.entries

    def delete_entries(self, username, ids):
        self.deleted.extend(ids)


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setattr(settings, "CLIENT_URL", "https://client.test")
    monkeypatch.setattr(settings, "CLIENT_SYNC_TOKEN", "token")
    user = make_user()
    food = make_account(user, "food", Account.RESULT_EXPENSES)
    cash = make_account(user, "cash")
    entry = {"id": 7, "date": "2026-05-05", "acc_dr": food, "acc_cr": cash,
             "currency": selected_currency(user).id, "total": "12.34", "comment": "x"}
    return user, entry


def imported(user):
    return EntryService(user, selected_currency(user)).list_month_entries(date(2026, 5, 1))


@pytest.mark.parametrize("broken", [False, True])
def test_progress(setup, broken):
    user, entry = setup
    client = FakeClient([entry])
    steps = []

    def report(step):
        steps.append(step)
        if broken:
            raise RuntimeError("the interface is gone")

    result = ClientSyncService(user, api=client, on_progress=report).sync()

    assert steps == [
        "sending accounts and currencies",
        "receiving entries",
        "checking entry 1 of 1",
        "receiving entries",
        "checking entry 1 of 1",
        "importing 1 entries",
        "removing the entries from the client",
    ]
    # reporting the progress never gets in the way of the exchange
    assert not result.error and client.deleted == [7]


def test_exchange(setup):
    user, entry = setup
    client = FakeClient([entry])

    result = ClientSyncService(user, api=client).sync()

    username, data = client.sent
    assert username == "alice"
    assert data["password_hash"].startswith("!")
    assert [(a["name"], a["group"], a["depth"]) for a in data["accounts"]] == [("cash", "Assets", 0), ("food", "Expenses", 0)]
    assert [(c["name"], c["selected"]) for c in data["currencies"]] == [("eur", True)]
    assert (len(result.imported), result.failed, result.error) == (1, [], "")
    assert client.deleted == [7]
    assert [(e.debit, e.credit, e.total) for e in imported(user)] == [("food", "cash", Decimal("12.34"))]


@pytest.mark.parametrize("change", [{}, {"total": 12}, {"total": "-5"}, {"total": 12.5}, {"comment": ""}, {"date": "2026-5-5"}])
def test_accepted_entries(setup, change):
    user, entry = setup
    result = ClientSyncService(user, api=FakeClient([{**entry, **change}])).sync()
    assert (len(result.imported), result.failed) == (1, [])


@pytest.mark.parametrize(
    "change",
    [{"total": 12.34}, {"total": "1.2345"}, {"total": "abc"}, {"total": "NaN"}, {"total": "1000000000000"}, {"total": None},
     {"comment": None}, {"comment": "a" * 1025}, {"date": "2026-13-01"}, {"date": None}, {"acc_dr": 999999}],
)
def test_rejected_entries_stay_on_the_client(setup, change):
    user, entry = setup
    client = FakeClient([{**entry, **change}])
    result = ClientSyncService(user, api=client).sync()
    assert (result.imported, len(result.failed), client.deleted) == ([], 1, [])
    assert imported(user) == []


def test_accounts_of_other_users_are_rejected(setup):
    user, entry = setup
    foreign = make_account(make_user("bob"), "bobs")
    result = ClientSyncService(user, api=FakeClient([{**entry, "acc_dr": foreign}])).sync()
    assert len(result.failed) == 1


def test_disabled_without_configuration():
    client = FakeClient()
    result = ClientSyncService(make_user(), api=client).sync()
    assert (client.sent, result.imported) == (None, [])


def test_only_one_sync_at_a_time(setup):
    user, entry = setup
    second_client = FakeClient([entry])
    second_results = []

    class SyncingTwice(FakeClient):
        def get_entries(self, username):
            if not second_results:
                second_results.append(ClientSyncService(user, api=second_client).sync())
            return self.entries

    first = ClientSyncService(user, api=SyncingTwice([entry])).sync()

    assert [(r.busy, r.imported) for r in second_results] == [(True, [])]
    assert second_client.sent is None
    assert (first.busy, len(first.imported), len(imported(user))) == (False, 1, 1)
    # the lock is free again
    assert not ClientSyncService(user, api=FakeClient()).sync().busy


def test_fetch_imports_nothing(setup):
    user, entry = setup
    client = FakeClient([entry])
    result = ClientSyncService(user, api=client).fetch()
    assert [(e.id, e.debit, e.credit, e.total) for e in result.pending] == [(7, "food", "cash", Decimal("12.34"))]
    assert (result.imported, client.deleted, imported(user)) == ([], [], [])


def test_import_only_the_accepted_entries_still_on_the_client(setup):
    user, entry = setup
    client = FakeClient([entry, {**entry, "id": 8}])
    result = ClientSyncService(user, api=client).import_entries([7, 9])
    assert (len(result.imported), client.deleted, len(imported(user))) == (1, [7], 1)


def test_discard(setup):
    user, entry = setup
    client = FakeClient([entry])
    ClientSyncService(user, api=client).discard([7])
    assert (client.deleted, imported(user)) == ([7], [])
