import asyncio
import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from textual.widgets import DataTable, Footer, TabbedContent

from domains.accounts.models import Account
from domains.accounts.services import list_account_groups
from domains.configs.services import add_currency, selected_currency
from domains.entries.entities import Entry, GroupTotal
from domains.entries.periods import shift_month
from domains.entries.services import EntryService
from domains.users.services import find_user, list_users, password_hash
from infra.db import session
from interface.tui.app import FinancezApp
from interface.tui.panes import EntriesPane, ReportsPane, SettingsPane
from interface.tui.screens import SyncImportScreen
from interface.tui.widgets import BarChart, Menu, SideChooser, VimDataTable, VimTree, bar, scale_ticks
from services.reports.yearly import YEARS
from services.sync.service import SyncResult

from tests.factories import make_account, make_entry, make_user


async def settle(app, pilot):
    await pilot.pause()
    await app.workers.wait_for_complete()
    await pilot.pause()


class TuiTests(unittest.TestCase):
    def setUp(self):
        self.user = make_user("alice", "eur")
        cash = make_account(self.user, "cash")
        food = make_account(self.user, "food", Account.RESULT_EXPENSES)
        this_month = date.today().replace(day=1)
        for day, comment in ((this_month, "[now]"), (this_month, "second"), (shift_month(this_month, -1), "before")):
            make_entry(self.user, day, food, cash, 5, comment)

    def run_scenario(self, scenario, users=None, size=(100, 40)):
        if users is not None:
            options = {"users": [find_user(name) for name in users]}
        else:
            options = {"user": find_user("alice")}

        async def run():
            app = FinancezApp(**options)
            async with app.run_test(size=size) as pilot:
                await settle(app, pilot)
                await scenario(app, pilot)

        asyncio.run(run())

    def _comments_of(self, pane):
        table = pane.query_one("#entries", DataTable)
        return [table.get_row_at(index)[4].plain for index in range(table.row_count)]

    def _comments(self, app):
        table = app.screen.query_one(EntriesPane).query_one(VimDataTable)
        return [table.get_row_at(index)[4].plain for index in range(table.row_count)]

    def test_entries_and_vim_keys(self):
        async def scenario(app, pilot):
            await pilot.press("2")
            await settle(app, pilot)
            # the newest entry is the first row
            self.assertEqual(self._comments(app), ["second", "[now]"])
            table = app.focused
            for key, row in (("j", 1), ("k", 0), ("G", 1), ("g", 0)):
                await pilot.press(key)
                self.assertEqual(table.cursor_row, row, key)
            for key, comments in (("h", ["before"]), ("l", ["second", "[now]"])):
                await pilot.press(key)
                await settle(app, pilot)
                self.assertEqual(self._comments(app), comments)

        self.run_scenario(scenario)

    def test_report_of_a_year(self):
        async def scenario(app, pilot):
            chart = app.screen.query_one(BarChart)
            lines = chart.render().plain.split("\n")
            self.assertEqual(len(lines), 26)
            self.assertTrue("".join(lines).isascii())
            labels, axis, *lines = lines
            self.assertEqual(labels.split(), ["0", "2", "4", "6", "8", "10"])
            self.assertEqual(axis.count("+"), 6)
            month = date.today().month
            self.assertEqual(lines[2 * month - 2].split(), [f"{month:02}", "0.00", "-10.00"])
            expenses = lines[2 * month - 1]
            self.assertIn("####", expenses)
            self.assertTrue(expenses.startswith("    ####"), expenses)
            self.assertTrue(expenses.rstrip().endswith(" 10.00"), expenses)
            # the whole of both lines of the selected month is highlighted
            highlighted = [span.end - span.start for span in chart.render().spans if "on #" in str(span.style)]
            self.assertEqual(highlighted, [chart.size.width] * 2)
            status = app.screen.query_one(ReportsPane).query_one(".status")
            # in January the entry of the previous month belongs to the previous year
            expenses = "10.00" if month == 1 else "15.00"
            self.assertEqual(str(status.render()), f"{date.today().year} | eur")
            summary = app.screen.query_one(ReportsPane).query_one(".summary")
            self.assertEqual(
                str(summary.render()),
                f"Result -{expenses} | Incomes 0.00 | Expenses {expenses} || Assets -15.00: cash -15.00",
            )
            await pilot.press("h")
            await settle(app, pilot)
            self.assertEqual(str(status.render()), f"{date.today().year - 1} | eur")

        self.run_scenario(scenario)

    def test_scale_ticks(self):
        self.assertEqual(scale_ticks(3972.33), [0, 1000, 2000, 3000, 4000])
        self.assertEqual(scale_ticks(10), [0, 2, 4, 6, 8, 10])
        self.assertEqual(scale_ticks(0), [0])

    def test_selecting_a_month_shows_its_expenses(self):
        async def scenario(app, pilot):
            pane = app.screen.query_one(ReportsPane)
            chart = pane.query_one(BarChart)
            table = pane.query_one("#accounts", DataTable)

            def shown():
                rows = [[cell.plain for cell in table.get_row_at(index)] for index in range(table.row_count)]
                return str(pane.query_one(".details").render()), rows

            self.assertIs(app.focused, chart)

            def selection_is_visible():
                view = chart.parent
                line = 2 + 2 * chart.selected
                return view.scroll_offset.y <= line and line + 2 <= view.scroll_offset.y + view.size.height

            self.assertTrue(selection_is_visible())
            today = date.today().replace(day=1)
            self.assertEqual(shown(), (f"{today:%Y-%m} Expenses", [["food", "10.00"]]))
            await pilot.press("g")
            await pilot.pause()
            self.assertEqual(chart.selected, 0)
            for key, selected in (("k", 0), ("j", 1), ("down", 2), ("up", 1), ("G", 11)):
                await pilot.press(key)
                await pilot.pause()
                self.assertEqual(chart.selected, selected, key)
                self.assertTrue(selection_is_visible(), key)
                month = date(today.year, selected + 1, 1)
                expected = {today: "10.00", shift_month(today, -1): "5.00"}.get(month)
                title = f"{month:%Y-%m} Expenses" + ("" if expected else ": none")
                self.assertEqual(shown(), (title, [["food", expected]] if expected else []), key)

        self.run_scenario(scenario, size=(100, 24))

    def test_drilling_down_to_the_entries_of_an_account(self):
        this_month = date.today().replace(day=1)
        accounts = {a.name: a.id for group in list_account_groups(find_user("alice")) for a in group.accounts}
        snack = make_account(self.user, "snack", Account.RESULT_EXPENSES, parent=accounts["food"])
        make_entry(self.user, this_month, snack, accounts["cash"], 1, "chips")
        drinks = make_account(self.user, "drinks", Account.RESULT_EXPENSES)
        make_entry(self.user, this_month, drinks, accounts["cash"], 1, "tea")

        async def scenario(app, pilot):
            pane = app.screen.query_one(ReportsPane)
            chart = pane.query_one(BarChart)
            account_table = pane.query_one("#accounts", DataTable)
            entry_table = pane.query_one("#entries", DataTable)

            def comments():
                return [entry_table.get_row_at(index)[4].plain for index in range(entry_table.row_count)]

            async def press(key):
                await pilot.press(key)
                await pilot.pause()

            parent_table = pane.query_one("#parents", DataTable)
            chooser = pane.query_one(SideChooser)
            self.assertFalse(entry_table.display)
            # first the title, which chooses the side of the month
            await press("enter")
            self.assertIs(app.focused, chooser)
            # then the main accounts
            await press("enter")
            self.assertIs(app.focused, parent_table)
            self.assertTrue(chart.parent.display)
            tables = (parent_table, account_table, entry_table)
            self.assertGreater(account_table.region.y, chart.parent.region.y)
            self.assertEqual(len({table.region.y for table in tables}), 1)
            self.assertEqual(sorted(tables, key=lambda table: table.region.x), list(tables))
            self.assertEqual(comments(), ["[now]", "second", "chips"])
            screen = "\n".join("".join(s.text for s in strip) for strip in app.screen._compositor.render_strips())
            # nothing is cut off
            for text in (this_month.isoformat(), "[now]", "second"):
                self.assertIn(text, screen)

            def account_names(highlighted_only=False):
                rows = range(account_table.row_count)
                if highlighted_only:
                    rows = sorted(account_table.highlighted_rows)
                return [account_table.get_row_at(index)[0].plain for index in rows]

            # the accounts of the main account stand out
            self.assertEqual(account_names(), ["food", "drinks", "food / snack"])
            self.assertEqual(account_names(highlighted_only=True), ["food", "food / snack"])
            await press("j")
            self.assertEqual(comments(), ["tea"])
            self.assertEqual(account_names(highlighted_only=True), ["drinks"])
            await press("k")
            # then only the accounts of this main account
            await press("enter")
            self.assertIs(app.focused, account_table)
            self.assertEqual(account_names(), ["food", "food / snack"])
            self.assertEqual(account_names(highlighted_only=True), [])
            await press("j")
            self.assertEqual(comments(), ["chips"])
            await press("k")
            # then the entries
            await press("enter")
            self.assertIs(app.focused, entry_table)
            await press("j")
            self.assertEqual(entry_table.cursor_row, 1)
            await press("escape")
            self.assertIs(app.focused, account_table)
            await press("j")
            await press("escape")
            self.assertIs(app.focused, parent_table)
            self.assertEqual(comments(), ["[now]", "second", "chips"])
            self.assertEqual(account_names(), ["food", "drinks", "food / snack"])
            await press("escape")
            self.assertIs(app.focused, chooser)
            await press("escape")
            self.assertIs(app.focused, chart)
            self.assertEqual(account_names(highlighted_only=True), [])
            self.assertTrue(chart.parent.display)
            self.assertFalse(entry_table.display)
            # leaving the tab starts at the chart again
            await press("enter")
            await press("2")
            await settle(app, pilot)
            await press("1")
            await settle(app, pilot)
            self.assertIs(app.focused, chart)
            self.assertFalse(entry_table.display)

        self.run_scenario(scenario)

    def test_choosing_the_incomes_of_a_month(self):
        cash = {a.name: a.id for group in list_account_groups(find_user("alice")) for a in group.accounts}["cash"]
        salary = make_account(self.user, "salary", Account.RESULT_INCOMES)
        make_entry(self.user, date.today().replace(day=1), cash, salary, 30, "wage")

        async def scenario(app, pilot):
            pane = app.screen.query_one(ReportsPane)
            chooser = pane.query_one(SideChooser)
            table = pane.query_one("#accounts", DataTable)
            entry_table = pane.query_one("#entries", DataTable)

            def shown():
                rows = [[cell.plain for cell in table.get_row_at(index)] for index in range(table.row_count)]
                return str(chooser.render()), table.ordered_columns[1].label.plain, rows

            async def press(key):
                await pilot.press(key)
                await pilot.pause()

            today = date.today().replace(day=1)
            # the title of the chart leads to the expenses, as it does without the choice
            await press("enter")
            self.assertIs(app.focused, chooser)
            self.assertEqual(shown(), (f"{today:%Y-%m} Expenses", "Expenses", [["food", "10.00"]]))
            # the incomes are the line above in the chart, so k chooses them
            await press("k")
            self.assertEqual(shown(), (f"{today:%Y-%m} Incomes", "Incomes", [["salary", "30.00"]]))
            await press("j")
            self.assertEqual(shown(), (f"{today:%Y-%m} Expenses", "Expenses", [["food", "10.00"]]))
            # the accounts of the chosen side are drilled down
            await press("k")
            await press("enter")
            self.assertIs(app.focused, pane.query_one("#parents", DataTable))
            self.assertEqual([entry_table.get_row_at(index)[4].plain for index in range(entry_table.row_count)], ["wage"])
            # a month without incomes keeps the choice
            await press("escape")
            await press("escape")
            await press("g")
            await pilot.pause()
            self.assertEqual(shown(), (f"{date(today.year, 1, 1):%Y-%m} Incomes: none", "Incomes", []))

        self.run_scenario(scenario)

    def test_switching_between_the_months_and_the_years(self):
        accounts = {a.name: a.id for group in list_account_groups(find_user("alice")) for a in group.accounts}
        make_entry(self.user, date(date.today().year - 1, 5, 2), accounts["food"], accounts["cash"], 7, "a year ago")

        async def scenario(app, pilot):
            pane = app.screen.query_one(ReportsPane)
            chart = pane.query_one(BarChart)
            chooser = pane.query_one(SideChooser)
            table = pane.query_one("#accounts", DataTable)

            def shown():
                rows = [[cell.plain for cell in table.get_row_at(index)] for index in range(table.row_count)]
                return str(pane.query_one(".status").render()), str(chooser.render()), rows

            async def press(key):
                await pilot.press(key)
                await settle(app, pilot)

            year = date.today().year
            this_year = "15.00" if date.today().month > 1 else "10.00"
            self.assertEqual(chart.selected, date.today().month - 1)
            await press("v")
            first = year - YEARS + 1
            self.assertEqual([period.period for period in chart.periods], [date(y, 1, 1) for y in range(first, year + 1)])
            self.assertEqual(chart.selected, YEARS - 1)
            self.assertEqual(shown(), (f"{first}-{year} | eur", f"{year} Expenses", [["food", this_year]]))
            await press("k")
            self.assertEqual(shown(), (f"{first}-{year} | eur", f"{year - 1} Expenses", [["food", "7.00"]]))
            await press("enter")
            await press("enter")
            self.assertEqual(self._comments_of(pane), ["a year ago"])
            await press("escape")
            await press("escape")
            await press("v")
            self.assertEqual(chart.selected, date.today().month - 1)
            today = date.today().replace(day=1)
            self.assertEqual(shown(), (f"{year} | eur", f"{today:%Y-%m} Expenses", [["food", "10.00"]]))

        self.run_scenario(scenario)

    def test_blocks_are_separated_by_one_empty_line(self):
        async def scenario(app, pilot):
            pane = app.screen.query_one(ReportsPane)
            chart = pane.query_one(BarChart)
            title = pane.query_one(".details")
            self.assertEqual(title.region.y, chart.region.bottom + 1)
            self.assertEqual(chart.region.y, pane.query_one(".summary").region.bottom + 1)

        self.run_scenario(scenario, size=(100, 60))

    def test_accounts_and_sums_of_parents(self):
        accounts = {a.name: a.id for group in list_account_groups(find_user("alice")) for a in group.accounts}
        snack = make_account(self.user, "snack", Account.RESULT_EXPENSES, parent=accounts["food"])
        travel = make_account(self.user, "travel", Account.RESULT_EXPENSES)
        for account, total in ((snack, 2), (travel, 7)):
            make_entry(self.user, date.today().replace(day=1), account, accounts["cash"], total)

        async def scenario(app, pilot):
            pane = app.screen.query_one(ReportsPane)

            def rows(selector):
                table = pane.query_one(selector, DataTable)
                return [[cell.plain for cell in table.get_row_at(index)] for index in range(table.row_count)]

            # sorted by size, "food" with its own bookings only
            self.assertEqual(rows("#accounts"), [["food", "10.00"], ["travel", "7.00"], ["food / snack", "2.00"]])
            # every main account, including its subaccounts
            self.assertEqual(rows("#parents"), [["food", "12.00"], ["travel", "7.00"]])

        self.run_scenario(scenario)

    def test_chosen_symbol_is_used_in_the_chart(self):
        async def scenario(app, pilot):
            await pilot.press("3")
            await settle(app, pilot)
            tree = app.screen.query_one(SettingsPane).query_one("#accounts-expenses", VimTree)
            tree.focus()
            tree.move_cursor(next(node for node in tree.root.children if str(node.label) == "food"))
            await pilot.press("enter", "@", "enter")
            await settle(app, pilot)
            self.assertIn("food [@]", [str(node.label) for node in tree.root.children])

            await pilot.press("1")
            await settle(app, pilot)
            pane = app.screen.query_one(ReportsPane)
            expenses = pane.query_one(BarChart).render().plain.split("\n")[2 + 2 * date.today().month - 1]
            self.assertIn("@@@@", expenses)
            self.assertNotIn("#", expenses)

        self.run_scenario(scenario)

    def test_choosing_a_currency(self):
        with session() as db_session:
            add_currency(db_session, self.user.id, "usd")

        async def scenario(app, pilot):
            await pilot.press("3")
            await settle(app, pilot)
            table = app.screen.query_one(SettingsPane).query_one("#currencies", DataTable)
            labels = lambda: [table.get_row_at(index)[0].plain for index in range(table.row_count)]
            self.assertEqual(labels(), ["> eur", "  usd"])
            table.move_cursor(row=1)
            await pilot.press("enter")
            await settle(app, pilot)
            self.assertEqual(labels(), ["  eur", "> usd"])
            self.assertEqual(selected_currency(self.user).name, "usd")
            # choosing the selected currency again keeps it selected
            await pilot.press("enter")
            await settle(app, pilot)
            self.assertEqual(selected_currency(self.user).name, "usd")

            await pilot.press("1")
            await settle(app, pilot)
            status = app.screen.query_one(ReportsPane).query_one(".status")
            self.assertEqual(str(status.render()), f"{date.today().year} | usd")

        self.run_scenario(scenario)

    def test_adding_an_entry(self):
        async def scenario(app, pilot):
            await pilot.press("i")
            await settle(app, pilot)
            form = app.screen
            self.assertEqual(form.query_one("#date").value, date.today().isoformat())
            # date, debit "food", credit "cash", total, comment
            await pilot.press("enter", "j", "enter", "enter")
            await pilot.press(*"x", "enter", *"new", "enter")
            await settle(app, pilot)
            # nothing is saved, the form stays open
            self.assertIs(app.screen, form)
            self.assertIn("Invalid total", str(form.query_one("#error").render()))

            form.query_one("#total").value = "2,50"
            form.query_one("#comment").focus()
            await pilot.press("enter")
            await settle(app, pilot)
            self.assertIsNot(app.screen, form)
            self.assertIn("food / cash 2.50 new", str(app.screen.query_one("#log").render()))
            (entry,) = [e for e in self._entries() if e.comment == "new"]
            self.assertEqual((entry.debit, entry.credit, entry.total), ("food", "cash", Decimal("2.50")))

            await pilot.press("i")
            await settle(app, pilot)
            await pilot.press("escape")
            await settle(app, pilot)
            self.assertEqual(len(self._entries()), 3)

        self.run_scenario(scenario)

    def test_editing_an_entry(self):
        async def scenario(app, pilot):
            await pilot.press("2")
            await settle(app, pilot)
            await pilot.press("j", "enter")
            await settle(app, pilot)
            form = app.screen
            values = [form.query_one(f"#{name}").value for name in ("date", "total", "comment")]
            self.assertEqual(values, [date.today().replace(day=1).isoformat(), "5.00", "[now]"])
            self.assertEqual([form.query_one(f"#{name}").highlighted for name in ("debit", "credit")], [1, 0])

            form.query_one("#total").value = "7.125"
            form.query_one("#comment").value = "changed"
            form.query_one("#comment").focus()
            await pilot.press("enter")
            await settle(app, pilot)
            self.assertEqual(self._comments(app), ["second", "changed"])
            self.assertEqual(app.focused.cursor_row, 1)
            self.assertEqual([e.total for e in self._entries()], [Decimal(5), Decimal("7.125")])

            await pilot.press("enter")
            await settle(app, pilot)
            self.assertEqual(app.screen.query_one("#total").value, "7.125")
            await pilot.press("escape")
            await settle(app, pilot)
            self.assertEqual(self._comments(app), ["second", "changed"])

        self.run_scenario(scenario)

    def test_searching_an_account(self):
        async def scenario(app, pilot):
            await pilot.press("i")
            await settle(app, pilot)
            form = app.screen
            debit, credit, search = (form.query_one(f"#{name}") for name in ("debit", "credit", "search"))
            self.assertFalse(search.display)
            # / is part of the date, not a search
            await pilot.press("slash")
            self.assertTrue(form.query_one("#date").value.endswith("/"))
            await pilot.press("backspace", "enter", "slash", *"FO", "enter")
            await pilot.pause()
            self.assertEqual((debit.highlighted, app.focused), (1, credit))
            self.assertFalse(search.display)
            await pilot.press("slash", *"oo", "escape")
            await pilot.pause()
            # escape ends the search, not the form
            self.assertIs(app.screen, form)
            self.assertEqual((credit.highlighted, app.focused), (1, credit))

        self.run_scenario(scenario)

    def _entries(self):
        month = date.today().replace(day=1)
        return EntryService(self.user, selected_currency(self.user)).list_month_entries(month)

    def test_bar_is_divided_by_groups(self):
        groups = [GroupTotal("a", "@", Decimal(3)), GroupTotal("b", "", Decimal(1))]
        self.assertEqual(bar(Decimal(4), 8, groups), "@@@@@@##")
        self.assertEqual(bar(Decimal(4), 8, []), "########")
        self.assertEqual(bar(Decimal(0), 0, groups), "")

    def test_switching_tabs(self):
        async def scenario(app, pilot):
            tabs = app.screen.query_one(TabbedContent)
            self.assertEqual(tabs.active, "reports")
            for key, tab_id in (("3", "settings"), ("2", "entries"), ("1", "reports"), ("3", "settings")):
                await pilot.press(key)
                await settle(app, pilot)
                self.assertEqual(tabs.active, tab_id)
            pane = app.screen.query_one(SettingsPane)
            # the currencies first, every group of accounts is one more step to the right
            self.assertIs(app.focused, pane.query_one("#currencies", DataTable))
            await pilot.press("l")
            tree = pane.query_one("#accounts-assets", VimTree)
            self.assertIs(app.focused, tree)
            self.assertEqual([str(node.label) for node in tree.root.children], ["cash"])
            expenses = pane.query_one("#accounts-expenses", VimTree)
            self.assertEqual([str(node.label) for node in expenses.root.children], ["food"])
            await pilot.press("G")
            self.assertEqual(tree.cursor_line, tree.last_line)
            # the whole line is highlighted, not only the name
            for line in range(tree.last_line + 1):
                strip = tree.render_line(line)
                highlighted = sum(len(s.text) for s in strip if s.style and s.style.bgcolor and s.style.bgcolor.name == "#3a3a3a")
                self.assertEqual(highlighted, tree.size.width if line == tree.cursor_line else 0, line)

        self.run_scenario(scenario)

    def test_choosing_a_user(self):
        make_user("bob")

        async def scenario(app, pilot):
            self.assertEqual(str(app.screen.query_one("#headline").render()), "FINANCEZ")
            menu = app.screen.query_one(Menu)
            prompts = lambda: [menu.get_option_at_index(index).prompt.plain for index in range(menu.option_count)]
            self.assertEqual(prompts(), ["> alice", "  bob", "", "  new"])
            await pilot.press("j")
            self.assertEqual(prompts(), ["  alice", "> bob", "", "  new"])
            # the empty line is skipped
            await pilot.press("j")
            self.assertEqual(prompts(), ["  alice", "  bob", "", "> new"])
            await pilot.press("k", "enter")
            await settle(app, pilot)
            self.assertEqual(app.screen.sub_title, "bob")

        self.run_scenario(scenario, users=["alice", "bob"])

    def test_new_user(self):
        async def scenario(app, pilot):
            await pilot.press("enter")  # the only option without users
            await pilot.press(*"alice", "enter", *"usd", "enter")
            await settle(app, pilot)
            self.assertIn("already exists", str(app.screen.query_one("#error").render()))
            app.screen.query_one("#username").value = "carol"
            await pilot.press("enter", "enter")
            await settle(app, pilot)
            self.assertEqual(app.screen.sub_title, "carol")

        self.run_scenario(scenario, users=[])
        user = find_user("carol")
        self.assertTrue(password_hash(user).startswith("!"))
        self.assertEqual(selected_currency(user).name, "usd")

    def test_cancel_new_user(self):
        async def scenario(app, pilot):
            await pilot.press("enter", "escape")
            await settle(app, pilot)
            self.assertTrue(app.screen.query_one(Menu))

        self.run_scenario(scenario, users=[])
        self.assertEqual(len(list_users()), 1)

    def test_sync_when_a_user_is_opened_and_on_request(self):
        entry = Entry(id=1, date=date.today(), debit="food", credit="cash", total=5, comment="[client]")
        with patch("interface.tui.app.ClientSyncService") as service:
            service.return_value.is_enabled.return_value = True
            service.return_value.fetch.return_value = SyncResult()

            async def scenario(app, pilot):
                self.assertEqual(service.return_value.fetch.call_count, 1)
                service.return_value.fetch.return_value = SyncResult(pending=[entry])
                service.return_value.import_entries.return_value = SyncResult(imported=[entry])
                await pilot.press("s")
                await settle(app, pilot)
                self.assertEqual(service.return_value.fetch.call_count, 2)
                self.assertIsInstance(app.screen, SyncImportScreen)
                self.assertEqual(app.screen.query_one(VimDataTable).get_row_at(0)[4].plain, "[client]")
                self.assertFalse(app._notifications)
                await pilot.press("enter")
                await settle(app, pilot)
                service.return_value.import_entries.assert_called_once_with([1])
                log = str(app.screen.query_one("#log").render())
                self.assertTrue(log.endswith("Sync finished: 1 entries imported, 0 failed"), log)
                # visible, not covered by the footer
                line = app.screen.query_one("#log").region
                self.assertEqual(line.bottom, app.screen.query_one(Footer).region.y)

            self.run_scenario(scenario)

    def test_decline_or_postpone_a_sync(self):
        entry = Entry(id=1, date=date.today(), debit="food", credit="cash", total=5, comment="[client]")
        with patch("interface.tui.app.ClientSyncService") as service:
            service.return_value.is_enabled.return_value = True
            service.return_value.fetch.return_value = SyncResult(pending=[entry])
            service.return_value.discard.return_value = SyncResult()

            async def scenario(app, pilot):
                await pilot.press("escape")
                await settle(app, pilot)
                self.assertNotIsInstance(app.screen, SyncImportScreen)
                self.assertTrue(str(app.screen.query_one("#log").render()).endswith("1 entries stay on the client"))
                await pilot.press("s")
                await settle(app, pilot)
                await pilot.press("d")
                await settle(app, pilot)
                service.return_value.discard.assert_called_once_with([1])
                service.return_value.import_entries.assert_not_called()

            self.run_scenario(scenario)

