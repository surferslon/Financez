import math

from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual.binding import Binding
from textual.geometry import Region
from textual.message import Message
from textual.strip import Strip
from textual.widget import Widget
from textual.widgets import DataTable, OptionList, Tree
from textual.widgets.option_list import Option


def vim_bindings(first, last, up="cursor_up", down="cursor_down"):
    return [
        Binding("j", down, "Down", show=False),
        Binding("k", up, "Up", show=False),
        Binding("g", first, "First", show=False),
        Binding("G", last, "Last", show=False),
    ]


class VimDataTable(DataTable):
    """A table which can highlight whole rows, besides the one at the cursor."""

    BINDINGS = vim_bindings("scroll_top", "scroll_bottom")

    # indexes of the highlighted rows, set them before the rows are added
    highlighted_rows = frozenset()

    def _get_row_style(self, row_index, base_style):
        # A style of the cell texts would leave gaps between the columns, and DataTable has no public way to style a row
        style = super()._get_row_style(row_index, base_style)
        return style + Style.parse(SELECTION) if row_index in self.highlighted_rows else style


class VimOptionList(OptionList):
    BINDINGS = vim_bindings("first", "last")


class Menu(VimOptionList):
    """Marks the highlighted option with ">" instead of a color. A label of None is an empty line."""

    def __init__(self, labels):
        self.labels = list(labels)
        super().__init__(*(Option(Text(), disabled=True) if label is None else Text(f"  {label}") for label in self.labels))

    def watch_highlighted(self, highlighted):
        super().watch_highlighted(highlighted)
        for index, label in enumerate(self.labels):
            if label is None:
                continue
            marker = ">" if index == highlighted else " "
            self.replace_option_prompt_at_index(index, Text(f"{marker} {label}"))


class VimTree(Tree):
    BINDINGS = vim_bindings("first", "last")

    # no triangles, only a folded node is marked
    ICON_NODE = "+ "
    ICON_NODE_EXPANDED = ""

    def render_line(self, y):
        """Highlight the whole line at the cursor, Tree itself only does so for the label."""
        strip = super().render_line(y)
        if y + self.scroll_offset.y != self.cursor_line:
            return strip
        segments = Segment.apply_style(strip.extend_cell_length(self.size.width), post_style=Style.parse(SELECTION))
        return Strip(list(segments), self.size.width)

    def action_first(self):
        self.cursor_line = 0
        self.scroll_to_line(self.cursor_line)

    def action_last(self):
        self.cursor_line = self.last_line
        self.scroll_to_line(self.cursor_line)


def scale_ticks(maximum, count=5):
    """Round values from 0 up to at least `maximum`, in about `count` steps of 1, 2 or 5 times a power of ten."""
    if maximum <= 0:
        return [0]
    rough = maximum / count
    power = 10 ** math.floor(math.log10(rough))
    step = next(factor * power for factor in (1, 2, 5, 10) if factor * power >= rough)
    return [step * index for index in range(math.ceil(maximum / step) + 1)]


# highlighted text looks like the cursor of the tables (see the CSS of the app)
SELECTION = "on #3a3a3a"

# bars of accounts without a chosen symbol
DEFAULT_SYMBOL = "#"


def bar(value, length, groups):
    """A bar of `length` characters, divided into the symbols of the groups according to their share of `value`."""
    if length <= 0:
        return ""
    text, total = "", 0
    for group in groups:
        total += max(group.total, 0)
        end = min(round(float(total) / float(value) * length), length)
        text += (group.symbol or DEFAULT_SYMBOL) * (end - len(text))
    return text + DEFAULT_SYMBOL * (length - len(text))


class BarChart(Widget):
    """Horizontal ASCII bars: one line for the incomes and one for the expenses of every month.

    The results are in a column on the right, a scale for the bars is on top.
    One month is selected, its lines are highlighted.
    """

    can_focus = True

    BINDINGS = [
        Binding("j,down", "select(1)", "Next month", key_display="j/↓"),
        Binding("k,up", "select(-1)", "Previous month", key_display="k/↑"),
        Binding("g", "select(-12)", "First month", show=False),
        Binding("G", "select(12)", "Last month", show=False),
        Binding("enter", "open", "Accounts"),
    ]

    class Opened(Message):
        """The user wants to see the details of the selected month."""

    class Selected(Message):
        def __init__(self, month):
            super().__init__()
            self.month = month

    # muted green for the incomes, white for the expenses
    COLORS = ("#a8d1ae", "#ffffff")

    def __init__(self, selected=0):
        super().__init__()
        self.months = []
        self.groups = {}
        self.selected = selected

    def action_open(self):
        self.post_message(self.Opened())

    def action_select(self, step):
        if self.months:
            self.selected = min(max(self.selected + step, 0), len(self.months) - 1)
            self.refresh()
            self._show_selection()

    def _show_selection(self):
        self._scroll_to_selection()
        self.post_message(self.Selected(self.months[self.selected].month))

    def _scroll_to_selection(self):
        if self.selected == 0:
            # keeps the scale visible
            self.parent.scroll_home(animate=False)
        else:
            lines = len(self.COLORS)
            self.parent.scroll_to_region(Region(0, 2 + self.selected * lines, 1, lines), animate=False, force=True)

    def on_resize(self):
        # the size is only known after the layout, and the window can change
        if self.months:
            self.call_after_refresh(self._scroll_to_selection)

    def show_months(self, months, groups):
        """`months` are `MonthResult` entities, starting with January.

        `groups` maps a month to the `GroupTotal` lists of its incomes and expenses.
        """
        self.months = list(months)
        self.groups = groups
        self.refresh(layout=True)
        if self.months:
            self.call_after_refresh(self._show_selection)

    def get_content_height(self, container, viewport, width):
        # two lines for the scale
        return len(self.months) * len(self.COLORS) + 2 if self.months else 0

    def render(self):
        maximum = max((value for month in self.months for value in (month.incomes, month.expenses)), default=0)
        amount_width = len(f"{maximum:.2f}")
        result_width = max((len(f"{month.result:.2f}") for month in self.months), default=0)
        # the rest of the line is taken by month, amount, result and spaces
        bar_width = max(self.size.width - amount_width - result_width - 9, 1)
        # fewer ticks in narrow windows, so that their labels do not overlap
        ticks = scale_ticks(float(maximum), count=max(min(bar_width // 10, 5), 1))
        chart = Text(no_wrap=True)
        if self.months:
            chart.append(self._scale(ticks, bar_width))
        for number, month in enumerate(self.months):
            for index, (color, value) in enumerate(zip(self.COLORS, (month.incomes, month.expenses))):
                start = len(chart)
                length = max(round(float(value) / ticks[-1] * bar_width), 1) if value > 0 else 0
                chart.append(f"{f' {month.month:%m}' if index == 0 else '':3} ")
                groups = self.groups.get(month.month, ((), ()))[index]
                chart.append(bar(value, length, groups).ljust(bar_width), style=color)
                chart.append(f" {value:>{amount_width}.2f}")
                if index == 0:
                    chart.append("   ")
                    chart.append(f"{month.result:>{result_width}.2f}")
                if number == self.selected:
                    # up to the right edge, also the shorter line of the expenses
                    chart.append(" " * max(self.size.width - (len(chart) - start), 0))
                    chart.stylize(SELECTION, start, len(chart))
                chart.append("\n")
        if self.months:
            # no empty line at the end
            chart.right_crop(1)
        return chart

    def _scale(self, ticks, bar_width):
        """The labels of the ticks and the axis below them."""
        positions = [round(tick / ticks[-1] * bar_width) if ticks[-1] else 0 for tick in ticks]
        labels, axis = "", ["-"] * (positions[-1] + 1)
        for tick, position in zip(ticks, positions):
            labels = labels.ljust(position) + f"{tick:g}"
            axis[position] = "+"
        return f"    {labels}\n    {''.join(axis)}\n"
