from accounts.forms import NewAccForm
from accounts.models import Account
from accounts.utils import make_account_tree
from currencies.forms import NewCurForm
from currencies.models import Currency
from currencies.utils import get_selected_currency
from django.views.generic import TemplateView


class SettingsView(TemplateView):
    template_name = "settings/index.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        section = kwargs.get("section", "general")
        user = self.request.user
        context["current_cur"] = get_selected_currency(user)
        context["currencies"] = Currency.objects.filter(user=user)
        context["new_cur_form"] = NewCurForm
        context["account_list_assets"] = make_account_tree(user, "ast")
        context["account_list_plans"] = make_account_tree(user, "pln")
        context["account_list_debts"] = make_account_tree(user, "dbt")
        context["account_list_incomes"] = make_account_tree(user, "inc")
        context["account_list_expenses"] = make_account_tree(user, "exp")
        context["available_parents"] = Account.objects.filter(parent=None, user=user).values("pk", "name")
        context["new_acc_form"] = NewAccForm(section=section, user=user)
        context["section"] = section
        return context
