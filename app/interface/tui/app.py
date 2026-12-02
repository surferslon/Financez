from datetime import datetime

from domains.accounts.services import list_account_groups
from domains.configs.services import selected_currency
from services.sync.service import ClientSyncService
from textual import work
from textual.app import App, ComposeResult
from textual.screen import Screen
from textual.worker import get_current_worker
from textual.widgets import Footer, Header, OptionList, Static, TabbedContent, TabPane
from interface.tui.panes import EntriesPane, Pane, ReportsPane, SettingsPane
from interface.tui.screens import EntryScreen, NewUserScreen, SyncImportScreen
from interface.tui.widgets import Menu

TABS = (("reports", "Reports", ReportsPane), ("entries", "Entries", EntriesPane), ("settings", "Settings", SettingsPane))


class UserScreen(Screen):
    def __init__(self, users):
        super().__init__()
        self.users = users

    def compose(self) -> ComposeResult:
        yield Header()
        names = [user.username for user in self.users]
        yield Static("FINANCEZ", id="headline")
        yield Menu([*names, None, "new"] if names else ["new"])
        yield Footer()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected):
        if event.option_index < len(self.users):
            self._open(self.users[event.option_index])
        else:
            self.app.push_screen(NewUserScreen(), self._open)

    def _open(self, user):
        if user:
            self.app.switch_screen(MainScreen(user))


class MainScreen(Screen):
    BINDINGS = [
        *((str(number), f"show_tab('{tab_id}')", title) for number, (tab_id, title, _) in enumerate(TABS, 1)),
        ("i", "new_entry", "New entry"),
        ("s", "sync", "Sync"),
    ]

    def __init__(self, user):
        super().__init__()
        self.user = user

    def compose(self) -> ComposeResult:
        yield Header()
        with TabbedContent():
            for tab_id, title, pane in TABS:
                with TabPane(title, id=tab_id):
                    yield pane(self.user)
        yield Static(id="log", markup=False)
        yield Footer()

    def on_mount(self):
        self.sub_title = self.user.username
        self._sync()

    def action_new_entry(self):
        self._load_entry_form()

    def on_entries_pane_opened(self, event: EntriesPane.Opened):
        self._load_entry_form(event.currency, event.entry)

    # its own group, so that it does not cancel a running sync
    @work(thread=True, exclusive=True, group="entry_form")
    def _load_entry_form(self, currency=None, entry=None):
        currency = currency or selected_currency(self.user)
        accounts = [pair for group in list_account_groups(self.user) for pair in self._labelled(group.accounts)]
        if not get_current_worker().is_cancelled:
            self.app.call_from_thread(self._open_entry_form, currency, accounts, entry)

    def _labelled(self, accounts, prefix=""):
        """The id and the full name of the accounts and their subaccounts."""
        for account in accounts:
            yield account.id, prefix + account.name
            yield from self._labelled(account.children, f"{prefix}{account.name} / ")

    def _open_entry_form(self, currency, accounts, entry):
        # the user may have opened something else in the meantime
        if self.app.screen is not self:
            return
        if not currency or not accounts:
            self.notify("An entry needs a selected currency and accounts", severity="warning")
            return
        self.app.push_screen(EntryScreen(self.user, currency, accounts, entry), self._entry_saved)

    def _entry_saved(self, entry):
        if entry:
            self.log_line(f"Saved: {entry.date} {entry.debit} / {entry.credit} {entry.total:.2f} {entry.comment}")
            self.query_one(TabbedContent).active_pane.query_one(Pane).action_reload()

    def action_sync(self):
        self._sync()

    def log_line(self, message):
        """Show a message in the line at the bottom."""
        self.query_one("#log", Static).update(f"{datetime.now():%H:%M:%S} {message}")

    def _service(self):
        return ClientSyncService(self.user, on_progress=lambda step: self.app.call_from_thread(self.log_line, f"Sync: {step} ..."))

    @work(thread=True, group="sync")
    def _sync(self):
        service = self._service()
        result = service.fetch() if service.is_enabled() else None
        self.app.call_from_thread(self._show_fetched, result)

    def _show_fetched(self, result):
        if result is None or result.busy or result.error or not result.pending:
            self.log_line(self._describe_sync(result))
            return
        self.log_line(f"Sync: {len(result.pending)} new entries from the client")
        ids = [entry.id for entry in result.pending]
        self.app.push_screen(SyncImportScreen(result.pending, result.failed), lambda choice: self._decided(choice, ids))

    def _decided(self, choice, ids):
        if choice is None:
            self.log_line(f"Sync: {len(ids)} entries stay on the client")
        else:
            self._finish_sync(choice, ids)

    @work(thread=True, group="sync")
    def _finish_sync(self, choice, ids):
        service = self._service()
        result = service.import_entries(ids) if choice == "import" else service.discard(ids)
        self.app.call_from_thread(self._show_finished, result, choice, len(ids))

    def _show_finished(self, result, choice, count):
        if result.busy or result.error or choice == "import":
            self.log_line(self._describe_sync(result))
        else:
            self.log_line(f"Sync: {count} entries declined and removed from the client")
        if result.imported:
            self.query_one(TabbedContent).active_pane.query_one(Pane).action_reload()

    @staticmethod
    def _describe_sync(result):
        if result is None:
            return "Client sync is not configured"
        if result.busy:
            return "Sync skipped, another sync is running"
        counts = f"{len(result.imported)} entries imported, {len(result.failed)} failed"
        if result.error:
            # only the first line, there is no room for more
            return f"Sync failed: {result.error.splitlines()[0]} ({counts})"
        if not result.imported and not result.failed:
            return "Sync finished: nothing new on the client"
        if not result.imported:
            return f"Sync finished: {len(result.failed)} invalid entries stay on the client"
        return f"Sync finished: {counts}"

    def action_show_tab(self, tab_id):
        tabs = self.query_one(TabbedContent)
        tabs.active = tab_id
        tabs.get_pane(tab_id).query_one(Pane).focus_content()

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated):
        pane = event.pane.query_one(Pane)
        pane.focus_content()
        # Reload on every visit, the data may have changed in the meantime
        pane.action_reload()


class FinancezApp(App):
    TITLE = "Financez"
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [("q", "quit", "Quit")]
    CSS = """
    /* the entries and the new entry screen are as wide as this */
    $page: 70%;
    HeaderIcon { display: none; }
    UserScreen { align: center middle; }
    UserScreen #headline { width: 40; padding: 0 2; margin-bottom: 1; text-style: bold; }
    UserScreen OptionList { width: 40; height: auto; max-height: 80%; border: none; background: transparent; }
    UserScreen OptionList:focus { border: none; background-tint: transparent; }
    EntryScreen OptionList > .option-list--option-highlighted,
    EntryScreen OptionList:focus > .option-list--option-highlighted,
    UserScreen OptionList > .option-list--option-highlighted,
    UserScreen OptionList:focus > .option-list--option-highlighted,
    UserScreen OptionList > .option-list--option-hover {
        background: transparent;
        color: $foreground;
        text-style: none;
    }
    NewUserScreen { align: center middle; }
    NewUserScreen Input, NewUserScreen Input:focus {
        width: 40; height: 1; margin-bottom: 1; padding: 0; border: none; background: transparent; background-tint: transparent;
    }
    NewUserScreen #error { width: 40; }
    /* one centered column, as wide as the two lists of accounts together */
    EntryScreen #form { height: 1fr; align-horizontal: center; }
    EntryScreen #form > * { width: 1fr; max-width: $page; }
    EntryScreen .title { padding: 0 1; text-style: bold; }
    EntryScreen Input, EntryScreen Input:focus {
        height: 1; margin-top: 1; padding: 0 1; border: none; background: transparent; background-tint: transparent;
    }
    EntryScreen Horizontal { height: 1fr; margin-top: 1; }
    /* the two lists share the width of the page */
    EntryScreen Horizontal > Vertical { width: 1fr; }
    EntryScreen OptionList, EntryScreen OptionList:focus {
        height: 1fr; border: none; background: transparent; background-tint: transparent;
    }
    /* shows which of the two lists has the focus */
    EntryScreen OptionList:focus > .option-list--option-highlighted { background: #3a3a3a; }
    EntryScreen #error { padding: 0 1; height: 1; }
    EntryScreen #search { display: none; }
    EntryScreen.searching #search { display: block; }
    SyncImportScreen { align-horizontal: center; }
    SyncImportScreen .title { width: 1fr; max-width: $page; padding: 0 1; margin-bottom: 1; text-style: bold; }
    SyncImportScreen VimDataTable { width: auto; min-width: $page; max-width: 100%; height: 1fr; }
    SymbolScreen { align: center middle; background: ansi_default; }
    SymbolScreen Static { width: auto; margin-bottom: 1; }
    SymbolScreen Input, SymbolScreen Input:focus {
        width: 3; height: 1; padding: 0 1; border: none; background: transparent; background-tint: transparent;
    }
    TabPane Pane { height: 1fr; }
    /* the log line is below the tabs, directly above the footer */
    MainScreen TabbedContent { height: 1fr; }
    #log { height: 1; padding: 0 1; color: $text-muted; }
    .status { padding: 0 1; }
    /* the content is as wide as it needs to be, in the middle of the page */
    EntriesPane, SettingsPane { align-horizontal: center; }
    EntriesPane .status, EntriesPane VimDataTable, SettingsPane HorizontalScroll { width: auto; max-width: 100%; }
    EntriesPane VimDataTable { min-width: $page; }
    /* the tables scroll sideways if they do not all fit */
    SettingsPane VimDataTable, SettingsPane VimTree { width: auto; min-width: 14; margin-right: 3; }
    DataTable > .datatable--header, DataTable:ansi > .datatable--header { background: ansi_default; color: ansi_default; text-style: bold; }
    /* selected rows are gray, which is less intrusive than the default */
    DataTable > .datatable--cursor, DataTable:focus > .datatable--cursor,
    Tree > .tree--cursor, Tree:focus > .tree--cursor {
        background: #3a3a3a; color: ansi_default; text-style: none;
    }
    /* as high as the chart at most (2 lines of scale, 12 months), so that the details follow it directly */
    ReportsPane VerticalScroll { padding: 0 1; height: auto; max-height: 26; }
    /* an empty line between the results, the chart and the accounts */
    ReportsPane .summary { margin-bottom: 1; }
    ReportsPane .details { margin-top: 1; }
    /* the title of the details is a cursor of its own while it chooses the side */
    ReportsPane .details:focus { background: #3a3a3a; }
    /* the rest of the page, down to the log line */
    ReportsPane #details { height: 1fr; margin: 0 1; }
    ReportsPane #parents { width: auto; height: 1fr; margin-right: 2; }
    ReportsPane #accounts { width: auto; height: 1fr; margin-right: 2; }
    ReportsPane #entries { display: none; width: 1fr; height: 1fr; }
    ReportsPane.drill #entries { display: block; }
    BarChart { height: auto; }
    """

    def __init__(self, users=(), user=None):
        """Start with the given user, or else with the menu of `users`."""
        super().__init__()
        self.users = list(users)
        self.user = user

    def on_mount(self):
        # uses the colors of the terminal, including its background
        self.theme = "ansi-dark"
        self.push_screen(MainScreen(self.user) if self.user else UserScreen(self.users))
