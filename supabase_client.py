"""Supabase client and email/password auth helpers for Ordinis."""

from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import urlparse

from supabase import Client, create_client
from supabase_auth.errors import AuthError

_PROJECT_REF_RE = re.compile(r"/project/([a-z0-9]+)", re.IGNORECASE)
_CLIENT: Client | None = None


class AuthConfigError(RuntimeError):
    """Raised when Supabase URL or key is missing or unusable."""


def normalize_supabase_url(raw: str) -> str:
    """Accept a project API URL or a dashboard URL and return the API origin."""
    value = (raw or "").strip().rstrip("/")
    if not value:
        return ""
    parsed = urlparse(value)
    host = (parsed.netloc or "").lower()
    if host.endswith(".supabase.co") and parsed.scheme in {"http", "https"}:
        return f"https://{host}"
    match = _PROJECT_REF_RE.search(value)
    if match:
        return f"https://{match.group(1).lower()}.supabase.co"
    return value


def supabase_url() -> str:
    return normalize_supabase_url(os.getenv("SUPABASE_URL", ""))


def supabase_key() -> str:
    return (os.getenv("SUPABASE_KEY") or os.getenv("SUPABASE_PUBLISHABLE_KEY") or "").strip()


def is_configured() -> bool:
    url = supabase_url()
    key = supabase_key()
    return bool(url.startswith("https://") and key)


def get_client() -> Client:
    global _CLIENT
    if _CLIENT is not None:
        return _CLIENT
    url = supabase_url()
    key = supabase_key()
    if not url or not key:
        raise AuthConfigError(
            "Add SUPABASE_URL and SUPABASE_KEY to your .env file, then restart Streamlit."
        )
    if not url.startswith("https://"):
        raise AuthConfigError(
            "SUPABASE_URL must be the project API URL, e.g. https://your-project.supabase.co"
        )
    _CLIENT = create_client(url, key)
    return _CLIENT


def _user_payload(user: Any) -> dict[str, Any] | None:
    if user is None:
        return None
    metadata = getattr(user, "user_metadata", None) or {}
    if not isinstance(metadata, dict):
        metadata = {}
    email = str(getattr(user, "email", "") or "")
    name = str(metadata.get("name") or metadata.get("full_name") or "").strip()
    return {
        "id": str(getattr(user, "id", "") or ""),
        "email": email,
        "name": name or email.split("@")[0],
        "pending_join_code": str(metadata.get("pending_join_code") or "").strip().upper(),
    }


def _session_payload(session: Any) -> dict[str, str] | None:
    if session is None:
        return None
    access = str(getattr(session, "access_token", "") or "")
    refresh = str(getattr(session, "refresh_token", "") or "")
    if not access or not refresh:
        return None
    return {"access_token": access, "refresh_token": refresh}


def _auth_error_message(exc: Exception) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    lowered = text.lower()
    if "invalid login" in lowered or "invalid credentials" in lowered:
        return "Email or password is incorrect."
    if "email not confirmed" in lowered:
        return "Confirm your email address, then sign in."
    if (
        "already registered" in lowered
        or "already been registered" in lowered
        or "already in use" in lowered
        or "user already exists" in lowered
    ):
        return "This email is already in use for another account."
    if "password" in lowered and ("least" in lowered or "short" in lowered or "weak" in lowered):
        return "Use a longer password (at least 6 characters)."
    if "rate limit" in lowered:
        return "Too many attempts. Wait a moment and try again."
    return text


def sign_in(email: str, password: str) -> dict[str, Any]:
    client = get_client()
    try:
        response = client.auth.sign_in_with_password(
            {"email": email.strip(), "password": password}
        )
    except AuthError as exc:
        raise ValueError(_auth_error_message(exc)) from exc
    user = _user_payload(getattr(response, "user", None))
    session = _session_payload(getattr(response, "session", None))
    if not user or not session:
        raise ValueError("Sign-in did not return a session. Confirm your email, then try again.")
    return {"user": user, "session": session}


def _email_already_registered(user: Any) -> bool:
    """Supabase hides duplicate emails by returning a user with no identities."""
    if user is None:
        return False
    identities = getattr(user, "identities", None)
    return identities is not None and len(identities) == 0


def apply_session(access_token: str, refresh_token: str) -> None:
    if access_token and refresh_token:
        get_client().auth.set_session(access_token, refresh_token)


def sign_up(
    email: str,
    password: str,
    name: str,
    join_code: str = "",
) -> dict[str, Any]:
    client = get_client()
    cleaned_name = name.strip()
    metadata = {"name": cleaned_name}
    cleaned_code = join_code.strip().upper()
    if cleaned_code:
        metadata["pending_join_code"] = cleaned_code
    try:
        response = client.auth.sign_up(
            {
                "email": email.strip(),
                "password": password,
                "options": {"data": metadata},
            }
        )
    except AuthError as exc:
        raise ValueError(_auth_error_message(exc)) from exc
    raw_user = getattr(response, "user", None)
    if _email_already_registered(raw_user):
        raise ValueError("This email is already in use for another account.")
    user = _user_payload(raw_user)
    session = _session_payload(getattr(response, "session", None))
    pending = ""
    metadata = getattr(raw_user, "user_metadata", None) or {}
    if isinstance(metadata, dict):
        pending = str(metadata.get("pending_join_code") or "").strip().upper()
    if user is not None:
        user["pending_join_code"] = pending or cleaned_code
    return {
        "user": user,
        "session": session,
        "needs_confirmation": session is None,
    }


def restore_session(access_token: str, refresh_token: str) -> dict[str, Any] | None:
    if not access_token or not refresh_token:
        return None
    client = get_client()
    try:
        response = client.auth.set_session(access_token, refresh_token)
    except AuthError:
        return None
    user = _user_payload(getattr(response, "user", None))
    session = _session_payload(getattr(response, "session", None))
    if not user or not session:
        current = client.auth.get_session()
        user = _user_payload(getattr(current, "user", None) if current else None)
        session = _session_payload(current)
    if not user or not session:
        return None
    return {"user": user, "session": session}


def sign_out() -> None:
    if not is_configured():
        return
    try:
        get_client().auth.sign_out()
    except AuthError:
        return


def _rpc_error_message(exc: Exception) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    lowered = text.lower()
    if "could not find the function" in lowered or "pgrst202" in lowered:
        return "Organization setup is missing in Supabase. Run supabase_setup.sql in the SQL editor."
    if "organization name is required" in lowered:
        return "Enter an organization name."
    if "at least one admin email" in lowered:
        return "Add at least one admin email."
    if "organization code is not valid" in lowered:
        return "That organization code is not valid."
    if "sign in before joining" in lowered:
        return "Sign in before joining an organization."
    return text


def _rpc(name: str, params: dict[str, Any] | None = None) -> Any:
    try:
        response = get_client().rpc(name, params or {}).execute()
    except Exception as exc:
        raise ValueError(_rpc_error_message(exc)) from exc
    return getattr(response, "data", None)


def upsert_profile(user_id: str, email: str, name: str) -> None:
    if not user_id or not email:
        return
    try:
        get_client().table("users").upsert(
            {
                "id": user_id,
                "email": email.strip().lower(),
                "name": name.strip() or email.split("@")[0],
            }
        ).execute()
    except Exception:
        return


def create_organization(name: str, admin_emails: list[str]) -> dict[str, Any]:
    cleaned_emails = []
    seen: set[str] = set()
    for raw in admin_emails:
        email = raw.strip().lower()
        if not email or email in seen:
            continue
        seen.add(email)
        cleaned_emails.append(email)
    data = _rpc(
        "create_organization",
        {"p_name": name.strip(), "p_admin_emails": cleaned_emails},
    )
    row = data[0] if isinstance(data, list) and data else data
    if not isinstance(row, dict) or not row.get("join_code"):
        raise ValueError("Could not create the organization.")
    return {
        "id": int(row["id"]),
        "name": str(row.get("name") or name).strip(),
        "join_code": str(row["join_code"]).strip().upper(),
    }


def join_organization(join_code: str) -> dict[str, Any]:
    data = _rpc("join_organization", {"p_join_code": join_code.strip().upper()})
    row = data[0] if isinstance(data, list) and data else data
    if not isinstance(row, dict) or row.get("id") is None:
        raise ValueError("Could not join that organization.")
    return {
        "id": int(row["id"]),
        "name": str(row.get("name") or "").strip(),
        "role": str(row.get("role") or "member"),
        "admin_emails": list(row.get("admin_emails") or []),
        "data": row.get("data") if isinstance(row.get("data"), dict) else {},
    }


def list_my_organizations() -> list[dict[str, Any]]:
    try:
        memberships = (
            get_client()
            .table("organization_members")
            .select("role, organization_id, organizations(id, name, admin_emails, data)")
            .execute()
        )
    except Exception as exc:
        raise ValueError(_rpc_error_message(exc)) from exc
    rows = getattr(memberships, "data", None) or []
    orgs: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        org = row.get("organizations")
        if not isinstance(org, dict) or org.get("id") is None:
            continue
        orgs.append(
            {
                "id": int(org["id"]),
                "name": str(org.get("name") or "").strip(),
                "role": str(row.get("role") or "member"),
                "admin_emails": list(org.get("admin_emails") or []),
                "data": org.get("data") if isinstance(org.get("data"), dict) else {},
            }
        )
    orgs.sort(key=lambda item: item["name"].lower())
    return orgs


def schedule_from_org(org: dict[str, Any] | None) -> dict[str, list[dict[str, Any]]]:
    data = (org or {}).get("data") if isinstance(org, dict) else {}
    raw = data.get("volunteer_schedule") if isinstance(data, dict) else {}
    if not isinstance(raw, dict):
        raw = {}

    def _list(key: str) -> list[dict[str, Any]]:
        val = raw.get(key)
        if not isinstance(val, list):
            return []
        return [item for item in val if isinstance(item, dict)]

    return {
        "categories": _list("categories"),
        "time_slots": _list("time_slots"),
        "shifts": _list("shifts"),
    }


def save_organization_schedule(
    org_id: int,
    categories: list[dict[str, Any]],
    time_slots: list[dict[str, Any]],
    shifts: list[dict[str, Any]],
) -> None:
    _rpc(
        "save_organization_schedule",
        {
            "p_org_id": int(org_id),
            "p_categories": categories,
            "p_time_slots": time_slots,
            "p_shifts": shifts,
        },
    )


def load_profile(email: str) -> dict[str, Any] | None:
    """Best-effort lookup of the public.users row for the signed-in email."""
    cleaned = email.strip()
    if not cleaned:
        return None
    try:
        response = (
            get_client()
            .table("users")
            .select("id, name, email, data")
            .eq("email", cleaned)
            .limit(1)
            .execute()
        )
    except Exception:
        return None
    rows = getattr(response, "data", None) or []
    if not rows or not isinstance(rows[0], dict):
        return None
    return rows[0]
