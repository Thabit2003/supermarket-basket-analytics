"""
visualisation_service.py

Step 7: draws the charts and saves them as PNG pictures.

matplotlib is the drawing library. The charts follow a few simple rules so
they are easy to read and honest:
    * One colour (blue) when there is only one kind of thing to show. A
      rainbow of colours would add nothing.
    * Titles say the FINDING ("Whole milk is in 16% of baskets"), not just
      the topic. The numbers in each title are worked out from the data, so
      they are always true.
    * Values are printed on the bars, so no one has to read them off an axis.
    * A diverging scale (blue to red, grey in the middle) is used only where
      there is a natural middle: lift = 1 means "no more than chance".

"Agg" is a matplotlib setting that draws straight into files without opening
a window, so charts can be made on any computer, even one with no screen.

Each chart method returns the path of the PNG file it saved.
"""

import functools
import math
import os

import matplotlib

matplotlib.use("Agg")   # draw into files, never into a window

import matplotlib.pyplot as plt                                  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm  # noqa: E402
import numpy as np                                               # noqa: E402

# Colours (hex). One blue for single series; blue and red for "above / below
# chance"; greys for text, grid lines and the axis line.
BLUE = "#257de0"
RED = "#ec4647"
NEUTRAL = "#efefef"
INK = "#191919"
INK_SOFT = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"



def _needs_data(filename):
    """Decorator for the charts that need at least one basket.

    With an empty database there is nothing to measure (no top item, no average),
    so instead of crashing the chart draws a plain "No data yet" picture.
    """
    def decorate(method):
        @functools.wraps(method)
        def guarded(self):
            if self.analytics.overview()["baskets"] == 0:
                return self._no_data_chart(filename)
            return method(self)
        return guarded
    return decorate


class VisualisationService:
    """Draws the project's charts into a folder."""

    # (menu label, method name) for the chart menu.
    CHARTS = [
        ("Most frequently bought items", "chart_top_items"),
        ("Baskets per month", "chart_monthly_baskets"),
        ("Average basket size per month", "chart_average_basket_size"),
        ("Basket size distribution", "chart_basket_sizes"),
        ("Most active members", "chart_top_members"),
        ("Purchases by category", "chart_categories"),
        ("Which categories go together (lift)", "chart_category_lift"),
        ("Shopping missions", "chart_shopping_missions"),
    ]

    def __init__(self, analytics, graph_provider, folder, mission_settings=None):
        self.analytics = analytics
        self.graph_provider = graph_provider      # a function that returns the ItemGraph
        self.folder = folder
        # (min shared baskets, min lift, min group size) for the missions chart
        self.mission_settings = mission_settings or (10, 1.5, 3)

    # ==================================================================
    # Shared drawing helpers
    # ==================================================================
    def _new_figure(self, width=9.0, height=5.5):
        plt.rcParams["font.family"] = "sans-serif"
        plt.rcParams["font.sans-serif"] = ["Segoe UI", "DejaVu Sans", "Arial"]
        figure, axes = plt.subplots(figsize=(width, height), dpi=150)
        figure.patch.set_facecolor("white")
        return figure, axes

    def _titles(self, figure, title, subtitle):
        """Put a bold finding-style title and a quiet subtitle at the top left."""
        figure.text(0.015, 0.975, title, ha="left", va="top", fontsize=14,
                    fontweight="bold", color=INK)
        figure.text(0.015, 0.915, subtitle, ha="left", va="top", fontsize=9.5, color=INK_SOFT)

    def _style_axes(self, axes, grid="y"):
        """Quiet axes: faint grid in one direction, only a bottom/left line."""
        for side in ("top", "right"):
            axes.spines[side].set_visible(False)
        for side in ("bottom", "left"):
            axes.spines[side].set_color(AXIS)
        axes.tick_params(colors=INK_SOFT, labelsize=9, length=0)
        axes.set_axisbelow(True)
        axes.grid(axis=grid, color=GRID, linewidth=0.8)
        axes.set_facecolor("white")

    def _no_data_chart(self, filename):
        figure, axes = self._new_figure()
        axes.axis("off")
        axes.text(0.5, 0.5, "No data yet.\nLoad the CSV file (menu option Refresh) and try again.",
                  ha="center", va="center", fontsize=12, color=INK_SOFT)
        return self._save(figure, filename)

    def _save(self, figure, filename):
        os.makedirs(self.folder, exist_ok=True)
        path = os.path.join(self.folder, filename)
        figure.savefig(path, facecolor="white")
        plt.close(figure)
        return path

    def _period_text(self):
        o = self.analytics.overview()
        return (f"{o['baskets']:,} baskets from {o['members']:,} members, "
                f"{o['first_date']} to {o['last_date']}")

    def _ranked_bars(self, labels, values, filename, title, subtitle, axis_label, height=5.5):
        """A horizontal bar chart, biggest bar on top, value printed at the end of each bar."""
        figure, axes = self._new_figure(height=height)
        positions = list(range(len(labels)))[::-1]          # first label at the top
        axes.barh(positions, values, height=0.62, color=BLUE)
        axes.set_yticks(positions)
        axes.set_yticklabels(labels, color=INK, fontsize=10)
        biggest = max(values) if len(values) else 1
        for position, value in zip(positions, values):
            axes.text(value + biggest * 0.012, position, f"{value:,}", va="center",
                      fontsize=9.5, color=INK)
        axes.set_xlim(0, biggest * 1.12)
        axes.set_xlabel(axis_label, color=INK_SOFT, fontsize=9.5)
        self._style_axes(axes, grid="x")
        self._titles(figure, title, subtitle)
        figure.subplots_adjust(left=0.22, right=0.97, top=0.84, bottom=0.11)
        return self._save(figure, filename)

    # ==================================================================
    # 1. Most frequently bought items
    # ==================================================================
    @_needs_data("01_top_items.png")
    def chart_top_items(self):
        table = self.analytics.top_items(10)
        top = table.iloc[0]
        title = f"{top['item'].capitalize()} is in {top['percent_of_baskets']:.0f}% of all baskets"
        return self._ranked_bars(
            [name for name in table["item"]], [int(v) for v in table["baskets"]],
            "01_top_items.png", title,
            f"The ten items found in the most baskets. {self._period_text()}",
            "Number of baskets containing the item")

    # ==================================================================
    # 2. Baskets per month
    # ==================================================================
    def _month_labels(self, axes, months):
        """Label every third month so the axis stays readable."""
        positions = list(range(len(months)))
        shown = [p for p in positions if p % 3 == 0]
        axes.set_xticks(shown)
        axes.set_xticklabels([months[p] for p in shown], rotation=0, fontsize=9)

    @_needs_data("02_monthly_baskets.png")
    def chart_monthly_baskets(self):
        table = self.analytics.monthly_activity()
        months = list(table["month"])
        values = [int(v) for v in table["baskets"]]
        x = list(range(len(months)))

        figure, axes = self._new_figure()
        axes.plot(x, values, color=BLUE, linewidth=2.2, solid_capstyle="round")
        # Label only the highest and lowest months and the last one (not every point).
        high = values.index(max(values))
        low = values.index(min(values))
        for index in sorted({high, low, len(values) - 1}):
            axes.plot(index, values[index], "o", color=BLUE, markersize=7,
                      markeredgecolor="white", markeredgewidth=1.5)
            last = index == len(values) - 1 and len(values) > 1
            axes.annotate(f"{values[index]}  ({months[index]})", (index, values[index]),
                          textcoords="offset points", xytext=(-6 if last else 0, 9),
                          ha="right" if last else "center",
                          fontsize=9, color=INK)
        axes.set_ylim(0, max(values) * 1.18)
        axes.set_xlim(-0.5, len(months) - 0.5)
        self._month_labels(axes, months)
        axes.set_ylabel("Baskets in the month", color=INK_SOFT, fontsize=9.5)
        self._style_axes(axes, grid="y")
        # The headline is worked out from the data, never assumed: compare the first and last
        # six months and only call traffic "steady" when they differ by less than 10%.
        edge = min(6, len(values))
        start_avg = sum(values[:edge]) / edge
        end_avg = sum(values[-edge:]) / edge
        change = (end_avg - start_avg) / start_avg if start_avg else 0
        trend = "steady" if abs(change) < 0.10 else ("rising" if change > 0 else "falling")
        self._titles(figure, f"Shop traffic is {trend}: {values[0]} baskets in {months[0]}, "
                             f"{values[-1]} in {months[-1]}",
                     f"Number of baskets (one member on one day) per month. {self._period_text()}")
        figure.subplots_adjust(left=0.09, right=0.97, top=0.84, bottom=0.1)
        return self._save(figure, "02_monthly_baskets.png")

    # ==================================================================
    # 3. Average basket size per month
    # ==================================================================
    @_needs_data("03_average_basket_size.png")
    def chart_average_basket_size(self):
        table = self.analytics.monthly_activity()
        months = list(table["month"])
        average = [float(a) / float(b) for a, b in zip(table["items_bought"], table["baskets"])]
        x = list(range(len(months)))

        # Compare the first and last calendar year when there are two or more.
        years = sorted({month[:4] for month in months})
        if len(years) >= 2:
            def year_average(year):
                rows = table[table["month"].str.startswith(year)]
                return rows["items_bought"].sum() / rows["baskets"].sum()
            first, last = year_average(years[0]), year_average(years[-1])
            title = (f"Baskets got bigger: {first:.1f} different items on average in {years[0]}, "
                     f"{last:.1f} in {years[-1]}")
        else:
            title = "Average number of different items per basket, by month"

        figure, axes = self._new_figure()
        axes.plot(x, average, color=BLUE, linewidth=2.2, solid_capstyle="round")
        for index in (0, len(average) - 1):
            axes.plot(index, average[index], "o", color=BLUE, markersize=7,
                      markeredgecolor="white", markeredgewidth=1.5)
            axes.annotate(f"{average[index]:.2f}", (index, average[index]),
                          textcoords="offset points", xytext=(0, 9), ha="center",
                          fontsize=9, color=INK)
        low = max(0.0, math.floor(min(average) * 10) / 10 - 0.2)
        axes.set_ylim(low, max(average) + 0.25)
        axes.set_xlim(-0.5, len(months) - 0.5)
        self._month_labels(axes, months)
        axes.set_ylabel(f"Different items per basket (axis starts at {low:.1f})",
                        color=INK_SOFT, fontsize=9.5)
        self._style_axes(axes, grid="y")
        self._titles(figure, title,
                     "Average number of different items in a basket, month by month. "
                     "Quantities are not counted.")
        figure.subplots_adjust(left=0.09, right=0.97, top=0.84, bottom=0.1)
        return self._save(figure, "03_average_basket_size.png")

    # ==================================================================
    # 4. Basket size distribution
    # ==================================================================
    @_needs_data("04_basket_sizes.png")
    def chart_basket_sizes(self):
        table = self.analytics.basket_size_distribution()
        sizes = [int(s) for s in table["basket_size"]]
        counts = [int(c) for c in table["baskets"]]
        percents = list(table["percent_of_baskets"])
        best = counts.index(max(counts))

        figure, axes = self._new_figure()
        axes.bar(sizes, counts, width=0.62, color=BLUE)
        for size, count, percent in zip(sizes, counts, percents):
            axes.text(size, count + max(counts) * 0.015, f"{count:,}\n{percent:.1f}%",
                      ha="center", va="bottom", fontsize=8.5, color=INK)
        axes.set_xticks(sizes)
        axes.set_ylim(0, max(counts) * 1.2)
        axes.set_xlabel("Different items in the basket", color=INK_SOFT, fontsize=9.5)
        axes.set_ylabel("Number of baskets", color=INK_SOFT, fontsize=9.5)
        self._style_axes(axes, grid="y")
        self._titles(figure,
                     f"{percents[best]:.0f}% of baskets contain exactly {sizes[best]} items",
                     f"Distribution of basket sizes. {self._period_text()}")
        figure.subplots_adjust(left=0.09, right=0.97, top=0.84, bottom=0.12)
        return self._save(figure, "04_basket_sizes.png")

    # ==================================================================
    # 5. Most active members
    # ==================================================================
    @_needs_data("05_top_members.png")
    def chart_top_members(self):
        table = self.analytics.top_members(10)
        labels = [f"member {m}" for m in table["member"]]
        values = [int(v) for v in table["baskets"]]
        title = f"The most active members made {values[0]} shopping trips"
        return self._ranked_bars(
            labels, values, "05_top_members.png", title,
            f"The ten members with the most baskets. The average member made "
            f"{self.analytics.overview()['avg_baskets_per_member']}.",
            "Number of baskets (shopping trips)")

    # ==================================================================
    # 6. Purchases by category
    # ==================================================================
    @_needs_data("06_categories.png")
    def chart_categories(self):
        table = self.analytics.category_frequency()
        top = table.iloc[0]
        title = (f"{top['category'].capitalize()} is the biggest category "
                 f"({top['percent_of_purchases']:.0f}% of purchases)")
        return self._ranked_bars(
            list(table["category"]), [int(v) for v in table["purchases"]],
            "06_categories.png", title,
            f"Purchases per category (our own grouping of {self.analytics.overview()['items']} items "
            f"into {len(table)} categories).",
            "Number of purchases", height=6.5)

    # ==================================================================
    # 7. Category lift heat map
    # ==================================================================
    @_needs_data("07_category_lift.png")
    def chart_category_lift(self):
        pairs = self.analytics.category_pair_lift()
        order = list(self.analytics.category_frequency()["category"])   # most popular first
        index = {name: i for i, name in enumerate(order)}
        size = len(order)

        grid = np.full((size, size), np.nan)
        for row in pairs.itertuples():
            a, b = index[row.category_a], index[row.category_b]
            grid[a, b] = row.lift
            grid[b, a] = row.lift

        below = int((pairs["lift"] < 1).sum())
        figure, axes = self._new_figure(width=10, height=8.2)
        colours = LinearSegmentedColormap.from_list("lift", [RED, NEUTRAL, BLUE])
        low = min(0.5, float(np.nanmin(grid)))
        high = max(1.5, float(np.nanmax(grid)))
        picture = axes.imshow(grid, cmap=colours, norm=TwoSlopeNorm(vmin=low, vcenter=1.0, vmax=high))

        for i in range(size):
            for j in range(size):
                if not np.isnan(grid[i, j]):
                    axes.text(j, i, f"{grid[i, j]:.2f}", ha="center", va="center",
                              fontsize=7.5, color=INK)
        axes.set_xticks(range(size))
        axes.set_yticks(range(size))
        axes.set_xticklabels(order, rotation=45, ha="right", fontsize=8.5, color=INK)
        axes.set_yticklabels(order, fontsize=8.5, color=INK)
        axes.tick_params(length=0)
        for side in axes.spines.values():
            side.set_visible(False)

        bar = figure.colorbar(picture, ax=axes, fraction=0.035, pad=0.02)
        bar.set_label("Lift: 1 = as often as chance", color=INK_SOFT, fontsize=9)
        bar.ax.tick_params(colors=INK_SOFT, labelsize=8.5, length=0)
        bar.outline.set_visible(False)

        self._titles(figure,
                     f"{below} of {len(pairs)} category pairs are bought together less often than chance",
                     "Blue = bought together MORE than chance, red = LESS. Categories are ordered "
                     "from most to least popular.")
        figure.subplots_adjust(left=0.2, right=0.95, top=0.88, bottom=0.2)
        return self._save(figure, "07_category_lift.png")

    # ==================================================================
    # 8. Shopping missions
    # ==================================================================
    def chart_shopping_missions(self):
        from src.graph_algorithms import GraphAlgorithms   # imported here: only this chart needs it

        graph = self.graph_provider()
        together, lift, size = self.mission_settings
        missions = GraphAlgorithms(graph).shopping_missions(together, lift, size)[:6]

        columns = 3
        rows = max(1, math.ceil(len(missions) / columns))
        figure, grid = plt.subplots(rows, columns, figsize=(11, 3.9 * rows + 0.9), dpi=150)
        figure.patch.set_facecolor("white")
        panels = np.atleast_1d(grid).ravel()

        for panel in panels:
            panel.axis("off")
        if not missions:
            panels[0].text(0.5, 0.5, "No shopping missions at these settings.\n"
                           "Try a lower lift or fewer shared baskets.",
                           ha="center", va="center", fontsize=11, color=INK_SOFT)

        for number, (mission, panel) in enumerate(zip(missions, panels), start=1):
            items = mission["items"]
            count = len(items)
            angles = [2 * math.pi * k / count + math.pi / 2 for k in range(count)]
            points = {name: (math.cos(a), math.sin(a)) for name, a in zip(items, angles)}

            for a_index in range(count):                    # draw the strong links first
                for b_index in range(a_index + 1, count):
                    a, b = items[a_index], items[b_index]
                    link = graph.lift(a, b) if graph.weight(a, b) >= together else 0
                    if link >= lift:
                        (x1, y1), (x2, y2) = points[a], points[b]
                        panel.plot([x1, x2], [y1, y2], color=BLUE, alpha=0.55,
                                   linewidth=1 + 2.5 * (link - lift), zorder=1)
                        panel.text((x1 + x2) / 2, (y1 + y2) / 2, f"{link:.1f}", fontsize=7.5,
                                   color=INK_SOFT, ha="center", va="center",
                                   bbox=dict(facecolor="white", edgecolor="none", pad=0.8))

            for name, (x, y) in points.items():
                panel.plot(x, y, "o", color=BLUE, markersize=9, markeredgecolor="white",
                           markeredgewidth=1.5, zorder=3)
                # Labels sit OUTSIDE the circle, pushed left or right of the dot, so a long
                # name such as "long life bakery product" never lands on another node.
                if x > 0.2:
                    panel.text(x + 0.12, y, name, ha="left", va="center", fontsize=8.5, color=INK)
                elif x < -0.2:
                    panel.text(x - 0.12, y, name, ha="right", va="center", fontsize=8.5, color=INK)
                else:
                    offset = 0.16 if y > 0 else -0.16
                    panel.text(x, y + offset, name, ha="center", va="center", fontsize=8.5, color=INK)
            panel.set_xlim(-3.1, 3.1)
            panel.set_ylim(-1.4, 1.4)
            panel.set_title(f"Mission {number}: {count} items, average lift {mission['average_lift']}",
                            fontsize=10, color=INK, loc="left")

        self._titles(figure, f"{len(missions)} groups of items that belong together",
                     f"Items linked by at least {together} shared baskets and a lift of {lift} or more. "
                     "Numbers on the lines are lift.")
        figure.subplots_adjust(left=0.02, right=0.98, top=0.86, bottom=0.03, wspace=0.05, hspace=0.18)
        return self._save(figure, "08_shopping_missions.png")

    # ==================================================================
    # All charts
    # ==================================================================
    def draw_all(self):
        """Draw every chart. Returns the list of file paths."""
        return [getattr(self, method)() for _, method in self.CHARTS]
