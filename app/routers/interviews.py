"""Interview flow: setup, prepare, get question, submit answer, finalize."""
import logging
from typing import Annotated, List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status, Request
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.security import CurrentUser, get_current_user
from app.repositories.base import get_supabase_client
from app.repositories.user_repository import UserRepository
from supabase import Client
from app.schemas.interview import (
    AnswerEvaluationResponse,
    FinalEvaluationResponse,
    FinalEvaluationWithDetail,
    HistoryItem,
    InterviewAnswerCreate,
    InterviewPlanResponse,
    InterviewQuestionResponse,
    InterviewSessionResponse,
    InterviewSetupCreate,
)
from app.services.interview_service import InterviewService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/interviews", tags=["interviews"])
limiter = Limiter(key_func=get_remote_address)


def _get_user_name(client, user_id: UUID) -> str | None:
    repo = UserRepository(client)
    profile = repo.get_by_id(user_id)
    if profile and profile.get("full_name"):
        return profile["full_name"]
    return None


@router.post("/sessions", response_model=InterviewSessionResponse)
@limiter.limit("30/minute")
def create_session(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    setup: InterviewSetupCreate,
    client: Annotated[Client, Depends(get_supabase_client)],
):
    """Create new interview session. Stores setup in Supabase."""
    svc = InterviewService(client)
    session = svc.create_session(current_user.id, setup)
    return InterviewSessionResponse(**session)


@router.post("/sessions/{session_id}/prepare", response_model=InterviewPlanResponse)
@limiter.limit("30/minute")
def prepare_interview(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    session_id: UUID,
    client: Annotated[Client, Depends(get_supabase_client)],
):
    """AI preparation phase: Gemini generates plan, session status -> active."""
    svc = InterviewService(client)
    session = svc._sessions.get_by_id(session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    if str(session["user_id"]) != str(current_user.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your session")
    if session.get("status") != "preparing":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Session already prepared or completed")
    setup = svc.get_session_setup(session_id)
    if not setup:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Session setup missing")
    user_name = _get_user_name(client, current_user.id)
    plan = svc.prepare_interview(session_id, setup, user_name)
    return plan


@router.get("/sessions/{session_id}/questions", response_model=List[InterviewQuestionResponse])
@limiter.limit("60/minute")
def list_session_questions(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    session_id: UUID,
    client: Annotated[Client, Depends(get_supabase_client)],
):
    """List questions for session (to know current count for resume)."""
    svc = InterviewService(client)
    session = svc._sessions.get_by_id(session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    if str(session["user_id"]) != str(current_user.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your session")
    questions = svc._questions.get_by_session(session_id)
    return [InterviewQuestionResponse(**q) for q in questions]


@router.get("/sessions/{session_id}/history", response_model=List[HistoryItem])
@limiter.limit("60/minute")
def get_session_history(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    session_id: UUID,
    client: Annotated[Client, Depends(get_supabase_client)],
):
    """Get past questions and answers for this session (for resume / scrollable history)."""
    svc = InterviewService(client)
    session = svc._sessions.get_by_id(session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    if str(session["user_id"]) != str(current_user.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your session")
    history = svc.get_session_history(session_id)
    return [HistoryItem(**h) for h in history]


@router.get("/sessions/{session_id}", response_model=InterviewSessionResponse)
@limiter.limit("60/minute")
def get_session(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    session_id: UUID,
    client: Annotated[Client, Depends(get_supabase_client)],
):
    """Get session by id (must own it)."""
    svc = InterviewService(client)
    session = svc._sessions.get_by_id(session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    if str(session["user_id"]) != str(current_user.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your session")
    return InterviewSessionResponse(**session)


@router.get("/sessions", response_model=List[InterviewSessionResponse])
@limiter.limit("60/minute")
def list_sessions(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    client: Annotated[Client, Depends(get_supabase_client)],
    limit: int = 50,
):
    """List current user's interview sessions."""
    svc = InterviewService(client)
    sessions = svc._sessions.get_by_user(current_user.id, limit=limit)
    return [InterviewSessionResponse(**s) for s in sessions]


@router.post("/sessions/{session_id}/questions/next", response_model=InterviewQuestionResponse)
@limiter.limit("60/minute")
def get_next_question(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    session_id: UUID,
    client: Annotated[Client, Depends(get_supabase_client)],
    order_index: int = 0,
    stage: str = "main",
):
    """Generate next question via Gemini, persist, return. order_index 0-based."""
    svc = InterviewService(client)
    session = svc._sessions.get_by_id(session_id)
    if not session:
        logger.error(f"Session {session_id} not found")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    if str(session["user_id"]) != str(current_user.id):
        logger.error(f"User {current_user.id} trying to access session {session_id} owned by {session['user_id']}")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your session")
    
    logger.info(f"Session {session_id} status: {session.get('status')}")
    if session.get("status") != "active":
        # Try to activate the session if it's pending or preparing
        if session.get("status") in ["pending", "preparing"]:
            logger.info(f"Activating {session.get('status')} session {session_id}")
            svc._sessions.update_status(session_id, "active")
        else:
            logger.error(f"Session {session_id} not active, status: {session.get('status')}")
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Session not active (status: {session.get('status')})")
    
    setup = svc.get_session_setup(session_id)
    if not setup:
        logger.error(f"Session setup missing for {session_id}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Session setup missing")
    
    user_name = _get_user_name(client, current_user.id)
    logger.info(f"Generating question {order_index} for session {session_id}")
    question = svc.get_next_question(session_id, setup, order_index, stage, user_name)
    return InterviewQuestionResponse(**question)


@router.post("/sessions/{session_id}/answers", response_model=dict)
@limiter.limit("60/minute")
def submit_answer(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    session_id: UUID,
    body: InterviewAnswerCreate,
    client: Annotated[Client, Depends(get_supabase_client)],
):
    """Submit answer (text or transcribed voice). Returns answer + evaluation."""
    svc = InterviewService(client)
    session = svc._sessions.get_by_id(session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    if str(session["user_id"]) != str(current_user.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your session")
    q = svc._questions.get_by_id(body.question_id)
    if not q or str(q["session_id"]) != str(session_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Question not in this session")
    answer, evaluation = svc.submit_answer(
        session_id, body.question_id, body.answer_text, body.is_voice, q["question_text"]
    )
    return {"answer": answer, "evaluation": evaluation.model_dump()}


@router.get("/sessions/{session_id}/results", response_model=FinalEvaluationWithDetail)
@limiter.limit("60/minute")
def get_session_results(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    session_id: UUID,
    client: Annotated[Client, Depends(get_supabase_client)],
):
    """Get final evaluation and full Q&A feedback for a completed session."""
    svc = InterviewService(client)
    session = svc._sessions.get_by_id(session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    if str(session["user_id"]) != str(current_user.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your session")
    if session.get("status") != "completed":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Session not completed")
    scores = svc._scores.get_by_session(session_id)
    final_row = next((s for s in scores if s.get("score_type") == "final"), None)
    if not final_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No results yet")
    meta = final_row.get("metadata") or {}
    detail = svc.get_question_answer_feedback(session_id)
    return FinalEvaluationWithDetail(
        overall_score=float(final_row.get("overall", session.get("overall_score") or 0)),
        strengths=meta.get("strengths", []),
        weaknesses=meta.get("weaknesses", []),
        improvement_advice=meta.get("improvement_advice", []),
        readiness_level=session.get("readiness_level") or meta.get("readiness_level", "Needs practice"),
        practical_tips=meta.get("practical_tips", []),
        summary=final_row.get("feedback_text"),
        question_answer_feedback=detail,
    )


@router.post("/sessions/{session_id}/finalize", response_model=FinalEvaluationWithDetail)
@limiter.limit("20/minute")
def finalize_interview(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    session_id: UUID,
    client: Annotated[Client, Depends(get_supabase_client)],
):
    """End interview: Gemini final report, persist scores, return evaluation with Q&A detail."""
    svc = InterviewService(client)
    session = svc._sessions.get_by_id(session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    if str(session["user_id"]) != str(current_user.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your session")
    if session.get("status") == "completed":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Session already completed")
    final = svc.finalize_interview(session_id)
    detail = svc.get_question_answer_feedback(session_id)
    return FinalEvaluationWithDetail(
        overall_score=final.overall_score,
        strengths=final.strengths,
        weaknesses=final.weaknesses,
        improvement_advice=final.improvement_advice,
        readiness_level=final.readiness_level,
        practical_tips=final.practical_tips,
        summary=final.summary,
        question_answer_feedback=detail,
    )


@router.post("/sessions/{session_id}/retry", response_model=InterviewSessionResponse)
@limiter.limit("10/minute")
def retry_session(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    session_id: UUID,
    client: Annotated[Client, Depends(get_supabase_client)],
):
    """Create a new session with the same setup as the given session (for retry)."""
    svc = InterviewService(client)
    old_session = svc._sessions.get_by_id(session_id)
    if not old_session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    if str(old_session["user_id"]) != str(current_user.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your session")
    setup = svc.get_session_setup(session_id)
    if not setup:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Session setup missing")
    # Use same number_of_questions if available
    if old_session.get("desired_question_count"):
        setup.number_of_questions = old_session["desired_question_count"]
    new_session = svc.create_session(current_user.id, setup)
    return InterviewSessionResponse(**new_session)


@router.delete("/sessions/{session_id}")
@limiter.limit("10/minute")
def delete_session(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    session_id: UUID,
    client: Annotated[Client, Depends(get_supabase_client)],
):
    """Permanently delete an interview session and all related data."""
    svc = InterviewService(client)
    session = svc._sessions.get_by_id(session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    if str(session["user_id"]) != str(current_user.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your session")
    
    success = svc._sessions.delete(session_id)
    if not success:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to delete session")
    
    return {"message": "Session deleted successfully"}


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
@limiter.limit("20/minute")
def submit_feedback(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    client: Annotated[Client, Depends(get_supabase_client)],
    session_id: UUID | None = None,
    rating: int = 1,
    comment: str | None = None,
):
    """Submit user feedback (rating 1-5, optional comment and session_id)."""
    if not 1 <= rating <= 5:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Rating must be 1-5")
    from app.repositories.interview_repository import UserFeedbackRepository
    repo = UserFeedbackRepository(client)
    row = repo.create(current_user.id, rating, comment, session_id)
    return {"id": row["id"], "rating": row["rating"]}
