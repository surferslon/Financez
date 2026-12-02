from datetime import date
from decimal import Decimal

from infra.db import session
from domains.accounts.models import Account, AccountBalance
from domains.configs.services import selected_currency
from domains.entries.services import EntryService
from infra.errors import ValidationError
import pytest
from sqlalchemy import select

from tests.factories import make_account, make_entry, make_user


def balances():
    with session() as db_session:
        return {b.acc_id: b.total for b in db_session.scalars(select(AccountBalance))}


def test_balance_updating():
    user = make_user()
    assets = make_account(user, "assets")
    incomes = make_account(user, "incomes", Account.RESULT_INCOMES)
    first, second = Decimal("12.321"), Decimal("11.456")

    make_entry(user, date(2026, 1, 1), assets, incomes, first)
    assert balances() == {assets: first, incomes: -first}

    make_entry(user, date(2026, 1, 2), assets, incomes, second)
    assert balances() == {assets: first + second, incomes: -first - second}


def test_updating_an_entry():
    user, other = make_user(), make_user("bob")
    cash, bank, food = (make_account(user, name) for name in ("cash", "bank", "food"))
    foreign = make_account(other, "foreign")
    pk = make_entry(user, date(2026, 1, 1), food, cash, Decimal(5))
    service = EntryService(user, selected_currency(user))

    entry = service.update_entry(pk, "2026-02-03", food, bank, "7,50", "lunch")

    assert (entry.id, entry.date, entry.debit, entry.credit, entry.comment) == (pk, date(2026, 2, 3), "food", "bank", "lunch")
    expected = {food: Decimal("7.5"), bank: Decimal("-7.5"), cash: 0}
    assert balances() == expected
    with pytest.raises(ValidationError):
        service.update_entry(pk, "2026-02-03", food, foreign, "1")
    with pytest.raises(ValidationError):
        EntryService(other, selected_currency(other)).update_entry(pk, "2026-02-03", foreign, foreign, "1")
    assert balances() == expected
