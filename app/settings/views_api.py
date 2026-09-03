from accounts.models import Account
from currencies.models import Currency
from rest_framework.decorators import api_view
from rest_framework.response import Response

ACCOUNT_EDITABLE_FIELDS = {"name", "parent", "order", "acc_type", "results"}


@api_view(["POST"])
def change_field(request):
    acc_field = request.POST.get("acc_field")
    if acc_field not in ACCOUNT_EDITABLE_FIELDS:
        return Response({"error": "field is not editable"}, status=400)
    acc_pk = request.POST.get("acc_pk")
    new_value = request.POST.get("value")
    updated = Account.objects.filter(pk=acc_pk, user=request.user).update(**{acc_field: new_value})
    if not updated:
        return Response({"error": "not found"}, status=404)
    return Response()


@api_view(["POST"])
def change_currency(request):
    currency = Currency.objects.get(user=request.user, pk=request.POST.get("cur_pk"))
    currency.selected = True
    currency.save()
    return Response()
