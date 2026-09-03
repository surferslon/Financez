from currencies.models import Currency


def get_selected_currency(user):
    try:
        return Currency.objects.get(user=user, selected=True)
    except Currency.DoesNotExist:
        return None
