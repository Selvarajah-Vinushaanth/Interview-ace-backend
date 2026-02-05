"""User and profile schemas."""
from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class UserProfileBase(BaseModel):
    full_name: Optional[str] = None
    email: Optional[EmailStr] = None
    role: Optional[str] = None
    experience_level: Optional[str] = None


class UserProfileCreate(UserProfileBase):
    id: UUID


class UserProfileUpdate(UserProfileBase):
    full_name: Optional[str] = None
    role: Optional[str] = None
    experience_level: Optional[str] = None


class UserProfileResponse(UserProfileBase):
    id: UUID
    full_name: Optional[str] = None
    email: Optional[str] = None
    role: Optional[str] = None
    experience_level: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True
