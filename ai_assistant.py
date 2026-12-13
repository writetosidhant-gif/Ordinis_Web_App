"""Gemini-powered insights and chat grounded in uploaded financial data."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

from financial_analysis import AnalysisResult, format_pct_change, ledger_category_profiles

_ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(_ENV_PATH)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
_FALLBACK_MODEL = "gemini-3.5-flash-lite"
CHAT_MAX_OUTPUT_TOKENS = int(os.getenv("GEMINI_MAX_TOKENS", "8192"))


def gemini_model() -> str:
    load_dotenv(_ENV_PATH, override=True)
    model = os.getenv("GEMINI_MODEL", _FALLBACK_MODEL).strip()
    return model or _FALLBACK_MODEL

_API_KEY_ENV_NAMES = ("GEMINI_API_KEY", "GOOGLE_API_KEY")
_API_KEY_ALIASES = frozenset({"gemini_api_key", "google_api_key"})


@dataclass
class AIClient:
    api_key: str
    model: str = _FALLBACK_MODEL


@dataclass
class AIInsight:
    tag: str
    title: str
    body: str
    kpi: str
    kpi_label: str


class GeminiError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def _key_from_env(name: str) -> str:
    return os.getenv(name, "").strip()


def _read_env_file() -> dict[str, str]:
    if not _ENV_PATH.is_file():
        return {}
    out: dict[str, str] = {}
    for raw_line in _ENV_PATH.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if line.lower().startswith("export "):
            line = line[7:].strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        out[key.strip()] = value.strip().strip('"').strip("'")
    return out


def gemini_api_key() -> str:
    load_dotenv(_ENV_PATH, override=True)
    for name in _API_KEY_ENV_NAMES:
        key = _key_from_env(name)
        if key:
            return key
    file_vals = _read_env_file()
    for key, value in file_vals.items():
        if not value.strip():
            continue
        upper = key.upper()
        if upper in _API_KEY_ENV_NAMES or key.lower() in _API_KEY_ALIASES:
            return value.strip()
    for key, value in os.environ.items():
        if key.lower() in _API_KEY_ALIASES and value.strip():
            return value.strip()
    try:
        import streamlit as st

        for name in _API_KEY_ENV_NAMES:
            if name in st.secrets:
                key = str(st.secrets[name]).strip()
                if key:
                    return key
    except Exception:
        pass
    return ""


def get_ai_client() -> AIClient | None:
    api_key = gemini_api_key()
    if not api_key:
        return None
    return AIClient(api_key=api_key, model=gemini_model())


get_gemini_client = get_ai_client


def ai_env_diagnostics() -> dict[str, object]:
    file_vals = _read_env_file()
    key = gemini_api_key()
    raw_lines = (
        _ENV_PATH.read_text(encoding="utf-8-sig").splitlines() if _ENV_PATH.is_file() else []
    )
    non_empty_lines = sum(1 for ln in raw_lines if ln.strip() and not ln.strip().startswith("#"))
    return {
        "env_path": str(_ENV_PATH),
        "env_file_exists": _ENV_PATH.is_file(),
        "non_empty_lines": non_empty_lines,
        "variable_names_in_file": list(file_vals.keys()),
        "api_key_detected": bool(key),
        "api_key_length": len(key),
        "model": gemini_model(),
        "gemini_detected": bool(key),
        "gemini_key_length": len(key),
    }


gemini_env_diagnostics = ai_env_diagnostics


def ai_setup_hint() -> str:
    if gemini_api_key():
        return ""
    file_keys = {k.upper() for k in _read_env_file()}
    if "OPENROUTER_API_KEY" in file_keys:
        return (
            "This app uses Google AI Studio (Gemini), not OpenRouter. In .env replace "
            "OPENROUTER_API_KEY with GEMINI_API_KEY=your_key from aistudio.google.com, "
            "save, then restart Streamlit."
        )
    return (
        "Add GEMINI_API_KEY=your_key to .env (from Google AI Studio), save, then restart Streamlit."
    )


gemini_setup_hint = ai_setup_hint


def ai_error_message(exc: Exception) -> str:
    if isinstance(exc, GeminiError):
        text = str(exc).lower()
        if (
            exc.status_code in (401, 403)
            or "api key" in text
            or "permission" in text
            or "unauth" in text
        ):
            return "Invalid Gemini API key. Set GEMINI_API_KEY in your .env file."
        if exc.status_code == 429 or "quota" in text or "rate" in text or "resource_exhausted" in text:
            return (
                "Gemini rate or quota limit reached. Wait a minute or check your "
                "Google AI Studio usage limits."
            )
        if exc.status_code == 404 or "not found" in text:
            return (
                f"Model unavailable. Set GEMINI_MODEL in .env (current: {gemini_model()})."
            )
        return str(exc)
    if isinstance(exc, json.JSONDecodeError):
        return "The model returned an unreadable response. Try again."
    if isinstance(exc, requests.RequestException):
        return f"Could not reach Gemini: {exc}"
    return f"AI request failed: {exc}"


gemini_error_message = ai_error_message


def insights_from_advice(result: AnalysisResult) -> list[AIInsight]:
    """Offline fallback when the API is unavailable."""
    tag_map = {"action": "RISK", "watch": "COST SPIKE", "info": "OPPORTUNITY"}
    s = result.summary
    margin = (s.net / s.total_income * 100) if s.total_income else 0
    default_kpis = [
        (f"${result.headline_revenue:,.0f}", "revenue"),
        (f"${result.headline_expenses:,.0f}", "expenses"),
        (f"{margin:.0f}%", "margin"),
        (f"${s.net:,.0f}", "net"),
    ]
    out: list[AIInsight] = []
    for i, item in enumerate(result.advice[:4]):
        kpi, kpi_label = default_kpis[i] if i < len(default_kpis) else ("—", "")
        out.append(
            AIInsight(
                tag=tag_map.get(item.level, "INSIGHT"),
                title=item.title,
                body=f"{item.detail} {item.action}",
                kpi=kpi,
                kpi_label=kpi_label,
            )
        )
    if not out:
        out.append(
            AIInsight(
                tag="INSIGHT",
                title="Upload processed",
                body="Your spreadsheet was summarized successfully.",
                kpi=f"${s.net:,.0f}",
                kpi_label="net",
            )
        )
    return out


def build_financial_context(
    result: AnalysisResult,
    org_name: str = "",
    clarifications: list[str] | None = None,
) -> str:
    s = result.summary
    org = org_name or "the organization"
    gran = getattr(result, "trend_granularity", "month") or "month"
    ledger = getattr(result, "ledger", None)

    category_lines = "  (none)"
    if ledger is not None and not getattr(ledger, "empty", True):
        profiles = ledger_category_profiles(ledger)
        if profiles:
            category_lines = "\n".join(
                f"  - {p['category']}: revenue ${float(p['revenue']):,.0f}, "
                f"expenses ${float(p['expenses']):,.0f}"
                for p in profiles
            )

    expense_lines = "\n".join(
        f"  - {cat}: ${amt:,.0f}"
        for cat, amt in s.expense_by_category.head(8).items()
    ) or "  (none)"
    income_lines = "\n".join(
        f"  - {cat}: ${amt:,.0f}"
        for cat, amt in s.income_by_category.head(8).items()
    ) or "  (none)"
    trend_lines = ""
    if not result.monthly_trends.empty:
        for _, row in result.monthly_trends.iterrows():
            period = str(row["period"])[:10]
            trend_lines += (
                f"  - {period}: revenue ${row['revenue']:,.0f}, "
                f"expenses ${row['expenses']:,.0f}\n"
            )

    rev_mom = (
        format_pct_change(result.revenue_mom_pct)
        if result.revenue_mom_pct is not None
        else "n/a"
    )
    exp_mom = (
        format_pct_change(result.expense_mom_pct)
        if result.expense_mom_pct is not None
        else "n/a"
    )

    base = f"""
Organization: {org}
Chart granularity: {gran} (each trend row is one {gran})
Latest {gran} bucket in file: {result.period_label}

Headline totals for that latest {gran} bucket only:
  Revenue: ${result.headline_revenue:,.0f} ({rev_mom})
  Expenses: ${result.headline_expenses:,.0f} ({exp_mom})
  Net: ${result.headline_net:,.0f}

All dates in file (after any dashboard corrections):
  Total revenue: ${s.total_income:,.0f}
  Total expenses: ${s.total_expenses:,.0f}
  Net: ${s.net:,.0f}

Categories in upload (all dates — use this list when the user names a category):
{category_lines}

Revenue in latest {gran} bucket only ({result.period_label}):
{income_lines}

Expenses in latest {gran} bucket only ({result.period_label}):
{expense_lines}

Trend by {gran}:
{trend_lines or '  (no dates — single period or missing date column)'}
""".strip()

    notes = [n.strip() for n in (clarifications or []) if n.strip()]
    if notes:
        bullets = "\n".join(f"  - {n}" for n in notes)
        base += (
            "\n\nUser clarifications (authoritative — dashboard KPIs already reflect these):\n"
            f"{bullets}"
        )
    return base


def _system_prompt() -> str:
    return (
        "You advise small nonprofits and community organizations on finances. "
        "Use ONLY the numbers and categories in the user's data context. "
        "The section 'Categories in upload (all dates)' lists every category label in the "
        "spreadsheet with revenue and expense totals — prefer it when the user asks about "
        "a category by name. Do not claim a category is missing if it appears there. "
        "Headline and 'latest bucket' sections are only one day/month; they omit categories "
        "that occurred on other dates. "
        "When user clarifications are present, they override default assumptions and the "
        "dashboard is already updated to match. "
        "If data is missing, say so briefly. "
        "Be practical, concise, and non-alarmist. "
        "Always finish your answer: complete every sentence and bullet, never stop mid-thought. "
        "This is not tax, legal, or investment advice."
    )


def _parse_json_object(raw: str) -> dict:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def _gemini_contents(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """Split chat messages into a Gemini system instruction and user/model turns."""
    system_chunks: list[str] = []
    contents: list[dict[str, Any]] = []
    for msg in messages:
        role = msg.get("role")
        text = str(msg.get("content") or "").strip()
        if not text:
            continue
        if role == "system":
            system_chunks.append(text)
            continue
        gemini_role = "model" if role in ("assistant", "model") else "user"
        if contents and contents[-1]["role"] == gemini_role:
            contents[-1]["parts"][0]["text"] += "\n\n" + text
        else:
            contents.append({"role": gemini_role, "parts": [{"text": text}]})
    while contents and contents[0]["role"] == "model":
        contents.pop(0)
    return "\n\n".join(system_chunks), contents


def _text_from_gemini_response(body: dict[str, Any]) -> str:
    candidates = body.get("candidates") or []
    if not candidates:
        feedback = body.get("promptFeedback") if isinstance(body, dict) else None
        reason = feedback.get("blockReason") if isinstance(feedback, dict) else None
        if reason:
            raise GeminiError(f"Gemini blocked the request ({reason}).")
        raise GeminiError("Gemini returned no candidates.")
    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    visible: list[str] = []
    thoughts: list[str] = []
    for part in parts:
        if not isinstance(part, dict):
            continue
        chunk = str(part.get("text") or "").strip()
        if not chunk:
            continue
        if part.get("thought"):
            thoughts.append(chunk)
        else:
            visible.append(chunk)
    text = "\n".join(visible).strip() or "\n".join(thoughts).strip()
    if text:
        return text
    finish = candidates[0].get("finishReason")
    raise GeminiError(f"Gemini returned an empty response ({finish or 'no text'}).")


def gemini_chat_completion(
    messages: list[dict[str, Any]],
    *,
    api_key: str,
    model: str | None = None,
    max_tokens: int = CHAT_MAX_OUTPUT_TOKENS,
    json_mode: bool = False,
) -> dict[str, Any]:
    model_id = (model or gemini_model()).strip()
    system_instruction, contents = _gemini_contents(messages)
    if not contents:
        raise GeminiError("No user message to send to Gemini.")
    generation_config: dict[str, Any] = {"maxOutputTokens": max_tokens}
    if json_mode:
        generation_config["responseMimeType"] = "application/json"
    payload: dict[str, Any] = {
        "contents": contents,
        "generationConfig": generation_config,
    }
    if system_instruction:
        payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}

    response = requests.post(
        f"{GEMINI_API_BASE}/{model_id}:generateContent",
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        data=json.dumps(payload),
        timeout=120,
    )
    try:
        body = response.json()
    except json.JSONDecodeError as exc:
        raise GeminiError(
            f"Gemini returned non-JSON (HTTP {response.status_code}).",
            status_code=response.status_code,
        ) from exc

    if not response.ok:
        err = body.get("error") if isinstance(body, dict) else None
        if isinstance(err, dict):
            msg = str(err.get("message") or err)
        else:
            msg = str(err or body)
        raise GeminiError(msg, status_code=response.status_code)

    if not isinstance(body, dict):
        raise GeminiError("Gemini returned an invalid response.")
    return {"content": _text_from_gemini_response(body)}


def _ui_messages_for_api(ui_messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert stored chat history into user/assistant turns."""
    trimmed = list(ui_messages)
    while trimmed and trimmed[0].get("role") == "assistant":
        trimmed.pop(0)
    api_messages: list[dict[str, Any]] = []
    for msg in trimmed:
        role = msg.get("role")
        if role not in ("user", "assistant"):
            continue
        api_messages.append({"role": role, "content": msg.get("content") or ""})
    return api_messages


def generate_ai_insights(
    client: AIClient, context: str, *, model: str | None = None
) -> list[AIInsight]:
    model_id = model or client.model
    prompt = (
        f"{context}\n\n"
        'Return JSON with key "insights" containing exactly 4 objects. '
        "Each object: tag (one of COST SPIKE, EFFICIENCY, OPPORTUNITY, RISK), "
        "title (short headline), body (2-3 sentences), "
        'kpi (one striking number like +18%, $1,240, or 46%), '
        'kpi_label (3 words max, e.g. "vs last month"). '
        "Return only valid JSON, no markdown fences."
    )
    messages = [
        {"role": "system", "content": _system_prompt()},
        {"role": "user", "content": prompt},
    ]
    message = gemini_chat_completion(
        messages,
        api_key=client.api_key,
        model=model_id,
        max_tokens=4096,
        json_mode=True,
    )
    raw = str(message.get("content") or "{}")
    data = _parse_json_object(raw)
    items = data.get("insights") or []
    out: list[AIInsight] = []
    for item in items[:4]:
        out.append(
            AIInsight(
                tag=str(item.get("tag", "INSIGHT")).upper()[:32],
                title=str(item.get("title", "Insight")),
                body=str(item.get("body", "")),
                kpi=str(item.get("kpi", "—")),
                kpi_label=str(item.get("kpi_label", "")),
            )
        )
    if not out:
        raise ValueError("Model returned no insights")
    return out


def chat_with_financial_context(
    client: AIClient,
    context: str,
    messages: list[dict[str, Any]],
    *,
    model: str | None = None,
) -> dict[str, Any]:
    """Call the configured Gemini model; returns assistant message fields for storage."""
    model_id = model or client.model
    api_messages = [
        {
            "role": "system",
            "content": _system_prompt() + "\n\nFinancial data context:\n" + context,
        },
        *_ui_messages_for_api(messages),
    ]
    if len(api_messages) <= 1:
        return {
            "role": "assistant",
            "content": "Ask a question about your revenue, expenses, or trends.",
        }

    message = gemini_chat_completion(
        api_messages,
        api_key=client.api_key,
        model=model_id,
        max_tokens=CHAT_MAX_OUTPUT_TOKENS,
    )
    content = str(message.get("content") or "").strip()
    if not content:
        content = "I couldn't generate a reply. Try rephrasing your question."
    return {"role": "assistant", "content": content}


def is_data_correction_message(user_message: str) -> bool:
    """True when the user is reclassifying or correcting uploaded data (not a general question)."""
    low = user_message.casefold()
    patterns = (
        "not an expense",
        "not a expense",
        "not revenue",
        "not income",
        "is revenue",
        "is expense",
        "is an expense",
        "is a expense",
        "is income",
        "classified as",
        "reclassif",
        "miscategor",
        "misclass",
        "wrong category",
        "should be revenue",
        "should be expense",
        "should be classified",
        "rather than an expense",
        "rather than expense",
        "rather than revenue",
        "instead of an expense",
        "instead of expense",
        "instead of revenue",
        "correct the data",
        "data correction",
        "treat as revenue",
        "treat as expense",
    )
    return any(p in low for p in patterns)


def heuristic_data_clarification_from_user_message(user_message: str) -> str | None:
    """Build a dashboard note from the user's words when the model JSON step fails."""
    if not is_data_correction_message(user_message):
        return None
    text = user_message.strip()
    if not text:
        return None
    if len(text) > 240:
        text = text[:237].rstrip() + "..."
    return f"The user clarifies that {text[0].lower()}{text[1:]}" if text else None


def try_extract_data_clarification(
    client: AIClient,
    *,
    user_message: str,
    assistant_reply: str,
) -> str | None:
    """If the user corrected how uploads should be read, return a dashboard note."""
    prompt = (
        "Decide if the USER message corrects or clarifies how spreadsheet financial "
        "data should be interpreted (reclassify, exclude rows/periods, fix categories, "
        "one-time vs recurring, etc.). Reply with JSON only:\n"
        '{"is_clarification": true, "note": "one concise third-person bullet"}\n'
        'or {"is_clarification": false, "note": ""}'
    )
    message = gemini_chat_completion(
        [
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": (
                    f"User message:\n{user_message}\n\nAssistant reply:\n{assistant_reply}"
                ),
            },
        ],
        api_key=client.api_key,
        model=client.model,
        max_tokens=400,
        json_mode=True,
    )
    raw = str(message.get("content") or "{}")
    try:
        data = _parse_json_object(raw)
    except json.JSONDecodeError:
        return None
    if not data.get("is_clarification"):
        return None
    note = str(data.get("note") or "").strip()
    return note or None


def generate_ledger_corrections(
    client: AIClient,
    *,
    categories: list[str],
    clarifications: list[str],
) -> list[dict[str, str]]:
    """Turn chat clarifications into ledger row rules (reclassify / exclude)."""
    if not clarifications:
        return []
    cat_lines = "\n".join(f"  - {c}" for c in categories[:100]) or "  (none)"
    bullets = "\n".join(f"- {n}" for n in clarifications)
    prompt = (
        "Convert user clarifications into spreadsheet ledger correction rules.\n"
        "Each ledger row has: category (text), signed_amount (positive=revenue, negative=expense).\n"
        "Output JSON only:\n"
        '{"corrections": [{"action": "treat_as_revenue"|"treat_as_expense"|"flip_sign"|"exclude", '
        '"category_match": "exact category name from the list", "match": "equals"}]}\n'
        "Use treat_as_expense ONLY for categories that currently have positive (revenue) amounts "
        "but the user says are expenses.\n"
        "Use treat_as_revenue ONLY for categories that currently have negative (expense) amounts "
        "but the user says are revenue/income.\n"
        "Do not emit rules for categories already classified the way the user wants.\n"
        "If no actionable rule, return {\"corrections\": []}."
    )
    message = gemini_chat_completion(
        [
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": (
                    f"Categories in ledger (with current totals):\n{cat_lines}\n\n"
                    f"User clarifications:\n{bullets}"
                ),
            },
        ],
        api_key=client.api_key,
        model=client.model,
        max_tokens=900,
        json_mode=True,
    )
    raw = str(message.get("content") or "{}")
    try:
        data = _parse_json_object(raw)
    except json.JSONDecodeError:
        return []
    rows = data.get("corrections")
    if not isinstance(rows, list):
        return []
    out: list[dict[str, str]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        action = str(row.get("action") or "").strip()
        category_match = str(row.get("category_match") or "").strip()
        if not action or not category_match:
            continue
        match = str(row.get("match") or "contains").strip() or "contains"
        out.append(
            {
                "action": action,
                "category_match": category_match,
                "match": match,
            }
        )
    return out


def heuristic_ledger_corrections(clarifications: list[str]) -> list[dict[str, str]]:
    """Offline fallback when Gemini is unavailable."""
    import re

    out: list[dict[str, str]] = []
    for note in clarifications:
        low = note.casefold()
        revenue_fix = any(
            w in low
            for w in (
                "revenue",
                "income",
                "donation",
                "grant",
                "not an expense",
                "misclassified as expense",
                "classified as expense",
            )
        )
        expense_fix = any(
            w in low
            for w in (
                "not revenue",
                "misclassified as revenue",
                "classified as revenue",
                "actually an expense",
            )
        )
        if not revenue_fix and not expense_fix:
            continue
        action = "treat_as_revenue" if revenue_fix and not expense_fix else "treat_as_expense"
        if revenue_fix and expense_fix:
            action = "flip_sign"
        quoted = re.findall(r'"([^"]+)"', note) + re.findall(r"'([^']+)'", note)
        candidates = quoted or re.findall(
            r"(?:category|account|program|source)\s+([\w\s\-&/]+)",
            note,
            flags=re.IGNORECASE,
        )
        for phrase in candidates:
            phrase = phrase.strip(" .,")
            if len(phrase) < 2:
                continue
            out.append(
                {
                    "action": action,
                    "category_match": phrase,
                    "match": "contains",
                }
            )
    return out


def generate_overview_adjustment(
    client: AIClient,
    context: str,
    clarifications: list[str],
) -> str:
    if not clarifications:
        return ""
    bullets = "\n".join(f"- {n}" for n in clarifications)
    message = gemini_chat_completion(
        [
            {"role": "system", "content": _system_prompt()},
            {
                "role": "user",
                "content": (
                    f"{context}\n\n"
                    f"User clarifications from chat:\n{bullets}\n\n"
                    "Write 2–4 sentences for the Financial Overview dashboard explaining "
                    "how headline metrics and trends should be interpreted given these "
                    "clarifications. Do not invent dollar amounts unless implied by the "
                    "clarifications or data."
                ),
            },
        ],
        api_key=client.api_key,
        model=client.model,
        max_tokens=600,
    )
    return str(message.get("content") or "").strip()
