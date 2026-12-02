import math
from dataclasses import dataclass

from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual.binding import Binding
from textual.geometry import Region
from textual.message import Message
from textual.strip import Strip
from textual.widget import Widget
from textual.widgets import DataTable, OptionList, Static, Tree
from textual.widgets.option_list import Option
from interface.tui.constants import CHART_COLORS, DEFAULT_SYMBOL, SELECTION, SIDES


def amount(value):
    return Text(f"{value:.2f}", justify="right")


def entry_row(entry):
    # Text() keeps user input from being interpreted as markup
    return str(entry.date), Text(entry.debit), Text(entry.credit), amount(entry.total), Text(entry.comment)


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


class SideChooser(Static):
    can_focus = True
    BINDINGS = [
        Binding("j,down", "choose(1)", SIDES[1], key_display="j/↓"),
        Binding("k,up", "choose(-1)", SIDES[0], key_display="k/↑"),
        Binding("enter", "open", "Accounts"),
    ]

    class Chosen(Message):
        def __init__(self, side):
            super().__init__()
            self.side = side

    class Opened(Message):
        """The user wants to see the accounts of the chosen side."""

    def __init__(self, side=SIDES.index("Expenses"), **kwargs):
        super().__init__(**kwargs)
        self.side = side

    def action_choose(self, step):
        side = min(max(self.side + step, 0), len(SIDES) - 1)
        if side != self.side:
            self.side = side
            self.post_message(self.Chosen(side))

    def action_open(self):
        self.post_message(self.Opened())


class VimTree(Tree):
    BINDINGS = vim_bindings("first", "last")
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
    """Horizontal ASCII bars: one line for the incomes and one for the expenses of every period."""

    can_focus = True

    BINDINGS = [
        Binding("j,down", "select(1)", "Next month", key_display="j/↓"),
        Binding("k,up", "select(-1)", "Previous month", key_display="k/↑"),
        Binding("g", "select(-12)", "First month", show=False),
        Binding("G", "select(12)", "Last month", show=False),
        Binding("enter", "open", "Details"),
        Binding("v", "group", "Months/year"),
    ]

    class Opened(Message):
        """The user wants to see the details of the selected period."""

    class Grouped(Message):
        """The user wants the other grouping of the entries."""

    class Selected(Message):
        def __init__(self, period):
            super().__init__()
            self.period = period

    def __init__(self):
        super().__init__()
        self.periods = []
        self.groups = {}
        # the format of the label of a period, its month or its year
        self.label = "%m"
        self.selected = 0

    def action_open(self):
        self.post_message(self.Opened())

    def action_group(self):
        self.post_message(self.Grouped())

    def action_select(self, step):
        if self.periods:
            self.selected = min(max(self.selected + step, 0), len(self.periods) - 1)
            self.refresh()
            self._show_selection()

    def _show_selection(self):
        self._scroll_to_selection()
        self.post_message(self.Selected(self.periods[self.selected].period))

    def _scroll_to_selection(self):
        if self.selected == 0:
            # keeps the scale visible
            self.parent.scroll_home(animate=False)
        else:
            lines = len(CHART_COLORS)
            self.parent.scroll_to_region(Region(0, 2 + self.selected * lines, 1, lines), animate=False, force=True)

    def on_resize(self):
        # the size is only known after the layout, and the window can change
        if self.periods:
            self.call_after_refresh(self._scroll_to_selection)

    def show_periods(self, periods, groups, label, selected):
        """`periods` are `PeriodResult` entities, `label` formats the first day of one of them.

        `groups` maps that day to the `GroupTotal` lists of its incomes and expenses, `selected` is the
        period at the cursor.
        """
        self.periods = list(periods)
        self.groups = groups
        self.label = label
        self.selected = min(max(selected, 0), len(self.periods) - 1) if self.periods else 0
        self.refresh(layout=True)
        if self.periods:
            self.call_after_refresh(self._show_selection)

    def get_content_height(self, container, viewport, width):
        # two lines for the scale
        return len(self.periods) * len(CHART_COLORS) + 2 if self.periods else 0

    def render(self):
        chart = Text(no_wrap=True)
        if not self.periods:
            return chart
        layout = self._layout()
        chart.append(self._scale(layout))
        for number, period in enumerate(self.periods):
            self._append_period(chart, layout, number, period)
        chart.right_crop(1)
        return chart

    def _layout(self):
        labels = [format(period.period, self.label) for period in self.periods]
        maximum = max(value for period in self.periods for value in (period.incomes, period.expenses))
        amount = len(f"{maximum:.2f}")
        result = max(len(f"{period.result:.2f}") for period in self.periods)
        label = max(len(text) for text in labels)
        bars = max(self.size.width - amount - result - label - 7, 1)
        ticks = scale_ticks(float(maximum), count=max(min(bars // 10, 5), 1))
        return ChartLayout(labels=labels, label_width=label, bar_width=bars, amount_width=amount, result_width=result, ticks=ticks)

    def _scale(self, layout):
        """The labels of the ticks and the axis below them."""
        ticks = layout.ticks
        positions = [round(tick / ticks[-1] * layout.bar_width) if ticks[-1] else 0 for tick in ticks]
        labels, axis = "", ["-"] * (positions[-1] + 1)
        for tick, position in zip(ticks, positions):
            labels = f"{labels.ljust(position)}{tick:g}"
            axis[position] = "+"
        indent = layout.label_width + 2
        return f"{'':{indent}}{labels}\n{'':{indent}}{''.join(axis)}\n"

    def _append_period(self, chart, layout, number, period):
        for index, (color, value) in enumerate(zip(CHART_COLORS, (period.incomes, period.expenses))):
            start = len(chart)
            chart.append(f" {layout.labels[number] if index == 0 else '':{layout.label_width}} ")
            chart.append(self._bar(layout, period, index, value), style=color)
            chart.append(f" {value:>{layout.amount_width}.2f}")
            if index == 0:
                chart.append(f"   {period.result:>{layout.result_width}.2f}")
            if number == self.selected:
                # up to the right edge, also the shorter line of the expenses
                chart.append(" " * max(self.size.width - (len(chart) - start), 0))
                chart.stylize(SELECTION, start, len(chart))
            chart.append("\n")

    def _bar(self, layout, period, index, value):
        length = max(round(float(value) / layout.ticks[-1] * layout.bar_width), 1) if value > 0 else 0
        groups = self.groups.get(period.period, ((), ()))[index]
        return bar(value, length, groups).ljust(layout.bar_width)


@dataclass(frozen=True, kw_only=True)
class ChartLayout:
    labels: list
    label_width: int
    bar_width: int
    amount_width: int
    result_width: int
    ticks: list
