"""Interview sessions, questions, answers, scores - Supabase repositories."""
import logging
from typing import Any, Dict, List, Optional
from uuid import UUID

from supabase import Client

logger = logging.getLogger(__name__)


class InterviewSessionRepository:
    def __init__(self, client: Client):
        self._client = client
        self._table = "interview_sessions"

    def create(self, user_id: UUID, job_role: str, company_type: str, experience_level: str,
               interview_type: str, scenario_or_context: Optional[str], status: str = "preparing",
               desired_question_count: Optional[int] = None) -> dict:
        row = {
            "user_id": str(user_id),
            "job_role": job_role,
            "company_type": company_type,
            "experience_level": experience_level,
            "interview_type": interview_type,
            "scenario_or_context": scenario_or_context,
            "status": status,
        }
        if desired_question_count is not None:
            row["desired_question_count"] = desired_question_count
        r = self._client.table(self._table).insert(row).execute()
        if r.data and len(r.data) > 0:
            return r.data[0]
        raise RuntimeError("Insert failed")

    def get_by_id(self, session_id: UUID) -> Optional[dict]:
        r = self._client.table(self._table).select("*").eq("id", str(session_id)).execute()
        if r.data and len(r.data) > 0:
            return r.data[0]
        return None

    def get_by_user(self, user_id: UUID, limit: int = 50) -> List[dict]:
        r = self._client.table(self._table).select("*").eq("user_id", str(user_id)).order("created_at", desc=True).limit(limit).execute()
        return r.data or []

    def update_status(self, session_id: UUID, status: str, overall_score: Optional[float] = None,
                      readiness_level: Optional[str] = None, estimated_questions: Optional[int] = None) -> Optional[dict]:
        data: Dict[str, Any] = {"status": status}
        if overall_score is not None:
            data["overall_score"] = overall_score
        if readiness_level is not None:
            data["readiness_level"] = readiness_level
        if estimated_questions is not None:
            data["estimated_questions"] = estimated_questions
        r = self._client.table(self._table).update(data).eq("id", str(session_id)).execute()
        if r.data and len(r.data) > 0:
            return r.data[0]
        return None

    def delete(self, session_id: UUID) -> bool:
        """Permanently delete a session and all related data."""
        try:
            # Delete scores first
            self._client.table("interview_scores").delete().eq("session_id", str(session_id)).execute()
            
            # Delete answers (via questions)
            questions_r = self._client.table("interview_questions").select("id").eq("session_id", str(session_id)).execute()
            if questions_r.data:
                for q in questions_r.data:
                    self._client.table("interview_answers").delete().eq("question_id", q["id"]).execute()
            
            # Delete questions
            self._client.table("interview_questions").delete().eq("session_id", str(session_id)).execute()
            
            # Finally delete the session
            r = self._client.table(self._table).delete().eq("id", str(session_id)).execute()
            return True
        except Exception as e:
            logger.error(f"Failed to delete session {session_id}: {e}")
            return False


class InterviewQuestionRepository:
    def __init__(self, client: Client):
        self._client = client
        self._table = "interview_questions"

    def create(self, session_id: UUID, question_text: str, order_index: int, stage: str, difficulty: Optional[str] = None) -> dict:
        row = {
            "session_id": str(session_id),
            "question_text": question_text,
            "order_index": order_index,
            "stage": stage,
            "difficulty": difficulty,
        }
        r = self._client.table(self._table).insert(row).execute()
        if r.data and len(r.data) > 0:
            return r.data[0]
        raise RuntimeError("Insert failed")

    def get_by_session(self, session_id: UUID) -> List[dict]:
        r = self._client.table(self._table).select("*").eq("session_id", str(session_id)).order("order_index").execute()
        return r.data or []

    def get_by_id(self, question_id: UUID) -> Optional[dict]:
        r = self._client.table(self._table).select("*").eq("id", str(question_id)).execute()
        if r.data and len(r.data) > 0:
            return r.data[0]
        return None


class InterviewAnswerRepository:
    def __init__(self, client: Client):
        self._client = client
        self._table = "interview_answers"

    def create(self, question_id: UUID, answer_text: str, is_voice: bool = False) -> dict:
        row = {
            "question_id": str(question_id),
            "answer_text": answer_text,
            "is_voice": is_voice,
        }
        r = self._client.table(self._table).insert(row).execute()
        if r.data and len(r.data) > 0:
            return r.data[0]
        raise RuntimeError("Insert failed")

    def get_by_question(self, question_id: UUID) -> List[dict]:
        r = self._client.table(self._table).select("*").eq("question_id", str(question_id)).execute()
        return r.data or []

    def get_by_session(self, session_id: UUID) -> List[dict]:
        # Join via questions: get all question ids for session, then answers for those questions
        q_repo = InterviewQuestionRepository(self._client)
        questions = q_repo.get_by_session(session_id)
        if not questions:
            return []
        q_ids = [q["id"] for q in questions]
        all_answers: List[dict] = []
        for qid in q_ids:
            r = self._client.table(self._table).select("*").eq("question_id", qid).execute()
            all_answers.extend(r.data or [])
        all_answers.sort(key=lambda a: a.get("created_at", ""))
        return all_answers


class InterviewScoreRepository:
    def __init__(self, client: Client):
        self._client = client
        self._table = "interview_scores"

    def create(self, session_id: UUID, answer_id: Optional[UUID], score_type: str,
               clarity: Optional[float] = None, correctness: Optional[float] = None,
               confidence: Optional[float] = None, overall: Optional[float] = None,
               feedback_text: Optional[str] = None, metadata_: Optional[dict] = None) -> dict:
        row = {
            "session_id": str(session_id),
            "answer_id": str(answer_id) if answer_id else None,
            "score_type": score_type,
            "clarity": clarity,
            "correctness": correctness,
            "confidence": confidence,
            "overall": overall,
            "feedback_text": feedback_text,
            "metadata": metadata_,
        }
        r = self._client.table(self._table).insert(row).execute()
        if r.data and len(r.data) > 0:
            return r.data[0]
        raise RuntimeError("Insert failed")

    def get_by_session(self, session_id: UUID) -> List[dict]:
        r = self._client.table(self._table).select("*").eq("session_id", str(session_id)).execute()
        return r.data or []


class UserFeedbackRepository:
    def __init__(self, client: Client):
        self._client = client
        self._table = "user_feedback"

    def create(self, user_id: UUID, rating: int, comment: Optional[str] = None, session_id: Optional[UUID] = None) -> dict:
        row = {
            "user_id": str(user_id),
            "session_id": str(session_id) if session_id else None,
            "rating": rating,
            "comment": comment,
        }
        r = self._client.table(self._table).insert(row).execute()
        if r.data and len(r.data) > 0:
            return r.data[0]
        raise RuntimeError("Insert failed")
