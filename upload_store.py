"""Persist uploaded spreadsheets on disk and combine them for analysis."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from financial_analysis import read_spreadsheet_bytes

DATA_DIR = Path(__file__).resolve().parent / ".ledgerai_data"
INDEX_PATH = DATA_DIR / "index.json"
CONFIG_PATH = DATA_DIR / "config.json"
VOLUNTEERS_PATH = DATA_DIR / "volunteers.json"
CHATS_PATH = DATA_DIR / "chat_threads.json"
MAX_CHAT_THREADS = 24


def _ensure_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def _load_config() -> dict[str, Any]:
    _ensure_dir()
    if not CONFIG_PATH.exists():
        return {}
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def _save_config(cfg: dict[str, Any]) -> None:
    _ensure_dir()
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def load_index() -> list[dict[str, Any]]:
    _ensure_dir()
    if not INDEX_PATH.exists():
        return []
    try:
        data = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else []


def _save_index(records: list[dict[str, Any]]) -> None:
    _ensure_dir()
    INDEX_PATH.write_text(json.dumps(records, indent=2), encoding="utf-8")


def load_org_name() -> str:
    return str(_load_config().get("org_name") or "")


def save_org_name(name: str) -> None:
    cfg = _load_config()
    cfg["org_name"] = name.strip()
    _save_config(cfg)


_OVERVIEW_UNITS = frozenset({"Day", "Month", "Year"})


def load_overview_range() -> dict[str, Any] | None:
    raw = _load_config().get("overview_range")
    if not isinstance(raw, dict):
        return None
    if not raw.get("active"):
        return None
    unit = str(raw.get("unit") or "Month")
    if unit not in _OVERVIEW_UNITS:
        unit = "Month"
    try:
        count = int(raw.get("count", 1))
    except (TypeError, ValueError):
        count = 1
    return {"active": True, "unit": unit, "count": max(1, min(count, 999))}


def save_overview_range(*, unit: str, count: int) -> None:
    cfg = _load_config()
    unit_label = unit if unit in _OVERVIEW_UNITS else "Month"
    cfg["overview_range"] = {
        "active": True,
        "unit": unit_label,
        "count": max(1, min(int(count), 999)),
    }
    _save_config(cfg)


def load_clarifications() -> list[str]:
    raw = _load_config().get("financial_clarifications") or []
    if not isinstance(raw, list):
        return []
    return [str(x).strip() for x in raw if str(x).strip()]


def load_ledger_corrections_digest() -> str:
    return str(_load_config().get("ledger_corrections_digest") or "")


def load_ledger_corrections() -> list[dict[str, Any]]:
    raw = _load_config().get("ledger_corrections")
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, dict) and item.get("action") and item.get("category_match"):
            out.append(
                {
                    "action": str(item["action"]),
                    "category_match": str(item["category_match"]),
                    "match": str(item.get("match") or "contains"),
                }
            )
    return out


def save_ledger_corrections(
    corrections: list[dict[str, Any]], *, clarifications_digest: str
) -> None:
    cfg = _load_config()
    cleaned: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for item in corrections:
        if not isinstance(item, dict):
            continue
        action = str(item.get("action") or "").strip()
        category_match = str(item.get("category_match") or "").strip()
        if not action or not category_match:
            continue
        match = str(item.get("match") or "contains").strip() or "contains"
        key = (action.casefold(), category_match.casefold(), match.casefold())
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(
            {"action": action, "category_match": category_match, "match": match}
        )
    cfg["ledger_corrections"] = cleaned
    cfg["ledger_corrections_digest"] = clarifications_digest
    _save_config(cfg)


def clarifications_digest(notes: list[str]) -> str:
    import hashlib

    text = "\n".join(n.strip() for n in notes if n.strip())
    if not text:
        return ""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def save_clarifications(notes: list[str]) -> None:
    cfg = _load_config()
    cleaned = []
    seen: set[str] = set()
    for note in notes:
        text = str(note).strip()
        if not text:
            continue
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(text)
    cfg["financial_clarifications"] = cleaned
    _save_config(cfg)


def get_excluded_ids() -> set[str]:
    raw = _load_config().get("excluded_upload_ids") or []
    return {str(x) for x in raw}


def set_excluded_ids(ids: set[str]) -> None:
    cfg = _load_config()
    all_ids = {str(r["id"]) for r in load_index()}
    cfg["excluded_upload_ids"] = sorted(i for i in ids if i in all_ids)
    _save_config(cfg)


def clear_exclusions() -> None:
    cfg = _load_config()
    cfg["excluded_upload_ids"] = []
    _save_config(cfg)


def is_included(upload_id: str) -> bool:
    return upload_id not in get_excluded_ids()


def active_records() -> list[dict[str, Any]]:
    excluded = get_excluded_ids()
    return [r for r in load_index() if str(r.get("id")) not in excluded]


def add_upload(filename: str, data: bytes) -> dict[str, Any]:
    _ensure_dir()
    upload_id = uuid.uuid4().hex[:12]
    stored_name = f"{upload_id}_{Path(filename).name}"
    path = DATA_DIR / stored_name
    path.write_bytes(data)
    record = {
        "id": upload_id,
        "filename": filename,
        "stored_name": stored_name,
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
        "size": len(data),
    }
    records = load_index()
    records.append(record)
    _save_index(records)
    excluded = get_excluded_ids()
    if upload_id in excluded:
        excluded.discard(upload_id)
        set_excluded_ids(excluded)
    return record


def delete_upload(upload_id: str) -> bool:
    records = load_index()
    kept: list[dict[str, Any]] = []
    removed = False
    for rec in records:
        if rec.get("id") == upload_id:
            path = DATA_DIR / str(rec.get("stored_name", ""))
            if path.is_file():
                path.unlink()
            removed = True
            continue
        kept.append(rec)
    if removed:
        _save_index(kept)
        excluded = get_excluded_ids()
        if upload_id in excluded:
            excluded.discard(upload_id)
            set_excluded_ids(excluded)
    return removed


def context_key() -> str | None:
    records = active_records()
    if not records:
        return None
    parts = [f"{r['id']}:{r.get('size', 0)}" for r in records]
    return "|".join(sorted(parts))


def record_by_id(upload_id: str) -> dict[str, Any] | None:
    for rec in load_index():
        if str(rec.get("id")) == upload_id:
            return rec
    return None


def upload_file_path(rec: dict[str, Any]) -> Path:
    return DATA_DIR / str(rec.get("stored_name", ""))


def load_upload_dataframe(upload_id: str) -> pd.DataFrame | None:
    rec = record_by_id(upload_id)
    if rec is None:
        return None
    path = upload_file_path(rec)
    if not path.is_file():
        return None
    data = path.read_bytes()
    return read_spreadsheet_bytes(data, str(rec["filename"]))


def load_combined_dataframe() -> pd.DataFrame | None:
    records = active_records()
    if not records:
        return None
    frames: list[pd.DataFrame] = []
    for rec in records:
        df = load_upload_dataframe(str(rec["id"]))
        if df is not None:
            frames.append(df)
    if not frames:
        return None
    if len(frames) == 1:
        return frames[0]
    return pd.concat(frames, ignore_index=True)


def format_uploaded_at(iso_ts: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%b %d, %Y %I:%M %p")
    except ValueError:
        return iso_ts


def volunteer_schedule_exists() -> bool:
    _ensure_dir()
    return VOLUNTEERS_PATH.is_file()


def load_volunteer_schedule() -> dict[str, list[dict[str, Any]]]:
    """Load persisted volunteer categories, time slots, and shift sign-ups."""
    _ensure_dir()
    if not VOLUNTEERS_PATH.is_file():
        return {"categories": [], "time_slots": [], "shifts": []}
    try:
        raw = json.loads(VOLUNTEERS_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"categories": [], "time_slots": [], "shifts": []}
    if not isinstance(raw, dict):
        return {"categories": [], "time_slots": [], "shifts": []}

    def _list(key: str) -> list[dict[str, Any]]:
        val = raw.get(key)
        if not isinstance(val, list):
            return []
        return [x for x in val if isinstance(x, dict)]

    return {
        "categories": _list("categories"),
        "time_slots": _list("time_slots"),
        "shifts": _list("shifts"),
    }


def save_volunteer_schedule(
    categories: list[dict[str, Any]],
    time_slots: list[dict[str, Any]],
    shifts: list[dict[str, Any]],
) -> None:
    """Persist volunteer calendar data to disk."""
    _ensure_dir()
    payload = {
        "categories": categories,
        "time_slots": time_slots,
        "shifts": shifts,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    VOLUNTEERS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def chat_threads_exists() -> bool:
    _ensure_dir()
    return CHATS_PATH.is_file()


def load_chat_threads() -> dict[str, Any]:
    """Load saved AI chat conversations."""
    _ensure_dir()
    empty: dict[str, Any] = {"active_thread_id": "", "threads": []}
    if not CHATS_PATH.is_file():
        return empty
    try:
        raw = json.loads(CHATS_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return empty
    if not isinstance(raw, dict):
        return empty
    threads_raw = raw.get("threads")
    threads: list[dict[str, Any]] = []
    if isinstance(threads_raw, list):
        for item in threads_raw:
            if not isinstance(item, dict):
                continue
            tid = str(item.get("id") or "").strip()
            if not tid:
                continue
            msgs = item.get("messages")
            messages: list[dict[str, str]] = []
            if isinstance(msgs, list):
                for msg in msgs:
                    if not isinstance(msg, dict):
                        continue
                    role = str(msg.get("role") or "").strip()
                    if role not in ("user", "assistant"):
                        continue
                    content = str(msg.get("content") or "")
                    messages.append({"role": role, "content": content})
            threads.append(
                {
                    "id": tid,
                    "title": str(item.get("title") or "Chat").strip() or "Chat",
                    "created_at": str(item.get("created_at") or ""),
                    "updated_at": str(item.get("updated_at") or ""),
                    "context_key": str(item.get("context_key") or ""),
                    "messages": messages,
                }
            )
    active = str(raw.get("active_thread_id") or "").strip()
    if active and not any(t["id"] == active for t in threads):
        active = threads[-1]["id"] if threads else ""
    return {"active_thread_id": active, "threads": threads}


def save_chat_threads(*, active_thread_id: str, threads: list[dict[str, Any]]) -> None:
    """Persist AI chat threads."""
    _ensure_dir()
    cleaned: list[dict[str, Any]] = []
    for item in threads[:MAX_CHAT_THREADS]:
        if not isinstance(item, dict):
            continue
        tid = str(item.get("id") or "").strip()
        if not tid:
            continue
        msgs = item.get("messages")
        messages: list[dict[str, str]] = []
        if isinstance(msgs, list):
            for msg in msgs:
                if not isinstance(msg, dict):
                    continue
                role = str(msg.get("role") or "").strip()
                if role not in ("user", "assistant"):
                    continue
                messages.append(
                    {"role": role, "content": str(msg.get("content") or "")}
                )
        cleaned.append(
            {
                "id": tid,
                "title": str(item.get("title") or "Chat").strip() or "Chat",
                "created_at": str(item.get("created_at") or ""),
                "updated_at": str(item.get("updated_at") or ""),
                "context_key": str(item.get("context_key") or ""),
                "messages": messages,
            }
        )
    active = active_thread_id if any(t["id"] == active_thread_id for t in cleaned) else (
        cleaned[-1]["id"] if cleaned else ""
    )
    payload = {
        "active_thread_id": active,
        "threads": cleaned,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    CHATS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
