from datetime import date, datetime

from accounts.models import Account
from django.db.models import Sum
from entries.models import Entry


def get_period_results(date_from, date_to, user, currency):
    incomes_sum = (
        Entry.objects.filter(
            date__gte=date_from,
            date__lte=date_to,
            user=user,
            acc_cr__results=Account.RESULT_INCOMES,
            currency=currency,
        ).aggregate(sum=Sum("total"))["sum"]
        or 0
    )
    expenses_sum = (
        Entry.objects.filter(
            date__gte=date_from,
            date__lte=date_to,
            user=user,
            acc_dr__results=Account.RESULT_EXPENSES,
            currency=currency,
        ).aggregate(sum=Sum("total"))["sum"]
        or 0
    )
    inc_sum = round(incomes_sum, 3)
    exp_sum = round(expenses_sum, 3)
    res_sum = round(incomes_sum - expenses_sum, 3)
    return inc_sum, exp_sum, res_sum


def parse_dates(period):
    period = str(period)
    if period.lower() == "total":
        return date(1970, 1, 1), date.today()
    if len(period) == 4 and period.isdigit():
        year = int(period)
        period_from = date(year, 1, 1)
        period_to = date(year + 1, 1, 1)
        return period_from, period_to
    dt = datetime.strptime(period, "%Y.%m")
    period_from = date(dt.year, dt.month, 1)
    if dt.month == 12:
        period_to = date(dt.year + 1, 1, 1)
    else:
        period_to = date(dt.year, dt.month + 1, 1)

    return period_from, period_to
