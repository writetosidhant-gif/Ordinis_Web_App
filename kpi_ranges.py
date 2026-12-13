"""Overview KPI time-range comparisons."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import pandas as pd

from financial_analysis import (
    compute_revenue_and_expenses,
    format_period_label,
    pct_change,
)

TrendGranularity = Literal["day", "week", "month", "quarter", "year"]
KpiTimeUnit = Literal["day", "month", "year"]


@dataclass
class KpiSnapshot:
    range_label: str
    revenue: float
    expenses: float
    net: float
    revenue_change_pct: float | None
    expense_change_pct: float | None
    compare_label: str
    working_days: float
    burn_change_pct: float | None = None


def _granularity_unit(granularity: TrendGranularity) -> str:
    units = {
        "day": "day",
        "week": "week",
        "month": "month",
        "quarter": "quarter",
        "year": "year",
    }
    return units.get(granularity, "period")


def kpi_range_choices(
    ledger: pd.DataFrame,
    trends: pd.DataFrame,
    granularity: TrendGranularity,
) -> list[tuple[str, str]]:
    """Return (range_id, label) pairs for the overview KPI selector."""
    unit = _granularity_unit(granularity)
    choices: list[tuple[str, str]] = []
    if not trends.empty:
        choices.append(("latest", f"Latest {unit}"))
        if len(trends) >= 2:
            choices.append(("prior", f"Previous {unit}"))
        if len(trends) >= 6:
            choices.append(("last_3", "Last 3 periods"))
        if len(trends) >= 12:
            choices.append(("last_6", "Last 6 periods"))

    dated = ledger.dropna(subset=["transaction_date"]) if not ledger.empty else pd.DataFrame()
    if not dated.empty:
        choices.extend(
            [
                ("last_7d", "Last 7 days"),
                ("last_30d", "Last 30 days"),
                ("last_90d", "Last 90 days"),
                ("ytd", "Year to date"),
            ]
        )

    choices.append(("all", "All data in file"))
    return choices


def _ledger_slice(
    ledger: pd.DataFrame,
    start: pd.Timestamp | None,
    end: pd.Timestamp | None,
) -> pd.DataFrame:
    if ledger.empty:
        return ledger
    if start is None and end is None:
        return ledger
    dated = ledger.dropna(subset=["transaction_date"]).copy()
    if dated.empty:
        return ledger
    start_ts = pd.Timestamp(start) if start is not None else dated["transaction_date"].min()
    end_ts = pd.Timestamp(end) if end is not None else dated["transaction_date"].max()
    mask = (dated["transaction_date"] >= start_ts) & (dated["transaction_date"] <= end_ts)
    return dated.loc[mask]


def _totals_from_ledger(slice_df: pd.DataFrame) -> tuple[float, float, float]:
    if slice_df.empty:
        return 0.0, 0.0, 0.0
    return compute_revenue_and_expenses(slice_df)


def _working_days(start: pd.Timestamp, end: pd.Timestamp) -> float:
    start_n = pd.Timestamp(start).normalize()
    end_n = pd.Timestamp(end).normalize()
    if end_n < start_n:
        return 1.0
    count = len(pd.bdate_range(start_n, end_n))
    return max(1.0, float(count))


def _snapshot_from_windows(
    *,
    range_label: str,
    current: pd.DataFrame,
    previous: pd.DataFrame | None,
    compare_label: str,
    day_start: pd.Timestamp | None = None,
    day_end: pd.Timestamp | None = None,
) -> KpiSnapshot:
    rev, exp, net = _totals_from_ledger(current)
    prev_rev_pct: float | None = None
    prev_exp_pct: float | None = None
    burn_change_pct: float | None = None
    if previous is not None and not previous.empty:
        p_rev, p_exp, _ = _totals_from_ledger(previous)
        prev_rev_pct = pct_change(rev, p_rev)
        prev_exp_pct = pct_change(exp, p_exp)

    if day_start is not None and day_end is not None:
        working_days = _working_days(day_start, day_end)
    else:
        working_days = 22.0

    if previous is not None and not previous.empty and exp and working_days:
        p_rev, p_exp, _ = _totals_from_ledger(previous)
        if p_exp and "transaction_date" in previous.columns:
            valid = previous["transaction_date"].dropna()
            if not valid.empty:
                p_wd = _working_days(valid.min(), valid.max())
                if p_wd:
                    cur_burn = exp / working_days
                    prev_burn = p_exp / p_wd
                    burn_change_pct = pct_change(cur_burn, prev_burn)

    return KpiSnapshot(
        range_label=range_label,
        revenue=rev,
        expenses=exp,
        net=net,
        revenue_change_pct=prev_rev_pct,
        expense_change_pct=prev_exp_pct,
        compare_label=compare_label,
        working_days=working_days,
        burn_change_pct=burn_change_pct,
    )


def _custom_range_label(unit: KpiTimeUnit, count: int) -> str:
    word = {"day": ("day", "days"), "month": ("month", "months"), "year": ("year", "years")}[unit]
    label = word[0] if count == 1 else word[1]
    return f"Last {count} {label}"


def _windows_for_custom_range(
    max_dt: pd.Timestamp, unit: KpiTimeUnit, count: int
) -> tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp, pd.Timestamp, str]:
    max_dt = pd.Timestamp(max_dt).normalize()
    count = max(1, int(count))

    if unit == "day":
        cur_end = max_dt
        cur_start = max_dt - pd.Timedelta(days=count - 1)
        prev_end = cur_start - pd.Timedelta(days=1)
        prev_start = prev_end - pd.Timedelta(days=count - 1)
        day_word = "day" if count == 1 else "days"
        compare = f"prior {count} {day_word}"
    elif unit == "month":
        cur_end = max_dt
        cur_start = (max_dt.to_period("M") - (count - 1)).start_time
        prev_end = cur_start - pd.Timedelta(days=1)
        prev_start = (prev_end.to_period("M") - (count - 1)).start_time
        month_word = "month" if count == 1 else "months"
        compare = f"prior {count} {month_word}"
    else:
        cur_end = max_dt
        cur_start = pd.Timestamp(year=max_dt.year - count + 1, month=1, day=1)
        prev_end = cur_start - pd.Timedelta(days=1)
        prev_start = pd.Timestamp(year=prev_end.year - count + 1, month=1, day=1)
        year_word = "year" if count == 1 else "years"
        compare = f"prior {count} {year_word}"

    return cur_start, cur_end, prev_start, prev_end, compare


def custom_window_date_bounds(
    ledger: pd.DataFrame,
    unit: KpiTimeUnit,
    count: int,
) -> tuple[pd.Timestamp | None, pd.Timestamp | None, str]:
    """Inclusive start/end dates for the current custom window (from latest dated row)."""
    count = max(1, min(int(count), 999))
    label = _custom_range_label(unit, count)
    if ledger.empty or "transaction_date" not in ledger.columns:
        return None, None, label
    dated = ledger.dropna(subset=["transaction_date"])
    if dated.empty:
        return None, None, label
    max_dt = pd.Timestamp(dated["transaction_date"].max())
    cur_start, cur_end, _, _, _ = _windows_for_custom_range(max_dt, unit, count)
    return cur_start, cur_end, label


def slice_ledger_by_dates(
    ledger: pd.DataFrame,
    start: pd.Timestamp | None,
    end: pd.Timestamp | None,
) -> pd.DataFrame:
    """Public alias for date-filtered ledger rows."""
    return _ledger_slice(ledger, start, end)


def compute_kpi_custom_window(
    ledger: pd.DataFrame,
    unit: KpiTimeUnit,
    count: int,
) -> KpiSnapshot:
    """Sum ledger activity over the last N days/months/years vs the prior N."""
    count = max(1, min(int(count), 999))
    label = _custom_range_label(unit, count)

    if ledger.empty:
        return KpiSnapshot(
            range_label=label,
            revenue=0.0,
            expenses=0.0,
            net=0.0,
            revenue_change_pct=None,
            expense_change_pct=None,
            compare_label="prior period",
            working_days=22.0,
        )

    dated = ledger.dropna(subset=["transaction_date"])
    if dated.empty:
        rev, exp, net = _totals_from_ledger(ledger)
        return KpiSnapshot(
            range_label="All data (no dates)",
            revenue=rev,
            expenses=exp,
            net=net,
            revenue_change_pct=None,
            expense_change_pct=None,
            compare_label="prior period",
            working_days=22.0,
        )

    max_dt = pd.Timestamp(dated["transaction_date"].max())
    cur_start, cur_end, prev_start, prev_end, compare = _windows_for_custom_range(
        max_dt, unit, count
    )
    current = _ledger_slice(ledger, cur_start, cur_end)
    previous = _ledger_slice(ledger, prev_start, prev_end)
    return _snapshot_from_windows(
        range_label=label,
        current=current,
        previous=previous,
        compare_label=compare,
        day_start=cur_start,
        day_end=cur_end,
    )


def compute_kpi_snapshot(
    ledger: pd.DataFrame,
    trends: pd.DataFrame,
    granularity: TrendGranularity,
    range_id: str,
) -> KpiSnapshot:
    """Compute KPI values and period-over-period comparison for a selected range."""
    if ledger.empty:
        return KpiSnapshot(
            range_label="All data",
            revenue=0.0,
            expenses=0.0,
            net=0.0,
            revenue_change_pct=None,
            expense_change_pct=None,
            compare_label="prior period",
            working_days=22.0,
        )

    dated = ledger.dropna(subset=["transaction_date"])
    has_dates = not dated.empty
    unit = _granularity_unit(granularity)

    if range_id == "all":
        rev, exp, net = _totals_from_ledger(ledger)
        wd = 22.0
        if has_dates:
            wd = _working_days(dated["transaction_date"].min(), dated["transaction_date"].max())
        return KpiSnapshot(
            range_label="All data in file",
            revenue=rev,
            expenses=exp,
            net=net,
            revenue_change_pct=None,
            expense_change_pct=None,
            compare_label="prior period",
            working_days=wd,
        )

    if not has_dates:
        return compute_kpi_snapshot(ledger, trends, granularity, "all")

    if range_id in {"latest", "prior", "last_3", "last_6"} and not trends.empty:
        if range_id == "latest":
            n, offset = 1, 0
        elif range_id == "prior":
            n, offset = 1, 1
        elif range_id == "last_3":
            n, offset = 3, 0
        else:
            n, offset = 6, 0

        end_idx = len(trends) - offset
        start_idx = end_idx - n
        if start_idx < 0:
            start_idx = 0
        window = trends.iloc[start_idx:end_idx]
        if window.empty:
            return compute_kpi_snapshot(ledger, trends, granularity, "all")

        cur_start = pd.Timestamp(window["period"].min())
        cur_end = pd.Timestamp(window["period"].max())
        if granularity == "month":
            cur_end = (cur_end + pd.offsets.MonthEnd(0)).normalize()
        elif granularity == "week":
            cur_end = cur_end + pd.Timedelta(days=6)
        elif granularity == "quarter":
            cur_end = (cur_end + pd.offsets.QuarterEnd(0)).normalize()
        elif granularity == "year":
            cur_end = (cur_end + pd.offsets.YearEnd(0)).normalize()

        current = _ledger_slice(ledger, cur_start, cur_end)

        prev_window = trends.iloc[max(0, start_idx - n) : start_idx]
        previous = pd.DataFrame()
        compare_label = f"prior {unit}" if n == 1 else f"prior {n} periods"
        if not prev_window.empty:
            p_start = pd.Timestamp(prev_window["period"].min())
            p_end = pd.Timestamp(prev_window["period"].max())
            if granularity == "month":
                p_end = (p_end + pd.offsets.MonthEnd(0)).normalize()
            elif granularity == "week":
                p_end = p_end + pd.Timedelta(days=6)
            elif granularity == "quarter":
                p_end = (p_end + pd.offsets.QuarterEnd(0)).normalize()
            elif granularity == "year":
                p_end = (p_end + pd.offsets.YearEnd(0)).normalize()
            previous = _ledger_slice(ledger, p_start, p_end)
            if n == 1:
                compare_label = format_period_label(prev_window.iloc[-1]["period"], granularity)
        else:
            compare_label = f"prior {unit}"

        if range_id == "latest":
            label = format_period_label(window.iloc[-1]["period"], granularity)
        elif range_id == "prior":
            label = format_period_label(window.iloc[-1]["period"], granularity)
        elif range_id == "last_3":
            label = "Last 3 periods"
        else:
            label = "Last 6 periods"

        return _snapshot_from_windows(
            range_label=label,
            current=current,
            previous=previous if not previous.empty else None,
            compare_label=compare_label,
            day_start=cur_start,
            day_end=cur_end,
        )

    if range_id in {"last_7d", "last_30d", "last_90d", "ytd"}:
        max_dt = pd.Timestamp(dated["transaction_date"].max()).normalize()
        if range_id == "ytd":
            cur_start = pd.Timestamp(year=max_dt.year, month=1, day=1)
            cur_end = max_dt
            label = f"Year to date {max_dt.year}"
            prev_start = pd.Timestamp(year=max_dt.year - 1, month=1, day=1)
            prev_end = pd.Timestamp(year=max_dt.year - 1, month=max_dt.month, day=max_dt.day)
            compare_label = f"same window in {max_dt.year - 1}"
        else:
            days = {"last_7d": 7, "last_30d": 30, "last_90d": 90}[range_id]
            cur_end = max_dt
            cur_start = max_dt - pd.Timedelta(days=days - 1)
            label = f"Last {days} days"
            prev_end = cur_start - pd.Timedelta(days=1)
            prev_start = prev_end - pd.Timedelta(days=days - 1)
            compare_label = f"prior {days} days"

        current = _ledger_slice(ledger, cur_start, cur_end)
        previous = _ledger_slice(ledger, prev_start, prev_end)
        return _snapshot_from_windows(
            range_label=label,
            current=current,
            previous=previous,
            compare_label=compare_label,
            day_start=cur_start,
            day_end=cur_end,
        )

    return compute_kpi_snapshot(ledger, trends, granularity, "all")
