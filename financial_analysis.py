"""Parse nonprofit-style spreadsheets and produce summary metrics + advice."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from difflib import get_close_matches
from typing import Literal

import pandas as pd

_HEADER_HINTS = (
    "amount",
    "date",
    "category",
    "type",
    "revenue",
    "expense",
    "income",
    "description",
    "account",
    "transaction",
    "memo",
    "debit",
    "credit",
)

AdviceLevel = Literal["info", "watch", "action"]


@dataclass
class AdviceItem:
    level: AdviceLevel
    title: str
    detail: str
    action: str


@dataclass
class FinancialSummary:
    total_income: float
    total_expenses: float
    net: float
    expense_by_category: pd.Series
    income_by_category: pd.Series
    months_of_data: int | None
    monthly_burn: float | None
    cash_on_hand: float | None
    runway_months: float | None


@dataclass
class AnalysisResult:
    df: pd.DataFrame
    summary: FinancialSummary
    advice: list[AdviceItem] = field(default_factory=list)
    mapping_note: str = ""
    ledger: pd.DataFrame = field(default_factory=pd.DataFrame)
    monthly_trends: pd.DataFrame = field(default_factory=pd.DataFrame)
    trend_granularity: str = "month"
    period_label: str = "All periods"
    revenue_mom_pct: float | None = None
    expense_mom_pct: float | None = None
    headline_revenue: float = 0.0
    headline_expenses: float = 0.0
    headline_net: float = 0.0


def _score_header_row(values: list) -> int:
    score = 0
    for value in values:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            continue
        text = str(value).strip().lower()
        if not text or text.startswith("unnamed"):
            continue
        for hint in _HEADER_HINTS:
            if hint in text:
                score += 2
        if re.match(r"^[a-z][a-z0-9 _\-/]{0,40}$", text) and not re.fullmatch(r"[\d.,\-+$]+", text):
            score += 1
    return score


def _clean_loaded_frame(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out = out.dropna(axis=1, how="all")
    out = out.dropna(how="all")
    out.columns = [
        str(c).strip() if not str(c).startswith("Unnamed") else ""
        for c in out.columns
    ]
    # Drop trailing unnamed columns from merged Excel cells.
    while len(out.columns) > 0 and out.columns[-1] == "":
        out = out.iloc[:, :-1]
    if any(c == "" for c in out.columns):
        out.columns = [
            f"column_{i}" if c == "" else c for i, c in enumerate(out.columns)
        ]
    return out


def _excel_engine(name: str) -> str | None:
    lower = name.lower()
    if lower.endswith(".xlsx"):
        return "openpyxl"
    if lower.endswith(".xls"):
        return "xlrd"
    return None


def _read_excel_from_buffer(buf: io.BytesIO, name: str) -> pd.DataFrame:
    engine = _excel_engine(name)
    buf.seek(0)
    try:
        xl = pd.ExcelFile(buf, engine=engine)
    except ImportError as exc:
        if name.lower().endswith(".xls"):
            raise ValueError(
                "Legacy .xls files need the xlrd package. Save as .xlsx or run: pip install xlrd"
            ) from exc
        raise
    except Exception:
        buf.seek(0)
        xl = pd.ExcelFile(buf)

    best_df: pd.DataFrame | None = None
    best_score = -1

    for sheet in xl.sheet_names:
        buf.seek(0)
        preview = pd.read_excel(
            buf,
            sheet_name=sheet,
            header=None,
            nrows=20,
            engine=xl.engine,
        )
        if preview.empty:
            continue

        header_row = 0
        row_score = -1
        for i in range(min(len(preview), 20)):
            score = _score_header_row(preview.iloc[i].tolist())
            if score > row_score:
                row_score = score
                header_row = i

        buf.seek(0)
        df = pd.read_excel(
            buf,
            sheet_name=sheet,
            header=header_row,
            engine=xl.engine,
        )
        df = _clean_loaded_frame(df)
        if df.empty:
            continue

        usable = row_score if row_score > 0 else len(df.columns)
        if usable > best_score:
            best_score = usable
            best_df = df

    if best_df is not None:
        return best_df

    buf.seek(0)
    return _clean_loaded_frame(pd.read_excel(buf, engine=engine))


def read_spreadsheet_bytes(data: bytes, name: str) -> pd.DataFrame:
    """Load CSV or Excel from in-memory upload bytes."""
    if not data:
        raise ValueError("The uploaded file is empty.")
    buf = io.BytesIO(data)
    lower = name.lower()
    if lower.endswith(".csv"):
        buf.seek(0)
        return pd.read_csv(buf)
    if lower.endswith((".xlsx", ".xls", ".xlsm")):
        return _read_excel_from_buffer(buf, name)
    raise ValueError("Upload a CSV or Excel (.xlsx, .xls) file.")


def load_spreadsheet(uploaded_file) -> pd.DataFrame:
    name = uploaded_file.name
    if hasattr(uploaded_file, "getvalue"):
        return read_spreadsheet_bytes(uploaded_file.getvalue(), name)
    if name.lower().endswith(".csv"):
        return pd.read_csv(uploaded_file)
    if name.lower().endswith((".xlsx", ".xls", ".xlsm")):
        return _read_excel_from_buffer(io.BytesIO(uploaded_file.read()), name)
    raise ValueError("Upload a CSV or Excel (.xlsx) file.")


def _normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out.columns = [
        re.sub(r"\s+", " ", str(c).strip().lower()) for c in out.columns
    ]
    return out


def _norm_col_name(name: str | None) -> str | None:
    if not name or name == "— auto —":
        return None
    return re.sub(r"\s+", " ", str(name).strip().lower())


def detect_column_mapping(df: pd.DataFrame) -> dict[str, str | None]:
    """Suggest column mapping using normalized header names."""
    work = _normalize_columns(df)
    cols = list(work.columns)
    return {
        "amount": _find_column(cols, ("amount", "value", "total", "balance change")),
        "category": _find_column(
            cols, ("category", "account", "program", "department", "description")
        ),
        "type": _find_column(cols, ("type", "flow", "transaction type", "in/out")),
        "date": _find_column(cols, ("date", "month", "period", "transaction date")),
    }


def _find_column(columns: list[str], candidates: tuple[str, ...]) -> str | None:
    for cand in candidates:
        for col in columns:
            if cand == col or cand in col:
                return col
    return None


def pct_change(current: float, previous: float) -> float | None:
    """Percent change from previous to current. None if previous is zero."""
    if previous == 0:
        return None
    return (current - previous) / previous * 100


def format_pct_change(pct: float | None, *, compared_to: str = "prior month") -> str:
    if pct is None:
        return f"No {compared_to} to compare"
    arrow = "↑" if pct >= 0 else "↓"
    label = compared_to if compared_to.lower().endswith("month") else compared_to
    if label.lower() == "prior month":
        return f"{arrow} {abs(pct):.1f}% vs prior month"
    return f"{arrow} {abs(pct):.1f}% vs {label}"


def compute_revenue_and_expenses(ledger: pd.DataFrame) -> tuple[float, float, float]:
    """Sum revenue (inflows) and expenses (outflows) from signed ledger amounts."""
    revenue = float(ledger.loc[ledger["signed_amount"] > 0, "signed_amount"].sum())
    expenses = float(-ledger.loc[ledger["signed_amount"] < 0, "signed_amount"].sum())
    return revenue, expenses, revenue - expenses


def _parse_amount(series: pd.Series) -> pd.Series:
    if series.dtype == object:
        cleaned = (
            series.astype(str)
            .str.replace(r"[\$,]", "", regex=True)
            .str.replace(r"\(([^)]+)\)", r"-\1", regex=True)
            .str.strip()
        )
        return pd.to_numeric(cleaned, errors="coerce")
    return pd.to_numeric(series, errors="coerce")


def _row_date(work: pd.DataFrame, date_col: str | None, idx) -> pd.Timestamp | pd.NaT:
    if not date_col or date_col not in work.columns:
        return pd.NaT
    return pd.to_datetime(work.loc[idx, date_col], errors="coerce")


TrendGranularity = Literal["day", "week", "month", "quarter", "year"]


def _choose_trend_granularity(dates: pd.Series) -> TrendGranularity:
    valid = pd.to_datetime(dates, errors="coerce").dropna()
    if valid.empty:
        return "month"
    span_days = (valid.max() - valid.min()).days
    unique_days = valid.dt.normalize().nunique()
    if span_days <= 21:
        return "day"
    if span_days <= 45:
        return "week"
    if span_days <= 730:
        return "month"
    if span_days <= 1825:
        return "quarter"
    return "year"


def _assign_period_series(dates: pd.Series, granularity: TrendGranularity) -> pd.Series:
    ts = pd.to_datetime(dates, errors="coerce")
    if granularity == "day":
        return ts.dt.normalize()
    if granularity == "week":
        return ts.dt.to_period("W-MON").dt.start_time
    if granularity == "month":
        return ts.dt.to_period("M").dt.to_timestamp()
    if granularity == "quarter":
        return ts.dt.to_period("Q").dt.to_timestamp()
    return ts.dt.to_period("Y").dt.to_timestamp()


def format_period_label(
    period: pd.Timestamp | str,
    granularity: TrendGranularity,
    *,
    axis: bool = False,
) -> str:
    ts = pd.Timestamp(period)
    compact = axis
    if granularity == "day":
        return ts.strftime("%m/%d") if compact else ts.strftime("%b %d, %Y")
    if granularity == "week":
        if compact:
            return ts.strftime("%m/%d")
        week_end = ts + pd.Timedelta(days=6)
        if ts.month == week_end.month and ts.year == week_end.year:
            return f"{ts.strftime('%b %d')}–{week_end.strftime('%d, %Y')}"
        return f"{ts.strftime('%b %d')}–{week_end.strftime('%b %d, %Y')}"
    if granularity == "month":
        return ts.strftime("%b %Y") if compact else ts.strftime("%B %Y")
    if granularity == "quarter":
        quarter = (ts.month - 1) // 3 + 1
        return f"Q{quarter} '{ts.strftime('%y')}" if compact else f"Q{quarter} {ts.year}"
    return ts.strftime("%Y")


def trend_axis_title(granularity: TrendGranularity) -> str:
    titles = {
        "day": "Day",
        "week": "Week",
        "month": "Month",
        "quarter": "Quarter",
        "year": "Year",
    }
    return titles.get(granularity, "Period")


def prior_period_phrase(granularity: TrendGranularity) -> str:
    phrases = {
        "day": "prior day",
        "week": "prior week",
        "month": "prior month",
        "quarter": "prior quarter",
        "year": "prior year",
    }
    return phrases.get(granularity, "prior period")


def trend_range_label(trends: pd.DataFrame, granularity: TrendGranularity) -> str:
    if trends.empty:
        return ""
    start = pd.Timestamp(trends["period"].min())
    end = pd.Timestamp(trends["period"].max())
    if granularity == "day":
        if start.year == end.year:
            return f"{start.strftime('%b %d').upper()} — {end.strftime('%b %d').upper()} {end.year}"
        return (
            f"{start.strftime('%b %d, %Y').upper()} — {end.strftime('%b %d, %Y').upper()}"
        )
    if granularity == "week":
        return (
            f"{format_period_label(start, 'week', axis=True).upper()} — "
            f"{format_period_label(end, 'week').upper()}"
        )
    if granularity == "year":
        return f"{start.year} — {end.year}"
    return (
        f"{format_period_label(start, granularity, axis=True).upper()} — "
        f"{format_period_label(end, granularity).upper()}"
    )


def _trends_at_granularity(
    dated: pd.DataFrame, granularity: TrendGranularity
) -> pd.DataFrame:
    work = dated.copy()
    work["period"] = _assign_period_series(work["transaction_date"], granularity)
    revenue = (
        work.loc[work["signed_amount"] > 0]
        .groupby("period")["signed_amount"]
        .sum()
    )
    expenses = (
        work.loc[work["signed_amount"] < 0]
        .groupby("period")["signed_amount"]
        .sum()
        .abs()
    )
    trends = pd.concat([revenue, expenses], axis=1, keys=["revenue", "expenses"]).fillna(0)
    return trends.reset_index().sort_values("period")


def _fallback_trends_from_amounts(ledger: pd.DataFrame) -> tuple[pd.DataFrame, TrendGranularity]:
    rev, exp, _ = compute_revenue_and_expenses(ledger)
    if rev == 0 and exp == 0:
        return pd.DataFrame(), "month"
    period = pd.Timestamp.today().normalize()
    if "transaction_date" in ledger.columns:
        valid = pd.to_datetime(ledger["transaction_date"], errors="coerce").dropna()
        if not valid.empty:
            period = pd.Timestamp(valid.max()).normalize()
    one = pd.DataFrame([{"period": period, "revenue": float(rev), "expenses": float(exp)}])
    return one, "month"


def _period_trends(ledger: pd.DataFrame) -> tuple[pd.DataFrame, TrendGranularity]:
    if "transaction_date" not in ledger.columns:
        return _fallback_trends_from_amounts(ledger)
    dated = ledger.dropna(subset=["transaction_date"]).copy()
    if dated.empty:
        return _fallback_trends_from_amounts(ledger)

    auto = _choose_trend_granularity(dated["transaction_date"])
    order: list[TrendGranularity] = ["day", "week", "month", "quarter", "year"]
    auto_idx = order.index(auto)
    best = pd.DataFrame()
    best_gran: TrendGranularity = auto
    for gran in order[: auto_idx + 1]:
        candidate = _trends_at_granularity(dated, gran)
        if len(candidate) > len(best):
            best, best_gran = candidate, gran
        if len(candidate) >= 2:
            best, best_gran = candidate, gran
            break
    if best.empty:
        return _fallback_trends_from_amounts(ledger)
    return best, best_gran


def _headline_from_trends(
    trends: pd.DataFrame,
    fallback_income: float,
    fallback_expenses: float,
    *,
    granularity: TrendGranularity = "month",
) -> tuple[str, float, float, float, float | None, float | None]:
    if trends.empty or len(trends) < 1:
        net = fallback_income - fallback_expenses
        return ("All periods", fallback_income, fallback_expenses, net, None, None)

    latest = trends.iloc[-1]
    label = format_period_label(latest["period"], granularity)
    rev = float(latest["revenue"])
    exp = float(latest["expenses"])
    net = rev - exp
    rev_mom: float | None = None
    exp_mom: float | None = None
    if len(trends) >= 2:
        prev = trends.iloc[-2]
        rev_mom = pct_change(rev, float(prev["revenue"]))
        exp_mom = pct_change(exp, float(prev["expenses"]))
    return (label, rev, exp, net, rev_mom, exp_mom)


def _expenses_for_latest_period(
    ledger: pd.DataFrame,
    trends: pd.DataFrame,
    *,
    granularity: TrendGranularity = "month",
) -> pd.Series:
    if trends.empty or "transaction_date" not in ledger.columns:
        mask = ledger["signed_amount"] < 0
        return (
            ledger.loc[mask]
            .groupby("category")["signed_amount"]
            .sum()
            .abs()
            .sort_values(ascending=False)
        )
    latest_period = pd.Timestamp(trends.iloc[-1]["period"])
    dated = ledger.dropna(subset=["transaction_date"]).copy()
    dated["period"] = _assign_period_series(dated["transaction_date"], granularity)
    slice_df = dated[dated["period"] == latest_period]
    return (
        slice_df.loc[slice_df["signed_amount"] < 0]
        .groupby("category")["signed_amount"]
        .sum()
        .abs()
        .sort_values(ascending=False)
    )


def _ledger_for_breakdown_window(
    ledger: pd.DataFrame,
    start: pd.Timestamp | None = None,
    end: pd.Timestamp | None = None,
) -> pd.DataFrame:
    if ledger.empty:
        return ledger
    if start is None and end is None:
        return ledger
    if "transaction_date" not in ledger.columns:
        return ledger
    dated = ledger.dropna(subset=["transaction_date"]).copy()
    if dated.empty:
        return ledger
    start_ts = (
        pd.Timestamp(start) if start is not None else dated["transaction_date"].min()
    )
    end_ts = pd.Timestamp(end) if end is not None else dated["transaction_date"].max()
    mask = (dated["transaction_date"] >= start_ts) & (dated["transaction_date"] <= end_ts)
    return dated.loc[mask]


def category_breakdown_for_range(
    ledger: pd.DataFrame,
    start: pd.Timestamp | None = None,
    end: pd.Timestamp | None = None,
) -> tuple[pd.Series, pd.Series]:
    """Sum expenses and revenue by category over an optional inclusive date window."""
    work = _ledger_for_breakdown_window(ledger, start, end)
    if work.empty:
        return pd.Series(dtype=float), pd.Series(dtype=float)
    exp_mask = work["signed_amount"] < 0
    rev_mask = work["signed_amount"] > 0
    expenses = pd.Series(dtype=float)
    revenue = pd.Series(dtype=float)
    if exp_mask.any():
        expenses = (
            work.loc[exp_mask]
            .groupby("category")["signed_amount"]
            .sum()
            .abs()
            .sort_values(ascending=False)
        )
    if rev_mask.any():
        revenue = (
            work.loc[rev_mask]
            .groupby("category")["signed_amount"]
            .sum()
            .sort_values(ascending=False)
        )
    return expenses, revenue


def expense_by_category_for_range(
    ledger: pd.DataFrame,
    start: pd.Timestamp | None = None,
    end: pd.Timestamp | None = None,
) -> pd.Series:
    """Sum expenses by category over an optional inclusive date window."""
    expenses, _ = category_breakdown_for_range(ledger, start, end)
    return expenses


def revenue_by_category_for_range(
    ledger: pd.DataFrame,
    start: pd.Timestamp | None = None,
    end: pd.Timestamp | None = None,
) -> pd.Series:
    """Sum revenue by category over an optional inclusive date window."""
    _, revenue = category_breakdown_for_range(ledger, start, end)
    return revenue


def category_breakdown_for_latest_period(
    ledger: pd.DataFrame,
    trends: pd.DataFrame,
    *,
    granularity: TrendGranularity = "month",
) -> tuple[pd.Series, pd.Series]:
    """Expense and revenue by category for the latest period in the trend series."""
    if trends.empty or "transaction_date" not in ledger.columns:
        expenses = ledger.loc[ledger["signed_amount"] < 0]
        revenue = ledger.loc[ledger["signed_amount"] > 0]
        exp_by = (
            expenses.groupby("category")["signed_amount"].sum().abs().sort_values(ascending=False)
            if not expenses.empty
            else pd.Series(dtype=float)
        )
        rev_by = (
            revenue.groupby("category")["signed_amount"].sum().sort_values(ascending=False)
            if not revenue.empty
            else pd.Series(dtype=float)
        )
        return exp_by, rev_by
    latest_period = pd.Timestamp(trends.iloc[-1]["period"])
    dated = ledger.dropna(subset=["transaction_date"]).copy()
    dated["period"] = _assign_period_series(dated["transaction_date"], granularity)
    slice_df = dated[dated["period"] == latest_period]
    exp_rows = slice_df.loc[slice_df["signed_amount"] < 0]
    rev_rows = slice_df.loc[slice_df["signed_amount"] > 0]
    exp_by = (
        exp_rows.groupby("category")["signed_amount"].sum().abs().sort_values(ascending=False)
        if not exp_rows.empty
        else pd.Series(dtype=float)
    )
    rev_by = (
        rev_rows.groupby("category")["signed_amount"].sum().sort_values(ascending=False)
        if not rev_rows.empty
        else pd.Series(dtype=float)
    )
    return exp_by, rev_by


def trends_for_ledger_slice(ledger: pd.DataFrame) -> tuple[pd.DataFrame, TrendGranularity]:
    """Revenue/expense trends for a (possibly filtered) ledger."""
    return _period_trends(ledger)


def _infer_flow_type(value: str) -> str | None:
    text = str(value).lower().strip()
    income_words = ("income", "revenue", "donation", "grant", "inflow", "credit")
    expense_words = ("expense", "cost", "spend", "payment", "outflow", "debit")
    if any(w in text for w in income_words):
        return "income"
    if any(w in text for w in expense_words):
        return "expense"
    return None


def analyze(
    df: pd.DataFrame,
    *,
    amount_col: str | None = None,
    category_col: str | None = None,
    type_col: str | None = None,
    date_col: str | None = None,
    cash_balance: float | None = None,
) -> AnalysisResult:
    work = _normalize_columns(df)
    cols = list(work.columns)

    amount_col = _norm_col_name(amount_col)
    category_col = _norm_col_name(category_col)
    type_col = _norm_col_name(type_col)
    date_col = _norm_col_name(date_col)

    amount_col = amount_col or _find_column(
        cols, ("amount", "value", "total", "balance change", "transaction amount")
    )
    category_col = category_col or _find_column(
        cols, ("category", "account", "program", "department", "description", "memo")
    )
    type_col = type_col or _find_column(
        cols, ("type", "flow", "transaction type", "in/out")
    )
    date_col = date_col or _find_column(
        cols, ("date", "month", "period", "transaction date")
    )

    income_col = _find_column(cols, ("income", "revenue", "donations", "grants"))
    expense_col = _find_column(cols, ("expense", "expenses", "costs", "spending"))

    records: list[dict] = []
    mapping_note = ""

    if amount_col:
        amounts = _parse_amount(work[amount_col]).fillna(0)
        if category_col:
            categories = work[category_col].astype(str).fillna("Uncategorized")
        else:
            categories = pd.Series(["Uncategorized"] * len(work), index=work.index)
        if type_col:
            for idx in work.index:
                cat = str(categories.loc[idx])
                amt = amounts.loc[idx]
                raw_type = work.loc[idx, type_col]
                flow = _infer_flow_type(raw_type) or "expense"
                signed = abs(amt) if flow == "income" else -abs(amt)
                records.append(
                    {
                        "category": cat,
                        "signed_amount": signed,
                        "transaction_date": _row_date(work, date_col, idx),
                    }
                )
        else:
            for idx in work.index:
                cat = str(categories.loc[idx])
                amt = amounts.loc[idx]
                signed = abs(amt) if amt >= 0 else amt
                records.append(
                    {
                        "category": cat,
                        "signed_amount": signed,
                        "transaction_date": _row_date(work, date_col, idx),
                    }
                )
        mapping_note = f"Using amount → `{amount_col}`"
        if category_col:
            mapping_note += f", category → `{category_col}`"
        if type_col:
            mapping_note += f", type → `{type_col}`"
    elif income_col and expense_col:
        for idx, row in work.iterrows():
            cat = str(row.get(category_col, "General")) if category_col else "General"
            inc = _parse_amount(pd.Series([row[income_col]])).iloc[0] or 0
            exp = _parse_amount(pd.Series([row[expense_col]])).iloc[0] or 0
            dt = _row_date(work, date_col, idx)
            if inc:
                records.append(
                    {"category": cat, "signed_amount": abs(inc), "transaction_date": dt}
                )
            if exp:
                records.append(
                    {"category": cat, "signed_amount": -abs(exp), "transaction_date": dt}
                )
        mapping_note = f"Using income → `{income_col}`, expenses → `{expense_col}`"
    else:
        raise ValueError(
            "Could not read this sheet. Include columns like Amount + Category + Type, "
            "or separate Income and Expense columns."
        )

    ledger = pd.DataFrame(records)
    if ledger.empty:
        raise ValueError("No usable rows found after parsing the spreadsheet.")

    income, expenses, net = compute_revenue_and_expenses(ledger)

    income_by = (
        ledger.loc[ledger["signed_amount"] > 0]
        .groupby("category")["signed_amount"]
        .sum()
        .sort_values(ascending=False)
    )
    trends, trend_granularity = _period_trends(ledger)
    expense_by = _expenses_for_latest_period(
        ledger, trends, granularity=trend_granularity
    )

    months: int | None = None
    monthly_burn: float | None = None
    if date_col and date_col in work.columns:
        dates = pd.to_datetime(work[date_col], errors="coerce")
        valid = dates.dropna()
        if not valid.empty:
            months = max(
                1,
                (valid.max().to_period("M") - valid.min().to_period("M")).n + 1,
            )
            if expenses > 0:
                monthly_burn = expenses / months

    runway: float | None = None
    if cash_balance is not None and monthly_burn and monthly_burn > 0:
        runway = cash_balance / monthly_burn

    summary = FinancialSummary(
        total_income=float(income),
        total_expenses=float(expenses),
        net=float(net),
        expense_by_category=expense_by,
        income_by_category=income_by,
        months_of_data=months,
        monthly_burn=monthly_burn,
        cash_on_hand=cash_balance,
        runway_months=runway,
    )

    period_label, h_rev, h_exp, h_net, rev_mom, exp_mom = _headline_from_trends(
        trends, float(income), float(expenses), granularity=trend_granularity
    )

    advice = _build_advice(summary)
    return AnalysisResult(
        df=work,
        summary=summary,
        advice=advice,
        mapping_note=mapping_note,
        ledger=ledger,
        monthly_trends=trends,
        trend_granularity=trend_granularity,
        period_label=period_label,
        revenue_mom_pct=rev_mom,
        expense_mom_pct=exp_mom,
        headline_revenue=h_rev,
        headline_expenses=h_exp,
        headline_net=h_net,
    )


def _build_advice(summary: FinancialSummary) -> list[AdviceItem]:
    items: list[AdviceItem] = []
    income, expenses, net = (
        summary.total_income,
        summary.total_expenses,
        summary.net,
    )

    if income == 0 and expenses == 0:
        items.append(
            AdviceItem(
                "watch",
                "No activity detected",
                "Totals came out to zero. Check that amounts are numbers and columns are mapped correctly.",
                "Open column mapping in the sidebar and confirm Amount / Category / Type.",
            )
        )
        return items

    if net < 0:
        gap = abs(net)
        items.append(
            AdviceItem(
                "action",
                "Operating deficit",
                f"Expenses exceed income by ${gap:,.0f} for this period.",
                "Pause non-essential spending, revisit the largest expense categories, and model a 90-day cash plan.",
            )
        )
    elif net > 0 and expenses > 0:
        margin = net / income if income else 0
        items.append(
            AdviceItem(
                "info",
                "Positive net position",
                f"Surplus of ${net:,.0f} ({margin:.0%} of income).",
                "Allocate surplus to reserves, restricted programs, or planned one-time investments.",
            )
        )

    if not summary.expense_by_category.empty and expenses > 0:
        top_cat = summary.expense_by_category.index[0]
        top_share = summary.expense_by_category.iloc[0] / expenses
        if top_share >= 0.4:
            items.append(
                AdviceItem(
                    "watch",
                    "Expense concentration",
                    f"“{top_cat}” is {top_share:.0%} of total expenses.",
                    "Get a second quote or renegotiate contracts; diversify vendors where possible.",
                )
            )

    if summary.runway_months is not None:
        if summary.runway_months < 3:
            items.append(
                AdviceItem(
                    "action",
                    "Low cash runway",
                    f"Estimated runway: {summary.runway_months:.1f} months at current burn.",
                    "Prioritize receivables, line up bridge funding or grants, and cut discretionary costs.",
                )
            )
        elif summary.runway_months < 6:
            items.append(
                AdviceItem(
                    "watch",
                    "Moderate runway",
                    f"Estimated runway: {summary.runway_months:.1f} months.",
                    "Build toward 6+ months of operating reserves if your board policy allows.",
                )
            )
        else:
            items.append(
                AdviceItem(
                    "info",
                    "Healthy runway",
                    f"Estimated runway: {summary.runway_months:.1f} months.",
                    "Document reserve policy so the board knows when to draw vs. replenish.",
                )
            )
    elif summary.monthly_burn and summary.cash_on_hand is None:
        items.append(
            AdviceItem(
                "info",
                "Add cash balance for runway",
                f"Average monthly spend is about ${summary.monthly_burn:,.0f}.",
                "Enter cash on hand in the sidebar to see months of runway.",
            )
        )

    if income > 0:
        largest_income = summary.income_by_category.head(1)
        if not largest_income.empty:
            name = largest_income.index[0]
            share = largest_income.iloc[0] / income
            if share >= 0.5:
                items.append(
                    AdviceItem(
                        "watch",
                        "Revenue concentration",
                        f"“{name}” provides {share:.0%} of income.",
                        "Diversify funding (events, grants, recurring donors) to reduce single-source risk.",
                    )
                )

    if not items:
        items.append(
            AdviceItem(
                "info",
                "Stable snapshot",
                "No major flags from rule-based checks on this upload.",
                "Re-upload monthly and compare trends; consider formal budgeting with your board.",
            )
        )

    return items


LedgerCorrection = dict[str, str]


def _category_matches(category: str, rule: LedgerCorrection) -> bool:
    needle = str(rule.get("category_match") or "").strip()
    if not needle:
        return False
    hay = str(category).casefold()
    mode = str(rule.get("match") or "contains").casefold()
    if mode == "equals":
        return hay == needle.casefold()
    return needle.casefold() in hay


def ledger_category_profiles(ledger: pd.DataFrame) -> list[dict[str, float | str]]:
    if ledger.empty or "category" not in ledger.columns:
        return []
    profiles: list[dict[str, float | str]] = []
    for cat, group in ledger.groupby("category"):
        rev = float(group.loc[group["signed_amount"] > 0, "signed_amount"].sum())
        exp = float(group.loc[group["signed_amount"] < 0, "signed_amount"].abs().sum())
        profiles.append({"category": str(cat), "revenue": rev, "expenses": exp})
    return profiles


def _text_mentions_category(note: str, category: str) -> bool:
    text = note.casefold()
    cat = category.casefold()
    if cat in text:
        return True
    for token in cat.split():
        if len(token) < 4:
            continue
        stem = token.rstrip("s")
        if stem in text or f"{stem}s" in text:
            return True
    return False


def _note_implies_expense_not_revenue(note: str) -> bool:
    low = note.casefold()
    if "not revenue" in low or "not income" in low:
        return any(w in low for w in ("expense", "cost", "spend", "operating"))
    return any(
        phrase in low
        for phrase in (
            "is an expense",
            "is a expense",
            "are expenses",
            "are an expense",
            "operating expense",
            "rather than revenue",
            "instead of revenue",
            "not a revenue",
            "not a source of revenue",
        )
    )


def _note_implies_revenue_not_expense(note: str) -> bool:
    low = note.casefold()
    if "not expense" in low or "not an expense" in low:
        return any(w in low for w in ("revenue", "income", "donation", "grant"))
    return any(
        phrase in low
        for phrase in (
            "is revenue",
            "is income",
            "classified as revenue",
            "source of revenue",
            "rather than expense",
            "rather than an expense",
            "instead of expense",
            "instead of an expense",
            "not a expense",
            "not an expense",
        )
    )


def _normalize_category_label(needle: str, categories: list[str]) -> str:
    needle = needle.strip()
    if not needle or not categories:
        return needle
    for cat in categories:
        if cat.casefold() == needle.casefold():
            return cat
    close = get_close_matches(needle, categories, n=1, cutoff=0.72)
    if close:
        return close[0]
    for cat in categories:
        if needle.casefold() in cat.casefold() or cat.casefold() in needle.casefold():
            return cat
    return needle


def supplement_corrections_from_clarifications(
    ledger: pd.DataFrame, clarifications: list[str]
) -> list[LedgerCorrection]:
    if ledger.empty or not clarifications:
        return []
    categories = sorted({str(c) for c in ledger["category"].unique()})
    rules: list[LedgerCorrection] = []
    for note in clarifications:
        for cat in categories:
            if not _text_mentions_category(note, cat):
                continue
            slice_df = ledger.loc[ledger["category"] == cat]
            has_rev = bool((slice_df["signed_amount"] > 0).any())
            has_exp = bool((slice_df["signed_amount"] < 0).any())
            if _note_implies_expense_not_revenue(note) and has_rev:
                rules.append(
                    {
                        "action": "treat_as_expense",
                        "category_match": cat,
                        "match": "equals",
                    }
                )
            elif _note_implies_revenue_not_expense(note) and has_exp:
                rules.append(
                    {
                        "action": "treat_as_revenue",
                        "category_match": cat,
                        "match": "equals",
                    }
                )
    return rules


def normalize_correction_rules(
    ledger: pd.DataFrame, corrections: list[LedgerCorrection]
) -> list[LedgerCorrection]:
    if not corrections or ledger.empty:
        return corrections
    categories = sorted({str(c) for c in ledger["category"].unique()})
    out: list[LedgerCorrection] = []
    seen: set[tuple[str, str, str]] = set()
    for rule in corrections:
        action = str(rule.get("action") or "").strip()
        match = str(rule.get("match") or "contains").strip() or "contains"
        cat = _normalize_category_label(str(rule.get("category_match") or ""), categories)
        if not action or not cat:
            continue
        key = (action.casefold(), cat.casefold(), match.casefold())
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {"action": action, "category_match": cat, "match": match}
        )
    return out


def merge_correction_rules(
    ledger: pd.DataFrame,
    clarifications: list[str],
    ai_rules: list[LedgerCorrection],
) -> list[LedgerCorrection]:
    combined = [
        *normalize_correction_rules(ledger, ai_rules),
        *supplement_corrections_from_clarifications(ledger, clarifications),
    ]
    deduped: list[LedgerCorrection] = []
    seen: set[tuple[str, str, str]] = set()
    for rule in combined:
        action = str(rule.get("action") or "").strip()
        cat = str(rule.get("category_match") or "").strip()
        match = str(rule.get("match") or "equals").strip() or "equals"
        key = (action.casefold(), cat.casefold(), match.casefold())
        if key in seen:
            continue
        seen.add(key)
        deduped.append({"action": action, "category_match": cat, "match": match})
    return deduped


def effective_correction_rules(
    ledger: pd.DataFrame, corrections: list[LedgerCorrection]
) -> list[LedgerCorrection]:
    """Keep only rules that change at least one ledger row."""
    if ledger.empty or not corrections:
        return []
    effective: list[LedgerCorrection] = []
    for rule in corrections:
        before = apply_ledger_corrections(ledger, [rule])
        if not before["signed_amount"].equals(ledger["signed_amount"]):
            effective.append(rule)
    return effective


def correction_apply_stats(
    ledger: pd.DataFrame, corrections: list[LedgerCorrection]
) -> dict[str, float | int]:
    if ledger.empty or not corrections:
        return {"rows_changed": 0, "revenue_delta": 0.0, "expense_delta": 0.0}
    adjusted = apply_ledger_corrections(ledger, corrections)
    rev_before, exp_before, _ = compute_revenue_and_expenses(ledger)
    rev_after, exp_after, _ = compute_revenue_and_expenses(adjusted)
    changed = int((adjusted["signed_amount"] != ledger["signed_amount"]).sum())
    return {
        "rows_changed": changed,
        "revenue_delta": float(rev_after - rev_before),
        "expense_delta": float(exp_after - exp_before),
    }


def apply_ledger_corrections(
    ledger: pd.DataFrame, corrections: list[LedgerCorrection]
) -> pd.DataFrame:
    """Apply user/AI rules to reclassify or drop ledger rows."""
    if ledger.empty or not corrections:
        return ledger.copy()
    out = ledger.copy()
    for rule in corrections:
        action = str(rule.get("action") or "").strip().casefold()
        if not action:
            continue
        needle = str(rule.get("category_match") or "").strip()
        mode = str(rule.get("match") or "contains").casefold()
        if (
            mode != "equals"
            and needle.casefold() in {"general", "uncategorized", "total"}
        ):
            continue
        mask = out["category"].apply(lambda c: _category_matches(c, rule))
        if action == "exclude":
            out = out.loc[~mask].copy()
            continue
        if action == "treat_as_revenue":
            out.loc[mask, "signed_amount"] = out.loc[mask, "signed_amount"].abs()
        elif action == "treat_as_expense":
            out.loc[mask, "signed_amount"] = -out.loc[mask, "signed_amount"].abs()
        elif action == "flip_sign":
            out.loc[mask, "signed_amount"] = -out.loc[mask, "signed_amount"]
    return out


def refresh_analysis_from_ledger(
    result: AnalysisResult, ledger: pd.DataFrame
) -> AnalysisResult:
    """Recompute summary, trends, and headlines from an adjusted ledger."""
    income, expenses, net = compute_revenue_and_expenses(ledger)
    income_by = (
        ledger.loc[ledger["signed_amount"] > 0]
        .groupby("category")["signed_amount"]
        .sum()
        .sort_values(ascending=False)
    )
    trends, trend_granularity = _period_trends(ledger)
    expense_by = _expenses_for_latest_period(
        ledger, trends, granularity=trend_granularity
    )

    months: int | None = result.summary.months_of_data
    monthly_burn: float | None = result.summary.monthly_burn
    if "transaction_date" in ledger.columns:
        valid = pd.to_datetime(ledger["transaction_date"], errors="coerce").dropna()
        if not valid.empty:
            months = max(
                1,
                (valid.max().to_period("M") - valid.min().to_period("M")).n + 1,
            )
            if expenses > 0:
                monthly_burn = expenses / months

    summary = FinancialSummary(
        total_income=float(income),
        total_expenses=float(expenses),
        net=float(net),
        expense_by_category=expense_by,
        income_by_category=income_by,
        months_of_data=months,
        monthly_burn=monthly_burn,
        cash_on_hand=result.summary.cash_on_hand,
        runway_months=result.summary.runway_months,
    )
    period_label, h_rev, h_exp, h_net, rev_mom, exp_mom = _headline_from_trends(
        trends, float(income), float(expenses), granularity=trend_granularity
    )
    advice = _build_advice(summary)
    return AnalysisResult(
        df=result.df,
        summary=summary,
        advice=advice,
        mapping_note=result.mapping_note,
        ledger=ledger,
        monthly_trends=trends,
        trend_granularity=trend_granularity,
        period_label=period_label,
        revenue_mom_pct=rev_mom,
        expense_mom_pct=exp_mom,
        headline_revenue=h_rev,
        headline_expenses=h_exp,
        headline_net=h_net,
    )
