"""AI-Powered Interview Preparation System - FastAPI entry point."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.config import get_settings
from app.core.deps import limiter
from app.routers import users, interviews

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Interview Prep API")
    yield
    logger.info("Shutting down Interview Prep API")


app = FastAPI(
    title="Interview Prep API",
    description="AI-Powered Interview Preparation - Gemini + Supabase",
    version="1.0.0",
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(users.router)
app.include_router(interviews.router)


@app.get("/health")
def health():
    return {"status": "ok"}
