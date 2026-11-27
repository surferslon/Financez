from datetime import date


def first_of_month(day):
    return day.replace(day=1)


def first_of_year(day):
    return day.replace(month=1, day=1)


def shift_month(month, step):
    years, index = divmod(month.month - 1 + step, 12)
    return date(month.year + years, index + 1, 1)
