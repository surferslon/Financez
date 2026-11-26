from currencies.models import Currency
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction


class RegistrationForm(UserCreationForm):
    currency = forms.CharField(max_length=255)

    class Meta:
        model = get_user_model()
        fields = ("username", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update({"placeholder": "username"})
        self.fields["password1"].widget.attrs.update({"placeholder": "password"})
        self.fields["password2"].widget.attrs.update({"placeholder": "confirm"})
        self.fields["currency"].widget.attrs.update({"placeholder": "currency, e.g. EUR"})

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            Currency.objects.create(name=self.cleaned_data["currency"], user=user, selected=True)
        return user
