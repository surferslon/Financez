from datetime import date


def shift_month(month, step):
    years, index = divmod(month.month - 1 + step, 12)
    return date(month.year + years, index + 1, 1)
