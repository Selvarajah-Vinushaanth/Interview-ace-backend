"""User profile: get/update, ensure profile exists for auth user."""
import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status, Request
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.security import CurrentUser, get_current_user
from app.repositories.base import get_supabase_client
from app.repositories.user_repository import UserRepository
from supabase import Client
from app.schemas.user import UserProfileCreate, UserProfileResponse, UserProfileUpdate

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/users", tags=["users"])
limiter = Limiter(key_func=get_remote_address)


@router.get("/me", response_model=UserProfileResponse)
@limiter.limit("60/minute")
def get_my_profile(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    client: Annotated[Client, Depends(get_supabase_client)],
):
    """Get current user profile. Creates one from auth if missing."""
    repo = UserRepository(client)
    profile = repo.get_by_id(current_user.id)
    if not profile:
        # Extract user metadata from Supabase auth
        metadata = current_user.user_metadata or {}
        repo.upsert(
            UserProfileCreate(
                id=current_user.id,
                email=current_user.email,
                full_name=metadata.get("full_name"),
                role=metadata.get("role"),
                experience_level=metadata.get("experience_level"),
            )
        )
        profile = repo.get_by_id(current_user.id)
    if not profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found")
    return UserProfileResponse(**profile)


@router.put("/me", response_model=UserProfileResponse)
@limiter.limit("30/minute")
def update_my_profile(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    update: UserProfileUpdate,
    client: Annotated[Client, Depends(get_supabase_client)],
):
    """Update current user profile (name, role, experience level)."""
    repo = UserRepository(client)
    updated = repo.update(current_user.id, update)
    if not updated:
        repo.upsert(
            UserProfileCreate(
                id=current_user.id,
                email=current_user.email,
                full_name=update.full_name,
                role=update.role,
                experience_level=update.experience_level,
            )
        )
        updated = repo.get_by_id(current_user.id)
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found")
    return UserProfileResponse(**updated)
