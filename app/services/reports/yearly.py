from datetime import date

from domains.entries.entities import MonthResult
from domains.entries.periods import shift_month
from domains.entries.services import EntryService


def list_year_results(user, currency, year):
    months = (date(year, number, 1) for number in range(1, 13))
    entries = EntryService(user, currency)
    return [MonthResult(month, *entries.period_totals(month, shift_month(month, 1))) for month in months]


def list_year_expenses(user, currency, year):
    """Return the expenses per account for the months of the year."""
    return EntryService(user, currency).list_expenses_by_month(date(year, 1, 1), date(year + 1, 1, 1))


def list_year_group_totals(user, currency, year):
    """Return incomes and expenses per main account for the months of the year."""
    return EntryService(user, currency).list_group_totals_by_month(date(year, 1, 1), date(year + 1, 1, 1))
