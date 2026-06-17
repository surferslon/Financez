from datetime import datetime, date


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
