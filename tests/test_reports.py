from datetime import date
from decimal import Decimal

from domains.accounts.models import Account
from domains.configs.services import selected_currency
from services.reports.yearly import list_year_results

from tests.factories import make_account, make_entry, make_user


def test_year_results():
    user = make_user()
    assets = make_account(user, "assets")
    incomes = make_account(user, "incomes", Account.RESULT_INCOMES)
    expenses = make_account(user, "expenses", Account.RESULT_EXPENSES)
    make_entry(user, date(2026, 1, 31), assets, incomes, Decimal("52.321"))
    make_entry(user, date(2026, 1, 1), expenses, assets, Decimal("11.456"))
    make_entry(user, date(2026, 2, 1), expenses, assets, Decimal("5.123"))
    make_entry(user, date(2025, 12, 31), expenses, assets, Decimal("1"))

    results = list_year_results(user, selected_currency(user), 2026)

    assert len(results) == 12
    january, february = results[:2]
    assert (january.incomes, january.expenses, january.result) == (Decimal("52.321"), Decimal("11.456"), Decimal("40.865"))
    assert (february.incomes, february.expenses, february.result) == (0, Decimal("5.123"), Decimal("-5.123"))
