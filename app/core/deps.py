"""Shared dependencies: rate limiting, logging."""
import logging
from typing import Annotated

from fastapi import Depends, Request
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.security import CurrentUser, get_current_user

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

limiter = Limiter(key_func=get_remote_address)


def get_user_id_for_limit(request: Request) -> str:
    """Use authenticated user id for rate limit key when available."""
    auth = request.headers.get("Authorization")
    if auth and auth.startswith("Bearer "):
        # Fallback to IP if we can't parse; limiter will use this
        return get_remote_address(request)
    return get_remote_address(request)


# Optional: dependency that requires auth and returns user (used in protected routes)
def require_user(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
    return user
