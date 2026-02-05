"""User profile repository - Supabase."""
import logging
from typing import Optional
from uuid import UUID

from supabase import Client

from app.schemas.user import UserProfileCreate, UserProfileUpdate, UserProfileResponse

logger = logging.getLogger(__name__)


class UserRepository:
    def __init__(self, client: Client):
        self._client = client
        self._table = "users"

    def get_by_id(self, user_id: UUID) -> Optional[dict]:
        r = self._client.table(self._table).select("*").eq("id", str(user_id)).execute()
        if r.data and len(r.data) > 0:
            return r.data[0]
        return None

    def upsert(self, profile: UserProfileCreate) -> dict:
        row = {
            "id": str(profile.id),
            "full_name": profile.full_name,
            "email": profile.email,
            "role": profile.role,
            "experience_level": profile.experience_level,
        }
        r = self._client.table(self._table).upsert(row, on_conflict="id").execute()
        if r.data and len(r.data) > 0:
            return r.data[0]
        return row

    def update(self, user_id: UUID, update: UserProfileUpdate) -> Optional[dict]:
        data = update.model_dump(exclude_unset=True)
        if not data:
            return self.get_by_id(user_id)
        r = self._client.table(self._table).update(data).eq("id", str(user_id)).execute()
        if r.data and len(r.data) > 0:
            return r.data[0]
        return None
