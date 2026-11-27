from datetime import date

from domains.accounts.services import list_account_groups, list_balance_groups, set_account_symbol
from domains.configs.entities import Currency
from domains.configs.services import CurrencyService, list_currencies, selected_currency
from domains.entries.periods import shift_month
from domains.entries.services import EntryService
from rich.cells import cell_len
from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import DataTable, Static
from textual.worker import get_current_worker
from infra.errors import ValidationError
from interface.tui.screens import SymbolScreen
from services.reports.yearly import list_year_expenses, list_year_group_totals, list_year_results
from interface.tui.widgets import BarChart, VimDataTable, VimTree


# sums of the year, in the order in which they are shown
SUMS = (("Result", "result"), ("Incomes", "incomes"), ("Expenses", "expenses"))

def amount(value):
    return Text(f"{value:.2f}", justify="right")


def entry_row(entry):
    # Text() keeps user input from being interpreted as markup
    return str(entry.date), Text(entry.debit), Text(entry.credit), amount(entry.total), Text(entry.comment)


ENTRY_COLUMNS = ("Date", "Debit", "Credit", "Total", "Comment")


def summary_line(months, balance_groups):
    """The sums of the year, followed by the current balances, each group separated by "||"."""
    if not months:
        return ""
    sections = [" | ".join(f"{label} {sum(getattr(month, name) for month in months):.2f}" for label, name in SUMS)]
    sections += [
        f"{group.label} {group.total:.2f}: " + ", ".join(f"{balance.account} {balance.total:.2f}" for balance in group.balances)
        for group in balance_groups
    ]
    return " || ".join(sections)


def period_bindings(unit):
    return [
        Binding("h,left", "shift(-1)", f"Previous {unit}", key_display="h/←"),
        Binding("l,right", "shift(1)", f"Next {unit}", key_display="l/→"),
    ]


class Pane(Vertical):
    """Content of a tab. Subclasses define `load` (runs in a thread) and `show`."""

    BINDINGS = [("r", "reload", "Reload")]

    def __init__(self, user):
        super().__init__()
        self.user = user

    def focus_content(self):
        self.query_one(self.CONTENT).focus()

    def action_reload(self):
        self._reload(self.request())

    def request(self):
        """The arguments of `load`, read in the event loop."""
        return ()

    # database queries block, so they run in a thread
    @work(thread=True, exclusive=True)
    def _reload(self, request):
        result = self.load(self.user, *request)
        if not get_current_worker().is_cancelled:
            self.app.call_from_thread(self.show, *request, *result)


class ReportsPane(Pane):
    """The chart of a year.

    Enter leads from the selected month to its main accounts, then to the accounts of one of them and to
    their entries.
    Escape goes one step back.
    """

    BINDINGS = [*period_bindings("year"), Binding("escape", "back", "Back", show=False)]
    CONTENT = BarChart

    def __init__(self, user):
        super().__init__(user)
        self.year = date.today().year
        self.expenses = {}
        # (index of the main account, label, `AccountExpense`) of all accounts of the selected month
        self.account_rows = []
        # the `AccountExpense` entities which the table of the accounts shows, one per row
        self.shown_expenses = []
        # the same for the table of the main accounts
        self.main_expenses = []

    def compose(self) -> ComposeResult:
        yield Static(classes="status", markup=False)
        yield Static(classes="status summary", markup=False)
        yield Static(classes="status legend", markup=False)
        with VerticalScroll(can_focus=False):
            yield BarChart(selected=date.today().month - 1)
        yield Static(classes="status details", markup=False)
        with Horizontal(id="details"):
            yield VimDataTable(id="parents", cursor_type="row", show_cursor=False)
            yield VimDataTable(id="accounts", cursor_type="row", show_cursor=False)
            yield VimDataTable(id="entries", cursor_type="row")

    def on_mount(self):
        accounts = self.query_one("#accounts", VimDataTable)
        accounts.can_focus = False
        accounts.add_columns("Account", "Expenses")
        parents = self.query_one("#parents", DataTable)
        parents.can_focus = False
        parents.add_columns("Main account", "Sum")

    def focus_content(self):
        self._close_details()
        super().focus_content()

    def on_bar_chart_selected(self, event: BarChart.Selected):
        # another month, for example chosen after a click on the chart
        self._close_details()
        expenses = self.expenses.get(event.month, [])
        # all accounts with bookings in one list, the sums of the main accounts are in their own table
        rows = [(number, f"{main.account} / {child.account}", child) for number, main in enumerate(expenses) for child in main.children]
        rows += [(number, own.account, own) for number, main in enumerate(expenses) if (own := main.own)]
        self.account_rows = sorted(rows, key=lambda row: (-row[2].total, row[1]))
        parents = self.query_one("#parents", DataTable)
        parents.clear()
        self.main_expenses = expenses
        for main in expenses:
            parents.add_row(Text(main.account), amount(main.total))
        parents.display = bool(parents.row_count)
        title = f"Expenses {event.month:%Y-%m}" + ("" if expenses else ": none")
        self.query_one(".details", Static).update(title)
        self._show_accounts()

    def _show_accounts(self, only=None, highlight=None):
        """List the accounts, either all or those of one main account. Those of `highlight` stand out."""
        table = self.query_one("#accounts", VimDataTable)
        table.clear()
        rows = [row for row in self.account_rows if only is None or row[0] == only]
        table.highlighted_rows = frozenset(index for index, (main, _, _) in enumerate(rows) if main == highlight)
        self.shown_expenses = [expense for _, _, expense in rows]
        for _, label, expense in rows:
            table.add_row(Text(label), amount(expense.total))

    def on_bar_chart_opened(self):
        if not self.account_rows:
            return
        self.add_class("drill")
        parents = self._activate("parents")
        parents.move_cursor(row=0)
        parents.focus()
        self._show_accounts(highlight=0)
        # the widths of the columns can only be measured once the table is visible
        self.call_after_refresh(self._show_entries, parents)

    def _activate(self, table_id):
        """Let the user choose rows of the table."""
        table = self.query_one(f"#{table_id}", VimDataTable)
        table.can_focus = table.show_cursor = True
        return table

    def _show_entries(self, source):
        """Show the entries of the account at the cursor of the `source` table."""
        expenses = self.main_expenses if source.id == "parents" else self.shown_expenses
        if source.cursor_row >= len(expenses):
            return
        table = self.query_one("#entries", VimDataTable)
        # new columns, so that their widths fit the entries of this account
        table.clear(columns=True)
        rows = [entry_row(entry) for entry in expenses[source.cursor_row].entries]
        # explicit widths: the automatic ones are not drawn for a table which has just become visible
        for index, label in enumerate(ENTRY_COLUMNS):
            table.add_column(label, width=max([cell_len(label), *(cell_len(str(values[index])) for values in rows)]))
        table.add_rows(rows)

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted):
        if event.data_table.id != "entries" and self.has_class("drill") and event.data_table.has_focus:
            if event.data_table.id == "parents":
                self._show_accounts(highlight=event.cursor_row)
            self._show_entries(event.data_table)

    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        if event.data_table.id == "parents":
            self._show_accounts(only=event.cursor_row)
            accounts = self._activate("accounts")
            accounts.move_cursor(row=0)
            accounts.focus()
            self._show_entries(accounts)
        elif event.data_table.id == "accounts":
            # long lists of entries are scrolled with the same keys
            self.query_one("#entries", VimDataTable).focus()

    def action_back(self):
        if not self.has_class("drill"):
            return
        accounts = self.query_one("#accounts", VimDataTable)
        if self.query_one("#entries", VimDataTable).has_focus:
            accounts.focus()
        elif accounts.has_focus:
            accounts.can_focus = accounts.show_cursor = False
            parents = self.query_one("#parents", VimDataTable)
            parents.focus()
            self._show_accounts(highlight=parents.cursor_row)
            self._show_entries(parents)
        else:
            self._close_details()
            self._show_accounts()
            self.query_one(BarChart).focus()

    def _close_details(self):
        self.remove_class("drill")
        for table_id in ("parents", "accounts"):
            table = self.query_one(f"#{table_id}", VimDataTable)
            table.can_focus = table.show_cursor = False

    @staticmethod
    def load(user, year):
        currency = selected_currency(user)
        if currency is None:
            return None, [], [], {}, {}
        return (
            currency,
            list_year_results(user, currency, year),
            list_balance_groups(user, currency),
            list_year_expenses(user, currency, year),
            list_year_group_totals(user, currency, year),
        )

    def request(self):
        return (self.year,)

    def action_shift(self, step):
        self.year += step
        self.action_reload()

    def show(self, year, currency, months, balance_groups, expenses, group_totals):
        self.expenses = expenses
        if self.has_class("drill"):
            # the data is new, so the user starts at the chart again
            self._close_details()
            self.query_one(BarChart).focus()
        self.query_one(".status", Static).update(f"{year} | {currency.name if currency else 'no currency selected'}")
        self.query_one(".summary", Static).update(summary_line(months, balance_groups))
        symbols = {g.name: g.symbol for sides in group_totals.values() for side in sides for g in side if g.symbol}
        legend = self.query_one(".legend", Static)
        legend.update("   ".join(f"{symbol} {name}" for name, symbol in symbols.items()))
        legend.display = bool(symbols)
        self.query_one(BarChart).show_months(months, group_totals)


class EntriesPane(Pane):
    BINDINGS = period_bindings("month")
    CONTENT = VimDataTable

    def __init__(self, user):
        super().__init__(user)
        self.month = date.today().replace(day=1)

    def compose(self) -> ComposeResult:
        yield Static(classes="status", markup=False)
        yield VimDataTable(cursor_type="row")

    def on_mount(self):
        self.query_one(VimDataTable).add_columns(*ENTRY_COLUMNS)

    @staticmethod
    def load(user, month):
        currency = selected_currency(user)
        return currency, EntryService(user, currency).list_month_entries(month) if currency else []

    def request(self):
        return (self.month,)

    def action_shift(self, step):
        self.month = shift_month(self.month, step)
        self.action_reload()

    def show(self, month, currency, entries):
        status = f"{currency.name}, {len(entries)} entries" if currency else "no currency selected"
        self.query_one(".status", Static).update(f"{month:%Y-%m} | {status}")
        table = self.query_one(VimDataTable)
        table.clear()
        for entry in entries:
            table.add_row(*entry_row(entry))


class SettingsPane(Pane):
    CONTENT = VimTree
    @staticmethod
    def load(user):
        return list_currencies(user), list_account_groups(user)

    # the symbol is shown in the charts, so only accounts of these groups need one
    CHART_GROUPS = ("Incomes", "Expenses")

    def compose(self) -> ComposeResult:
        tree = VimTree("Settings")
        tree.show_root = False
        # enter chooses a currency or a symbol instead of folding the node
        tree.auto_expand = False
        yield tree

    def on_tree_node_selected(self, event: VimTree.NodeSelected):
        if isinstance(event.node.data, Currency):
            self._select_currency(event.node.data.id)
        elif account := event.node.data:

            def save(symbol):
                if symbol is not None:
                    self._save_symbol(account.id, symbol)

            self.app.push_screen(SymbolScreen(account.name, account.symbol), save)

    @work(thread=True)
    def _select_currency(self, currency_id):
        try:
            CurrencyService(self.user).select(currency_id)
        except ValidationError as error:
            self.app.call_from_thread(self.notify, str(error), severity="error", markup=False)
        else:
            self.app.call_from_thread(self.action_reload)

    @work(thread=True)
    def _save_symbol(self, account_id, symbol):
        try:
            set_account_symbol(self.user, account_id, symbol)
        except ValidationError as error:
            self.app.call_from_thread(self.notify, str(error), severity="error", markup=False)
        else:
            self.app.call_from_thread(self.action_reload)

    def show(self, currencies, groups):
        tree = self.query_one(VimTree)
        # the cursor stays where it was, for example after choosing a symbol
        line = tree.cursor_line
        tree.clear()
        tree.root.expand()
        node = tree.root.add("Currencies", expand=True)
        for currency in currencies:
            node.add_leaf(Text(f"{currency.name} (selected)" if currency.selected else currency.name), data=currency)
        accounts = tree.root.add("Accounts", expand=True)
        for group in groups:
            node = accounts.add(group.label, expand=True)
            self._add_accounts(node, group.accounts, main=group.label in self.CHART_GROUPS)
        self.call_after_refresh(setattr, tree, "cursor_line", max(line, 0))

    def _add_accounts(self, parent, accounts, main=False):
        """`main` accounts can get a symbol, they carry their entity as data of the node."""
        for account in accounts:
            label = Text(f"{account.name} [{account.symbol}]" if account.symbol else account.name)
            data = account if main else None
            if account.children:
                self._add_accounts(parent.add(label, data=data, expand=True), account.children)
            else:
                parent.add_leaf(label, data=data)
