from datetime import date
from decimal import Decimal

import pytest

from domains.accounts.models import Account
from domains.accounts.services import list_account_groups, list_balance_groups, set_account_symbol
from domains.configs.services import selected_currency
from domains.entries.entities import GroupTotal
from domains.entries.periods import shift_month
from domains.entries.services import EntryService
from domains.entries.totals import EntryTotals
from domains.users.services import find_user, list_users
from infra.errors import ValidationError

from tests.factories import make_account, make_entry, make_user


def test_shift_month_over_year_boundary():
    assert shift_month(date(2026, 1, 1), -1) == date(2025, 12, 1)
    assert shift_month(date(2026, 12, 1), 1) == date(2027, 1, 1)


def test_services_return_entities_of_the_user():
    user = make_user("alice", "eur")
    other = make_user("bob", "usd")
    food = make_account(user, "food", Account.RESULT_EXPENSES)
    fruit = make_account(user, "fruit", Account.RESULT_EXPENSES, parent=food)
    cash = make_account(user, "cash")
    make_entry(user, date(2026, 3, 31), fruit, cash, 5)
    currency = selected_currency(user)

    assert list_users() == [user, other]
    assert (find_user("bob"), find_user("nobody")) == (other, None)
    assert currency.name == "eur"
    (entry,) = EntryService(user, currency).list_month_entries(date(2026, 3, 1))
    assert (entry.debit, entry.credit, entry.total) == ("fruit", "cash", 5)
    expenses = next(group for group in list_account_groups(user) if group.label == "Expenses")
    assert [(a.name, [child.name for child in a.children]) for a in expenses.accounts] == [("food", ["fruit"])]
    assert not any(group.accounts for group in list_account_groups(other))
    (assets,) = list_balance_groups(user, currency)
    assert (assets.label, assets.total, [balance.account for balance in assets.balances]) == ("Assets", -5, ["cash"])
    assert list_balance_groups(other, selected_currency(other)) == []


def test_symbols_of_main_accounts():
    user = make_user("alice", "eur")
    food = make_account(user, "food", Account.RESULT_EXPENSES)
    fruit = make_account(user, "fruit", Account.RESULT_EXPENSES, parent=food)
    cash = make_account(user, "cash")
    make_entry(user, date(2026, 3, 1), fruit, cash, 5)
    make_entry(user, date(2026, 3, 2), food, cash, 2)

    def march():
        return EntryTotals(user, selected_currency(user)).list_group_totals_by_period(date(2026, 1, 1), date(2027, 1, 1))[date(2026, 3, 1)]

    assert march() == ([], [GroupTotal("food", "", Decimal(7))])
    set_account_symbol(user, food, "#")
    set_account_symbol(user, food, "@")
    assert march() == ([], [GroupTotal("food", "@", Decimal(7))])
    set_account_symbol(user, food, "")
    assert march()[1][0].symbol == ""

    stranger = make_user("bob")
    for owner, account, symbol in ((user, food, "ab"), (user, food, " "), (user, food, "ä"), (user, fruit, "@"), (stranger, food, "@")):
        with pytest.raises(ValidationError):
            set_account_symbol(owner, account, symbol)


def test_expenses_include_the_main_account():
    user = make_user("alice", "eur")
    housing = make_account(user, "housing", Account.RESULT_EXPENSES)
    rent = make_account(user, "rent", Account.RESULT_EXPENSES, parent=housing)
    power = make_account(user, "power", Account.RESULT_EXPENSES, parent=housing)
    cash = make_account(user, "cash")
    for day, account, total in ((1, power, 3), (2, rent, 10), (3, housing, 1)):
        make_entry(user, date(2026, 3, day), account, cash, total)

    months = EntryTotals(user, selected_currency(user)).list_expenses_by_period(date(2026, 1, 1), date(2027, 1, 1))

    (main,) = months[date(2026, 3, 1)]
    assert (main.account, main.total, [e.debit for e in main.entries]) == ("housing", 14, ["power", "rent", "housing"])
    assert [(child.account, child.total, len(child.entries)) for child in main.children] == [("rent", 10, 1), ("power", 3, 1)]


def test_incomes_are_grouped_by_the_credited_accounts():
    user = make_user("alice", "eur")
    work = make_account(user, "work", Account.RESULT_INCOMES)
    wage = make_account(user, "wage", Account.RESULT_INCOMES, parent=work)
    cash = make_account(user, "cash")
    food = make_account(user, "food", Account.RESULT_EXPENSES)
    for day, account, total in ((1, wage, 10), (2, work, 1)):
        make_entry(user, date(2026, 3, day), cash, account, total)
    # an expense is no income, no matter which accounts it uses
    make_entry(user, date(2026, 3, 3), food, cash, 7)

    months = EntryTotals(user, selected_currency(user)).list_incomes_by_period(date(2026, 1, 1), date(2027, 1, 1))

    (main,) = months[date(2026, 3, 1)]
    assert (main.account, main.total, [e.credit for e in main.entries]) == ("work", 11, ["wage", "work"])
    assert [(child.account, child.total) for child in main.children] == [("wage", 10)]


def test_adding_an_entry():
    user = make_user("alice", "eur")
    food = make_account(user, "food", Account.RESULT_EXPENSES)
    cash = make_account(user, "cash")
    foreign = make_account(make_user("bob"), "bank")
    entries = EntryService(user, selected_currency(user))

    entry = entries.add_entry(" 2026-03-05 ", food, cash, "12,50", "lunch")

    assert (entry.date, entry.debit, entry.credit, entry.total) == (date(2026, 3, 5), "food", "cash", Decimal("12.50"))
    # the balances are updated
    (assets,) = list_balance_groups(user, selected_currency(user))
    assert assets.total == Decimal("-12.50")
    for values in (
        ("05.03.2026", food, cash, "1", ""),
        ("2026-03-05", food, cash, "1.0001", ""),
        ("2026-03-05", food, cash, "", ""),
        ("2026-03-05", food, foreign, "1", ""),
        ("2026-03-05", food, cash, "1", "x" * 1025),
    ):
        with pytest.raises(ValidationError):
            entries.add_entry(*values)
    assert entries.list_month_entries(date(2026, 3, 1)) == [entry]
