from datetime import date

from domains.entries.services import EntryService
from infra.errors import ValidationError
from domains.users.use_cases.registration import register_without_password
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import Footer, Header, Input, OptionList, Static
from interface.tui.constants import ENTRY_COLUMNS
from interface.tui.widgets import Menu, VimDataTable, entry_row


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


class EntryScreen(Screen):
    """Creates or edits an entry. Dismisses with the saved entry, or with None if cancelled.

    Enter leads from one field to the next, in the last one it saves. / searches the focused list of accounts.
    """

    BINDINGS = [("escape", "cancel", "Back"), ("slash", "search", "Search")]

    def __init__(self, user, currency, accounts, entry=None):
        """`accounts` are pairs of the id and the label of every account, `entry` is the one to edit."""
        super().__init__()
        self.user = user
        self.currency = currency
        self.accounts = accounts
        self.entry = entry

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="form"):
            action = "Edit" if self.entry else "New"
            day, total, comment = self._initial_values()
            yield Static(f"{action} entry in {self.currency.name}", classes="title", markup=False)
            yield Input(value=day, placeholder="date, YYYY-MM-DD", id="date")
            labels = [label for _, label in self.accounts]
            with Horizontal():
                for list_id, title in (("debit", "Debit"), ("credit", "Credit")):
                    with Vertical():
                        yield Static(title, classes="title")
                        menu = Menu(labels)
                        menu.id = list_id
                        yield menu
            yield Input(placeholder="search account", id="search")
            yield Input(value=total, placeholder="total", id="total")
            yield Input(value=comment, placeholder="comment", id="comment", max_length=1024)
            yield Static(id="error", markup=False)
        yield Footer()

    def on_mount(self):
        ids = [account_id for account_id, _ in self.accounts]
        for menu in self.query(Menu):
            menu.highlighted = ids.index(getattr(self.entry, f"{menu.id}_id")) if self.entry else 0
            self.call_after_refresh(menu.scroll_to_highlight)
        self.query_one("#date", Input).focus()

    def _initial_values(self):
        if not self.entry:
            return date.today().isoformat(), "", ""
        total = self.entry.total
        # a third decimal place must not get lost
        digits = 2 if total == round(total, 2) else 3
        return self.entry.date.isoformat(), f"{total:.{digits}f}", self.entry.comment

    def action_search(self):
        # only from a list, in the other fields / is typed
        if not isinstance(self.focused, Menu):
            return
        self.searched = self.focused
        search = self.query_one("#search", Input)
        search.value = ""
        self.add_class("searching")
        search.focus()

    def _end_search(self):
        self.remove_class("searching")
        self.searched.focus()

    def on_input_changed(self, event: Input.Changed):
        if event.input.id != "search" or not event.value:
            return
        text = event.value.casefold()
        labels = [label.casefold() for _, label in self.accounts]
        # names that start with the text come first
        found = next((i for i, label in enumerate(labels) if label.rsplit(" / ", 1)[-1].startswith(text)), None)
        if found is None:
            found = next((i for i, label in enumerate(labels) if text in label), None)
        if found is not None:
            self.searched.highlighted = found

    def on_input_submitted(self, event: Input.Submitted):
        if event.input.id == "search":
            self._end_search()
            # as if the account was chosen in the list
            self.query_one("#credit" if self.searched.id == "debit" else "#total").focus()
        elif event.input.id == "date":
            self.query_one("#debit", Menu).focus()
        elif event.input.id == "total":
            self.query_one("#comment", Input).focus()
        else:
            self._submit()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected):
        self.query_one("#credit" if event.option_list.id == "debit" else "#total").focus()

    def action_cancel(self):
        if self.has_class("searching"):
            self._end_search()
        else:
            self.dismiss(None)

    def _submit(self):
        day, total, comment = (self.query_one(f"#{name}", Input).value for name in ("date", "total", "comment"))
        debit, credit = (self.accounts[self.query_one(f"#{name}", Menu).highlighted][0] for name in ("debit", "credit"))
        # no second entry by pressing enter again
        self._set_disabled(True)
        self._save(day, debit, credit, total, comment)

    def _set_disabled(self, disabled):
        for widget in (*self.query(Input), *self.query(Menu)):
            widget.disabled = disabled

    @work(thread=True)
    def _save(self, *values):
        service = EntryService(self.user, self.currency)
        try:
            entry = service.update_entry(self.entry.id, *values) if self.entry else service.add_entry(*values)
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


class SyncImportScreen(Screen):
    """Dismisses with "import", "discard", or None to keep the entries on the client for later."""

    BINDINGS = [
        # before the table, which would take enter for itself
        Binding("enter", "choose('import')", "Import", priority=True),
        ("d", "choose('discard')", "Decline"),
        ("escape", "choose(None)", "Later"),
    ]

    def __init__(self, entries, failed):
        super().__init__()
        self.entries = entries
        self.failed = failed

    def compose(self) -> ComposeResult:
        yield Header()
        title = f"{len(self.entries)} new entries from the client"
        if self.failed:
            title += f", {len(self.failed)} invalid ones stay there"
        yield Static(title, classes="title", markup=False)
        table = VimDataTable(cursor_type="row")
        table.add_columns(*ENTRY_COLUMNS)
        for entry in self.entries:
            table.add_row(*entry_row(entry))
        yield table
        yield Footer()

    def action_choose(self, choice):
        self.dismiss(choice)
