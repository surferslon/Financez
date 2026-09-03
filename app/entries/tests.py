from decimal import Decimal

from accounts.models import Account, AccountBalance
from currencies.models import Currency
from django.test import TestCase
from django.utils import timezone
from entries.models import Entry


class EntryModelTests(TestCase):
    def test_balance_updating(self):
        currency = Currency.objects.create(name="rub")
        acc_ast = Account.objects.create(name="assets", results=Account.RESULT_ASSETS)
        acc_inc = Account.objects.create(name="incomes", results=Account.RESULT_INCOMES)
        first_sum = Decimal("12.321")
        second_sum = Decimal("11.456")
        Entry.objects.create(
            date=timezone.now(),
            acc_dr=acc_ast,
            acc_cr=acc_inc,
            total=first_sum,
            currency=currency,
        )
        acc_ast_balance = AccountBalance.objects.get(acc=acc_ast)
        acc_inc_balance = AccountBalance.objects.get(acc=acc_inc)
        self.assertEqual(acc_ast_balance.total, first_sum)
        self.assertEqual(acc_inc_balance.total, -1 * first_sum)
        Entry.objects.create(
            date=timezone.now(),
            acc_dr=acc_ast,
            acc_cr=acc_inc,
            total=second_sum,
            currency=currency,
        )
        acc_ast_balance = AccountBalance.objects.get(acc=acc_ast)
        acc_inc_balance = AccountBalance.objects.get(acc=acc_inc)
        self.assertEqual(acc_ast_balance.total, first_sum + second_sum)
        self.assertEqual(acc_inc_balance.total, -1 * (first_sum + second_sum))
