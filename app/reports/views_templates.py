from datetime import date, datetime

from accounts.models import Account, AccountBalance
from currencies.utils import get_selected_currency
from django.db.models import Q
from django.views.generic import TemplateView
from entries.services import ClientSyncService


class MainView(TemplateView):
    template_name = "reports/index.html"

    def _get_accounts_balances(self, user, currency):
        return (
            AccountBalance.objects.filter(
                Q(acc__results=Account.RESULT_ASSETS) | Q(acc__results=Account.RESULT_PLANS) | Q(acc__results=Account.RESULT_DEBTS),
                currency=currency,
                acc__user=user,
            )
            .exclude(total=0)
            .values("acc__name", "acc__results", "total", "acc__parent__name", "acc__parent__order")
            .order_by("acc__order")
        )

    def _get_period_filter(self, context):
        today = datetime.now()
        context["period_from"] = date(today.year, 1, 1).strftime("%Y-%m-%d")
        context["period_to"] = today.strftime("%Y-%m-%d")

    def get_context_data(self, **kwargs):
        context = super(MainView, self).get_context_data(**kwargs)
        user = self.request.user
        if "sync" in self.request.GET:
            context["sync_result"] = ClientSyncService(user).sync()
        currency = get_selected_currency(user)
        self._get_period_filter(context)
        context["current_cur"] = currency
        context["results_queryset"] = self._get_accounts_balances(user, currency)
        context["result_types"] = Account.TEMPLATE_RESULT_TYPES
        return context
