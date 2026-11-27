from dataclasses import dataclass
from datetime import date

from domains.entries.entities import PeriodResult
from domains.entries.periods import first_of_month, first_of_year, shift_month
from domains.entries.totals import EntryTotals

YEARS = 5


@dataclass(frozen=True)
class Report:
    """The periods of a chart with the totals per account and per main account of every one of them."""

    periods: list[PeriodResult]
    totals: tuple[dict, dict]
    groups: dict


def month_report(user, currency, year):
    """The twelve months of the year."""
    months = [date(year, number, 1) for number in range(1, 13)]
    intervals = [(month, shift_month(month, 1)) for month in months]
    return _report(user, currency, intervals, first_of_month)


def year_report(user, currency, year, count=YEARS):
    """The `count` years up to and including `year`."""
    years = [date(number, 1, 1) for number in range(year - count + 1, year + 1)]
    intervals = [(first, date(first.year + 1, 1, 1)) for first in years]
    return _report(user, currency, intervals, first_of_year)


def _report(user, currency, intervals, period):
    """`intervals` are the half-open periods of the chart, `period` groups a date as in `EntryTotals`."""
    entries = EntryTotals(user, currency)
    date_from, date_to = intervals[0][0], intervals[-1][1]
    return Report(
        [PeriodResult(first, *entries.period_totals(first, until)) for first, until in intervals],
        (
            entries.list_incomes_by_period(date_from, date_to, period),
            entries.list_expenses_by_period(date_from, date_to, period),
        ),
        entries.list_group_totals_by_period(date_from, date_to, period),
    )
