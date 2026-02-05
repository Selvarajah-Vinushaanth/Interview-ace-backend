"""Base Supabase client and helpers."""
import logging
from typing import Any, Dict, List, Optional
from uuid import UUID

from supabase import Client, create_client

from app.config import get_settings

logger = logging.getLogger(__name__)


def get_supabase_client() -> Client:
    """Supabase client. Prefers service role so backend can perform DB operations; ownership enforced in API."""
    settings = get_settings()
    if not settings.supabase_url:
        raise ValueError("Supabase URL must be set")
    if settings.supabase_service_role_key:
        return create_client(settings.supabase_url, settings.supabase_service_role_key)
    if not settings.supabase_anon_key:
        raise ValueError("Supabase anon key must be set when service role key is not set")
    return create_client(settings.supabase_url, settings.supabase_anon_key)


def get_supabase_service_client() -> Optional[Client]:
    """Use service role for admin operations if needed (e.g. RLS bypass)."""
    settings = get_settings()
    if not settings.supabase_service_role_key:
        return None
    if not settings.supabase_url:
        return None
    return create_client(settings.supabase_url, settings.supabase_service_role_key)


def _uuid_str(u: UUID) -> str:
    return str(u)


def _row_to_dict(row: Any) -> Dict[str, Any]:
    if hasattr(row, "_asdict"):
        return row._asdict()
    if isinstance(row, dict):
        return row
    return dict(row)
