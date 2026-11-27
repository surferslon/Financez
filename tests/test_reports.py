from datetime import date
from decimal import Decimal

from domains.accounts.models import Account
from domains.configs.services import selected_currency
from services.reports.yearly import YEARS, month_report, year_report

from tests.factories import make_account, make_entry, make_user


def test_month_results():
    user = make_user()
    assets = make_account(user, "assets")
    incomes = make_account(user, "incomes", Account.RESULT_INCOMES)
    expenses = make_account(user, "expenses", Account.RESULT_EXPENSES)
    make_entry(user, date(2026, 1, 31), assets, incomes, Decimal("52.321"))
    make_entry(user, date(2026, 1, 1), expenses, assets, Decimal("11.456"))
    make_entry(user, date(2026, 2, 1), expenses, assets, Decimal("5.123"))
    make_entry(user, date(2025, 12, 31), expenses, assets, Decimal("1"))

    results = month_report(user, selected_currency(user), 2026).periods

    assert len(results) == 12
    january, february = results[:2]
    assert (january.incomes, january.expenses, january.result) == (Decimal("52.321"), Decimal("11.456"), Decimal("40.865"))
    assert (february.incomes, february.expenses, february.result) == (0, Decimal("5.123"), Decimal("-5.123"))
    assert [(total.account, total.total) for total in month_report(user, selected_currency(user), 2026).totals[1][date(2026, 1, 1)]] == [
        ("expenses", Decimal("11.456"))
    ]


def test_year_results():
    user = make_user()
    assets = make_account(user, "assets")
    incomes = make_account(user, "incomes", Account.RESULT_INCOMES)
    expenses = make_account(user, "expenses", Account.RESULT_EXPENSES)
    make_entry(user, date(2026, 1, 31), assets, incomes, Decimal("10"))
    make_entry(user, date(2026, 7, 1), expenses, assets, Decimal("4"))
    make_entry(user, date(2023, 7, 1), expenses, assets, Decimal("3"))
    # before the shown years
    make_entry(user, date(2026 - YEARS, 7, 1), expenses, assets, Decimal("1"))

    report = year_report(user, selected_currency(user), 2026)

    assert [(period.period, period.incomes, period.expenses) for period in report.periods] == [
        (date(year, 1, 1), 0 if year != 2026 else Decimal("10"), {2023: Decimal("3"), 2026: Decimal("4")}.get(year, 0))
        for year in range(2027 - YEARS, 2027)
    ]
    # the whole year is one period, with the entries of all its months
    (expense,) = report.totals[1][date(2026, 1, 1)]
    assert (expense.account, expense.total, len(expense.entries)) == ("expenses", Decimal("4"), 1)
    assert [group.name for group in report.groups[date(2026, 1, 1)][0]] == ["incomes"]
