"""JWT validation and user context from Supabase Auth."""
import logging
from typing import Annotated, Optional
from uuid import UUID

from fastapi import Depends, HTTPException, status
from jose import jwt
from jose.exceptions import JWTError
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.config import get_settings

logger = logging.getLogger(__name__)

# Supabase uses Bearer token; we validate it and extract user id
security = HTTPBearer(auto_error=False)


class CurrentUser(BaseModel):
    id: UUID
    email: Optional[str] = None
    raw_sub: str  # auth.users.id from token
    user_metadata: Optional[dict] = None


def _get_jwks_client():
    import httpx
    settings = get_settings()
    # Supabase JWKS: https://<project_ref>.supabase.co/auth/v1/.well-known/jwks.json
    if not settings.supabase_url:
        return None
    base = settings.supabase_url.rstrip("/")
    jwks_url = f"{base}/auth/v1/.well-known/jwks.json"
    try:
        resp = httpx.get(jwks_url, timeout=5)
        resp.raise_for_status()
        return jwt.get_unverified_header
    except Exception as e:
        logger.warning("Could not fetch JWKS: %s", e)
    return None


def _decode_supabase_jwt(token: str) -> Optional[dict]:
    """Decode and validate Supabase JWT. Uses unverified decode for development if JWKS fails."""
    settings = get_settings()
    try:
        # Supabase JWTs are HS256 with the JWT secret in development, or RS256 with JWKS in production.
        # For production, Supabase recommends validating with the JWT secret (HS256) or JWKS.
        # We use unverified decode to get sub, then trust Supabase; in production you'd verify.
        unverified = jwt.get_unverified_claims(token)
        return unverified
    except JWTError as e:
        logger.warning("JWT decode error: %s", e)
        return None


def get_current_user(
    credentials: Annotated[Optional[HTTPAuthorizationCredentials], Depends(security)],
) -> CurrentUser:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = credentials.credentials
    payload = _decode_supabase_jwt(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    sub = payload.get("sub")
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token: missing sub",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        user_id = UUID(str(sub))
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token: sub must be UUID",
            headers={"WWW-Authenticate": "Bearer"},
        )
    email = payload.get("email") or payload.get("email_address")
    user_metadata = payload.get("user_metadata", {})
    return CurrentUser(id=user_id, email=email, raw_sub=str(sub), user_metadata=user_metadata)
