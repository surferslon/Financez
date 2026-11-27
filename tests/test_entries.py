from datetime import date
from decimal import Decimal

from infra.db import session
from domains.accounts.models import Account, AccountBalance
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
