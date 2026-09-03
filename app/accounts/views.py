from collections import defaultdict
from datetime import date, datetime

from accounts.forms import NewAccForm
from accounts.models import Account, AccountBalance
from accounts.utils import make_account_tree
from currencies.models import Currency
from django.db.models import Q
from django.urls import reverse
from django.views.generic import CreateView, DeleteView, TemplateView
from financez.mixins import OwnedByUserMixin
from reports.utils import get_period_results
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView


class DelAccView(OwnedByUserMixin, DeleteView):
    model = Account

    def get_success_url(self, **kwargs):
        return reverse("settings", args=(self.request.POST.get("section"),))


class NewAccView(CreateView):
    model = Account
    form_class = NewAccForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        kwargs["section"] = self.request.POST.get("results")
        return kwargs

    def form_valid(self, form):
        form.instance.user = self.request.user
        return super().form_valid(form)

    def get_success_url(self, **kwargs):
        return reverse("settings", args=(self.request.POST.get("results"),))


class AccountListView(ListAPIView):
    def get(self, request):
        user = request.user
        account_list = make_account_tree(user)
        categorized_dict = {
            "assets": [acc for acc in account_list if acc["results"] == "ast"],
            "expenses": [acc for acc in account_list if acc["results"] == "exp"],
            "plans": [acc for acc in account_list if acc["results"] == "pln"],
            "incomes": [acc for acc in account_list if acc["results"] == "inc"],
            "debts": [acc for acc in account_list if acc["results"] == "dbt"],
        }
        return Response(categorized_dict)


class ResultsView(APIView):
    def get(self, request):
        user = request.user
        currency = Currency.objects.get(user=user, selected=True)
        res = (
            AccountBalance.objects.filter(
                Q(acc__results=Account.RESULT_ASSETS) | Q(acc__results=Account.RESULT_PLANS) | Q(acc__results=Account.RESULT_DEBTS),
                currency=currency,
                acc__user=user,
            )
            .exclude(total=0)
            .values(
                "acc__name",
                "acc__results",
                "total",
                "acc__parent__name",
                "acc__parent__order",
            )
            .order_by("acc__order")
        )

        today = datetime.now()
        period_from = request.GET.get("period-from", date(today.year, 1, 1))
        period_to = request.GET.get("period-to", today)
        if isinstance(period_from, str):
            period_from = datetime.strptime(period_from, "%Y-%m-%d")
        if isinstance(period_to, str):
            period_to = datetime.strptime(period_to, "%Y-%m-%d")
        resp_dict = defaultdict(list)
        inc_sum, exp_sum, res_sum = get_period_results(period_from, period_to, user, currency)
        resp_dict["period_results"] = {"incomes": f"{inc_sum:.3f}", "expenses": f"{exp_sum:.3f}", "result": f"{res_sum:.3f}"}
        for row in res:
            resp_dict[row["acc__results"]].append(
                {
                    "name": (f"{row['acc__parent__name']}: {row['acc__name']}" if row["acc__parent__name"] else row["acc__name"]),
                    "sum": f"{row['total']:.3f}",
                }
            )

        return Response(resp_dict)


class ModalAccountsListView(TemplateView):
    template_name = "entries/modal_accounts.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["result_types"] = Account.TEMPLATE_RESULT_TYPES
        context["account_list"] = make_account_tree(self.request.user)
        return context
