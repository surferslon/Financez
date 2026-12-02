from datetime import date

from domains.accounts.services import list_account_groups, list_balance_groups, set_account_symbol
from domains.configs.services import CurrencyService, list_currencies, selected_currency
from domains.entries.periods import shift_month
from domains.entries.services import EntryService
from rich.cells import cell_len
from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, HorizontalScroll, Vertical, VerticalScroll
from textual.message import Message
from textual.widgets import DataTable, Static
from textual.worker import get_current_worker
from infra.errors import ValidationError
from interface.tui.screens import SymbolScreen
from services.reports.yearly import YEARS, month_report, year_report
from interface.tui.constants import BY_MONTH, BY_YEAR, ENTRY_COLUMNS, SIDES, SUMS
from interface.tui.widgets import BarChart, SideChooser, VimDataTable, VimTree, amount, entry_row


GROUPINGS = ((month_report, "%m", "%Y-%m"), (year_report, "%Y", "%Y"))

def summary_line(periods, balance_groups):
    """The sums of the periods, followed by the current balances, each group separated by "||"."""
    if not periods:
        return ""
    sections = [" | ".join(f"{label} {sum(getattr(period, name) for period in periods):.2f}" for label, name in SUMS)]
    sections += [
        f"{group.label} {group.total:.2f}: " + ", ".join(f"{balance.account} {balance.total:.2f}" for balance in group.balances)
        for group in balance_groups
    ]
    return " || ".join(sections)


def group_id(label):
    """The id of the table of a group of accounts."""
    return f"accounts-{label.lower()}"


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
    """The chart of a year."""

    BINDINGS = [*period_bindings("year"), Binding("escape", "back", "Back", show=False)]
    CONTENT = BarChart

    def __init__(self, user):
        super().__init__(user)
        self.year = date.today().year
        self.grouping = BY_MONTH
        self.period = date.today().replace(day=1)
        # the row at the cursor of the chart, one per grouping
        self.selected = [date.today().month - 1, YEARS - 1]
        self.totals = ({}, {})
        self.account_rows = []
        self.shown_totals = []
        self.main_totals = []

    def compose(self) -> ComposeResult:
        yield Static(classes="status", markup=False)
        yield Static(classes="status summary", markup=False)
        with VerticalScroll(can_focus=False):
            yield BarChart()
        yield SideChooser(classes="status details", markup=False)
        with Horizontal(id="details"):
            yield VimDataTable(id="parents", cursor_type="row", show_cursor=False)
            yield VimDataTable(id="accounts", cursor_type="row", show_cursor=False)
            yield VimDataTable(id="entries", cursor_type="row")

    def on_mount(self):
        accounts = self.query_one("#accounts", VimDataTable)
        accounts.can_focus = False
        accounts.add_columns("Account", ("Expenses", "total"))
        parents = self.query_one("#parents", DataTable)
        parents.can_focus = False
        parents.add_columns("Main account", "Sum")

    def focus_content(self):
        self._close_details()
        super().focus_content()

    def on_bar_chart_selected(self, event: BarChart.Selected):
        # another period, for example chosen after a click on the chart
        self._close_details()
        self.period = event.period
        self.selected[self.grouping] = self.query_one(BarChart).selected
        self._show_period()

    def on_bar_chart_grouped(self):
        self.grouping = BY_YEAR if self.grouping == BY_MONTH else BY_MONTH
        self.action_reload()

    def on_side_chooser_chosen(self, event: SideChooser.Chosen):
        # the incomes or the expenses of the same period
        self._show_period()

    def _show_period(self):
        """Fill the title and the tables with the chosen side of the selected period."""
        chooser = self.query_one(".details", SideChooser)
        totals = self.totals[chooser.side].get(self.period, [])
        # all accounts with bookings in one list, the sums of the main accounts are in their own table
        rows = [(number, f"{main.account} / {child.account}", child) for number, main in enumerate(totals) for child in main.children]
        rows += [(number, own.account, own) for number, main in enumerate(totals) if (own := main.own)]
        self.account_rows = sorted(rows, key=lambda row: (-row[2].total, row[1]))
        parents = self.query_one("#parents", DataTable)
        parents.clear()
        self.main_totals = totals
        for main in totals:
            parents.add_row(Text(main.account), amount(main.total))
        parents.display = bool(parents.row_count)
        side = SIDES[chooser.side]
        chooser.update(f"{self.period:{GROUPINGS[self.grouping][2]}} {side}" + ("" if totals else ": none"))
        self._show_accounts()

    def _show_accounts(self, only=None, highlight=None):
        """List the accounts, either all or those of one main account. Those of `highlight` stand out."""
        table = self.query_one("#accounts", VimDataTable)
        table.clear()
        table.columns["total"].label = Text(SIDES[self.query_one(".details", SideChooser).side])
        rows = [row for row in self.account_rows if only is None or row[0] == only]
        table.highlighted_rows = frozenset(index for index, (main, _, _) in enumerate(rows) if main == highlight)
        self.shown_totals = [total for _, _, total in rows]
        for _, label, total in rows:
            table.add_row(Text(label), amount(total.total))

    def on_bar_chart_opened(self):
        # the title first, the period may have incomes but no expenses or the other way round
        if any(self.totals[side].get(self.period) for side in range(len(SIDES))):
            self.query_one(".details", SideChooser).focus()

    def on_side_chooser_opened(self):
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
        totals = self.main_totals if source.id == "parents" else self.shown_totals
        if source.cursor_row >= len(totals):
            return
        table = self.query_one("#entries", VimDataTable)
        # new columns, so that their widths fit the entries of this account
        table.clear(columns=True)
        rows = [entry_row(entry) for entry in totals[source.cursor_row].entries]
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
        chooser = self.query_one(".details", SideChooser)
        if chooser.has_focus:
            self.query_one(BarChart).focus()
            return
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
            chooser.focus()

    def _close_details(self):
        self.remove_class("drill")
        for table_id in ("parents", "accounts"):
            table = self.query_one(f"#{table_id}", VimDataTable)
            table.can_focus = table.show_cursor = False

    @staticmethod
    def load(user, year, grouping):
        currency = selected_currency(user)
        if currency is None:
            return None, None, []
        return currency, GROUPINGS[grouping][0](user, currency, year), list_balance_groups(user, currency)

    def request(self):
        return (self.year, self.grouping)

    def action_shift(self, step):
        self.year += step
        self.action_reload()

    def show(self, year, grouping, currency, report, balance_groups):
        periods = report.periods if report else []
        groups = report.groups if report else {}
        self.totals = report.totals if report else ({}, {})
        if self.has_class("drill") or self.query_one(".details", SideChooser).has_focus:
            # the data is new, so the user starts at the chart again
            self._close_details()
            self.query_one(BarChart).focus()
        shown = f"{periods[0].period:%Y}-{year}" if grouping == BY_YEAR and periods else str(year)
        self.query_one(".status", Static).update(f"{shown} | {currency.name if currency else 'no currency selected'}")
        self.query_one(".summary", Static).update(summary_line(periods, balance_groups))
        self.query_one(BarChart).show_periods(periods, groups, GROUPINGS[grouping][1], self.selected[grouping])


class EntriesPane(Pane):
    BINDINGS = period_bindings("month")
    CONTENT = VimDataTable

    class Opened(Message):
        """The user wants to edit the entry."""

        def __init__(self, currency, entry):
            super().__init__()
            self.currency = currency
            self.entry = entry

    def __init__(self, user):
        super().__init__(user)
        self.currency = None
        self.entries = []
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
        # the cursor stays at its entry, for example after editing it
        selected = self.entries[table.cursor_row].id if self.entries else None
        self.currency, self.entries = currency, entries
        table.clear()
        for entry in entries:
            table.add_row(*entry_row(entry))
        table.move_cursor(row=next((row for row, entry in enumerate(entries) if entry.id == selected), 0))

    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        self.post_message(self.Opened(self.currency, self.entries[event.cursor_row]))


class SettingsPane(Pane):
    """The currencies and every group of accounts in their own table, h and l move between them."""

    CONTENT = VimDataTable
    BINDINGS = [
        Binding("h,left", "move(-1)", "Left", key_display="h/←"),
        Binding("l,right", "move(1)", "Right", key_display="l/→"),
    ]

    # the groups of accounts, in the order of their tables
    GROUPS = ("Assets", "Incomes", "Planning", "Debts", "Expenses")

    # the symbol is shown in the charts, so only accounts of these groups need one
    CHART_GROUPS = ("Incomes", "Expenses")

    @staticmethod
    def load(user):
        return list_currencies(user), list_account_groups(user)

    def __init__(self, user):
        super().__init__(user)
        self.currencies = []

    def compose(self) -> ComposeResult:
        with HorizontalScroll(can_focus=False):
            yield VimDataTable(id="currencies", cursor_type="row")
            for label in self.GROUPS:
                tree = VimTree(label, id=group_id(label))
                # enter chooses a symbol instead of folding the node
                tree.auto_expand = False
                yield tree

    def on_mount(self):
        self.query_one("#currencies", VimDataTable).add_columns("Currency")

    def action_move(self, step):
        tables = [self.query_one("#currencies", VimDataTable), *self.query(VimTree)]
        focused = next((index for index, table in enumerate(tables) if table.has_focus), 0)
        tables[min(max(focused + step, 0), len(tables) - 1)].focus()

    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        self._select_currency(self.currencies[event.cursor_row].id)

    def on_tree_node_selected(self, event: VimTree.NodeSelected):
        if account := event.node.data:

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
        self.currencies = currencies
        table = self.query_one("#currencies", VimDataTable)
        # the cursors stay where they were, for example after choosing a currency or a symbol
        row = table.cursor_row
        table.clear()
        for currency in currencies:
            table.add_row(Text(f"{'>' if currency.selected else ' '} {currency.name}"))
        table.move_cursor(row=min(max(row, 0), len(currencies) - 1))
        accounts = {group.label: group.accounts for group in groups}
        for label in self.GROUPS:
            tree = self.query_one(f"#{group_id(label)}", VimTree)
            line = tree.cursor_line
            tree.clear()
            tree.root.expand()
            self._add_accounts(tree.root, accounts.get(label, ()), main=label in self.CHART_GROUPS)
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
