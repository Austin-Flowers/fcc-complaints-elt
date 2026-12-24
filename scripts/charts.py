"""Draw the README charts from the marts, once for light and once for dark GitHub.

FCC_DUCKDB_PATH=~/data/fcc/fcc.duckdb uv run python scripts/charts.py
"""

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import duckdb
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.figure import Figure
from matplotlib.patches import FancyBboxPatch

from fcc_elt.settings import Settings

DOCS = Path(__file__).parent.parent / "docs"
SOURCE = "FCC consumer complaints (opendata.fcc.gov). Filed by choice, not a random sample."

# The FCC's complaint center was closed while the federal government was shut down.
SHUTDOWNS = [(date(2019, 1, 3), date(2019, 1, 27)), (date(2025, 10, 1), date(2025, 11, 12))]

TILES = """
AK .. .. .. .. .. .. .. .. .. ME
.. .. .. .. .. .. .. .. .. VT NH
WA ID MT ND MN IL WI MI NY RI MA
OR NV WY SD IA IN OH PA NJ CT ..
CA UT CO NE MO KY WV VA MD DE ..
.. AZ NM KS AR TN NC SC DC .. ..
.. .. .. OK LA MS AL GA .. .. ..
HI .. .. TX .. .. .. .. FL .. PR
"""


@dataclass(frozen=True)
class Theme:
    name: str
    surface: str
    text: str
    muted: str
    grid: str
    series: tuple[str, str, str]
    ramp: tuple[str, str, str]


LIGHT = Theme(
    "light",
    "#ffffff",
    "#191919",
    "#666666",
    "#e6e6e6",
    ("#257de0", "#f47230", "#00b894"),
    ("#cce3fd", "#519ced", "#0e3d7e"),
)
DARK = Theme(
    "dark",
    "#0d1117",
    "#efefef",
    "#9c9c9c",
    "#2b3037",
    ("#338ced", "#e76624", "#00a888"),
    ("#0e3d7e", "#338ced", "#cce3fd"),
)


def main() -> None:
    plt.rcParams["font.family"] = "DejaVu Sans"
    with duckdb.connect(str(Settings.from_env().duckdb_path), read_only=True) as warehouse:
        for theme in (LIGHT, DARK):
            draw_issue_mix(warehouse, theme)
            draw_caller_id(warehouse, theme)
            draw_state_rates(warehouse, theme)


def draw_issue_mix(warehouse: duckdb.DuckDBPyConnection, theme: Theme) -> None:
    groups = ["Unwanted calls", "Billing and charges", "Availability and quality"]
    figure, axes = new_chart(
        theme,
        "Billing complaints jumped in July 2026 and stayed high",
        "Complaints filed per month, three largest issue groups. Grey: complaint center closed.",
        right=0.74,
    )
    ends = {}
    for group, color in zip(groups, theme.series, strict=True):
        months, counts = columns(
            warehouse,
            """
            select filed_month, complaints from marts.agg_issue_mix_month
            where
                issue_group = ? and filed_month > '2014-10-01'
                and filed_month < (select max(filed_month) from marts.agg_issue_mix_month)
            order by 1
            """,
            [group],
        )
        axes.plot(months, counts, color=color, linewidth=2, solid_joinstyle="round")
        ends[f"{group} {counts[-1]:,}"] = (months[-1], counts[-1], color)
    axes.set_ylim(0, 24_000)
    label_ends(axes, theme, ends, min_gap=1_500)
    axes.yaxis.set_major_formatter(lambda value, _: f"{value / 1000:.0f}K" if value else "0")
    finish_time_axis(axes, theme)
    save(figure, theme, "issue-mix")


def draw_caller_id(warehouse: duckdb.DuckDBPyConnection, theme: Theme) -> None:
    months, shares = columns(
        warehouse,
        """
        select filed_month, 100.0 * sum(from_own_state) / sum(with_both_states)
        from marts.agg_unwanted_calls_month
        where
            filed_month > '2014-10-01'
            and filed_month < (select max(filed_month) from marts.agg_unwanted_calls_month)
        group by 1
        having sum(with_both_states) >= 100
        order by 1
        """,
    )
    figure, axes = new_chart(
        theme,
        "Unwanted calls came to look local, and less so since 2023",
        "Share of unwanted calls whose caller ID shows an area code from the consumer's own state",
    )
    axes.plot(months, shares, color=theme.series[0], linewidth=2, solid_joinstyle="round")
    label_ends(axes, theme, {f"{shares[-1]:.0f}%": (months[-1], shares[-1], theme.series[0])})
    axes.yaxis.set_major_formatter(lambda value, _: f"{value:.0f}%")
    axes.set_ylim(0, 75)
    finish_time_axis(axes, theme)
    save(figure, theme, "caller-id")


def draw_state_rates(warehouse: duckdb.DuckDBPyConnection, theme: Theme) -> None:
    rates = dict(
        warehouse.execute(
            """
            select state, avg(complaints_per_100k)::double from marts.agg_state_month
            where
                is_complete_month and complaints_per_100k is not null
                and filed_month >= (
                    select max(filed_month) - interval '12 months' from marts.agg_state_month
                )
            group by 1
            """
        ).fetchall()
    )
    figure, axes = new_chart(
        theme,
        "Colorado files about twice as much per person as the median state",
        "Complaints per 100,000 residents and month, average of the last 12 complete months",
        size=(9, 6.6),
        right=0.95,
    )
    # DC is an outlier: a city measured against states. Capping the colour keeps the rest readable.
    scale = Normalize(min(rates.values()), sorted(rates.values())[-2])
    colors = LinearSegmentedColormap.from_list("rates", theme.ramp)
    rows = [line.split() for line in TILES.split("\n") if line]
    for y, row in enumerate(rows):
        for x, state in enumerate(row):
            if state == "..":
                continue
            color = colors(min(float(scale(rates[state])), 1.0))
            axes.add_patch(
                FancyBboxPatch(
                    (x + 0.05, -y + 0.05),
                    0.9,
                    0.9,
                    boxstyle="round,pad=0,rounding_size=0.08",
                    color=color,
                    linewidth=0,
                )
            )
            luminance = 0.2126 * color[0] + 0.7152 * color[1] + 0.0722 * color[2]
            ink = "#191919" if luminance > 0.45 else "#ffffff"
            axes.text(x + 0.5, -y + 0.62, state, ha="center", va="center", color=ink, fontsize=10)
            axes.text(
                x + 0.5, -y + 0.32, f"{rates[state]:.1f}", ha="center", color=ink, fontsize=9,
                va="center",
            )  # fmt: skip
    axes.set_xlim(0, 11)
    axes.set_ylim(-len(rows) + 1, 1)
    axes.set_aspect("equal")
    axes.axis("off")
    save(figure, theme, "state-rates")


def columns(warehouse: duckdb.DuckDBPyConnection, sql: str, values: list[str] | None = None) -> zip:
    return zip(*warehouse.execute(sql, values or []).fetchall(), strict=True)


def new_chart(
    theme: Theme,
    title: str,
    subtitle: str,
    size: tuple[float, float] = (9, 4.6),
    right: float = 0.92,
) -> tuple[Figure, Axes]:
    figure, axes = plt.subplots(figsize=size, facecolor=theme.surface)
    top = 0.6 / size[1]
    figure.subplots_adjust(left=0.07, right=right, top=1 - top - 0.05, bottom=0.6 / size[1])
    figure.text(0.03, 1 - top * 0.45, title, color=theme.text, fontsize=13, weight="bold")
    figure.text(0.03, 1 - top * 0.95, subtitle, color=theme.muted, fontsize=9.5)
    figure.text(0.03, 0.12 / size[1], SOURCE, color=theme.muted, fontsize=8)
    axes.set_facecolor(theme.surface)
    return figure, axes


def label_ends(
    axes: Axes, theme: Theme, ends: dict[str, tuple[date, float, str]], min_gap: float = 0
) -> None:
    """Name each line at its last point. Labels closer than `min_gap` are moved down."""
    label_y = float("inf")
    for text, (x, y, color) in sorted(ends.items(), key=lambda end: -end[1][1]):
        label_y = min(y, label_y - min_gap)
        axes.plot([x], [y], "o", color=color, markersize=8, mec=theme.surface, mew=2, clip_on=False)
        axes.annotate(
            text,
            (x, y),
            xytext=(x + timedelta(days=100), label_y),
            va="center",
            color=theme.text,
            fontsize=9.5,
            annotation_clip=False,
            arrowprops={"arrowstyle": "-", "color": theme.muted, "shrinkA": 1, "shrinkB": 5},
        )


def finish_time_axis(axes: Axes, theme: Theme) -> None:
    for start, end in SHUTDOWNS:
        axes.axvspan(start, end, color=theme.muted, alpha=0.3, linewidth=0)
    axes.set_xlim(date(2014, 11, 1), date(2026, 12, 1))
    axes.xaxis.set_major_locator(mdates.YearLocator(2, month=1))
    axes.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    axes.grid(axis="y", color=theme.grid, linewidth=1)
    axes.set_axisbelow(True)
    axes.tick_params(colors=theme.muted, length=0, labelsize=9)
    for side in axes.spines.values():
        side.set_visible(False)


def save(figure: Figure, theme: Theme, name: str) -> None:
    figure.savefig(DOCS / f"{name}-{theme.name}.png", dpi=180, facecolor=theme.surface)
    plt.close(figure)


if __name__ == "__main__":
    main()
