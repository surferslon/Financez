from datetime import date

from domains.entries.services import EntryService
from infra.errors import ValidationError
from domains.users.use_cases.registration import register_without_password
from textual import work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import Footer, Header, Input, OptionList, Static
from interface.tui.widgets import Menu


class NewUserScreen(Screen):
    """Dismisses with the created user, or with None if cancelled."""

    BINDINGS = [("escape", "cancel", "Back")]

    def compose(self) -> ComposeResult:
        yield Header()
        yield Input(placeholder="username", id="username", max_length=150)
        yield Input(placeholder="currency, e.g. EUR", id="currency", max_length=255)
        yield Static(id="error", markup=False)
        yield Footer()

    def on_input_submitted(self, event: Input.Submitted):
        if event.input.id == "username":
            self.query_one("#currency", Input).focus()
            return
        username, currency = (field.value.strip() for field in self.query(Input))
        self._set_disabled(True)
        self._create(username, currency)

    def action_cancel(self):
        self.dismiss(None)

    def _set_disabled(self, disabled):
        for field in self.query(Input):
            field.disabled = disabled

    @work(thread=True)
    def _create(self, username, currency):
        try:
            user = register_without_password(username, currency)
        except ValidationError as error:
            self.app.call_from_thread(self._show_error, str(error))
        else:
            self.app.call_from_thread(self.dismiss, user)

    def _show_error(self, message):
        self.query_one("#error", Static).update(message)
        self._set_disabled(False)
        self.query_one("#username", Input).focus()


class NewEntryScreen(Screen):
    """Dismisses with the booked entry, or with None if cancelled.

    Enter leads from one field to the next, in the last one it saves.
    """

    BINDINGS = [("escape", "cancel", "Back")]

    def __init__(self, user, currency, accounts):
        """`accounts` are pairs of the id and the label of every account."""
        super().__init__()
        self.user = user
        self.currency = currency
        self.accounts = accounts

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="form"):
            yield Static(f"New entry in {self.currency.name}", classes="title", markup=False)
            yield Input(value=date.today().isoformat(), placeholder="date, YYYY-MM-DD", id="date")
            labels = [label for _, label in self.accounts]
            with Horizontal():
                for list_id, title in (("debit", "Debit"), ("credit", "Credit")):
                    with Vertical():
                        yield Static(title, classes="title")
                        menu = Menu(labels)
                        menu.id = list_id
                        yield menu
            yield Input(placeholder="total", id="total")
            yield Input(placeholder="comment", id="comment", max_length=1024)
            yield Static(id="error", markup=False)
        yield Footer()

    def on_mount(self):
        for menu in self.query(Menu):
            menu.highlighted = 0
        self.query_one("#date", Input).focus()

    def on_input_submitted(self, event: Input.Submitted):
        if event.input.id == "date":
            self.query_one("#debit", Menu).focus()
        elif event.input.id == "total":
            self.query_one("#comment", Input).focus()
        else:
            self._submit()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected):
        self.query_one("#credit" if event.option_list.id == "debit" else "#total").focus()

    def action_cancel(self):
        self.dismiss(None)

    def _submit(self):
        day, total, comment = (self.query_one(f"#{name}", Input).value for name in ("date", "total", "comment"))
        debit, credit = (self.accounts[self.query_one(f"#{name}", Menu).highlighted][0] for name in ("debit", "credit"))
        # no second entry by pressing enter again
        self._set_disabled(True)
        self._create(day, debit, credit, total, comment)

    def _set_disabled(self, disabled):
        for widget in (*self.query(Input), *self.query(Menu)):
            widget.disabled = disabled

    @work(thread=True)
    def _create(self, *values):
        try:
            entry = EntryService(self.user, self.currency).add_entry(*values)
        except ValidationError as error:
            self.app.call_from_thread(self._show_error, str(error))
        else:
            self.app.call_from_thread(self.dismiss, entry)

    def _show_error(self, message):
        self.query_one("#error", Static).update(message)
        self._set_disabled(False)
        # back to the field which is most likely wrong
        self.query_one("#date" if "date" in message else "#total", Input).focus()


class SymbolScreen(ModalScreen):
    """Dismisses with the typed symbol, "" to remove it, or None if cancelled."""

    BINDINGS = [("escape", "cancel", "Back")]

    def __init__(self, name, symbol):
        super().__init__()
        self.account_name = name
        self.symbol = symbol

    def compose(self) -> ComposeResult:
        yield Static(f"Symbol for {self.account_name} (empty: none), for example @", markup=False)
        yield Input(value=self.symbol, max_length=1)
        yield Footer()

    def on_input_submitted(self, event: Input.Submitted):
        self.dismiss(event.value)

    def action_cancel(self):
        self.dismiss(None)
