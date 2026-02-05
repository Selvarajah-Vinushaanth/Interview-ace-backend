"""Interview flow orchestration: setup, preparation, questions, evaluation, final report."""
import logging
from typing import Any, Dict, List, Optional
from uuid import UUID

from supabase import Client

from app.schemas.interview import (
    AnswerEvaluationResponse,
    FinalEvaluationResponse,
    InterviewSetupCreate,
    InterviewPlanResponse,
)
from app.repositories.interview_repository import (
    InterviewSessionRepository,
    InterviewQuestionRepository,
    InterviewAnswerRepository,
    InterviewScoreRepository,
)
from app.services.gemini_service import (
    generate_interview_plan,
    generate_next_question,
    evaluate_answer,
    generate_final_evaluation,
)

logger = logging.getLogger(__name__)


class InterviewService:
    def __init__(self, client: Client):
        self._client = client
        self._sessions = InterviewSessionRepository(client)
        self._questions = InterviewQuestionRepository(client)
        self._answers = InterviewAnswerRepository(client)
        self._scores = InterviewScoreRepository(client)

    def create_session(self, user_id: UUID, setup: InterviewSetupCreate) -> dict:
        """Create session and return it. Status = preparing."""
        return self._sessions.create(
            user_id=user_id,
            job_role=setup.job_role,
            company_type=setup.company_type.value,
            experience_level=setup.experience_level,
            interview_type=setup.interview_type.value,
            scenario_or_context=setup.scenario_or_context,
            status="preparing",
            desired_question_count=setup.number_of_questions,
        )

    def prepare_interview(self, session_id: UUID, setup: InterviewSetupCreate, user_name: Optional[str] = None) -> InterviewPlanResponse:
        """Call Gemini for plan, update session status to active, persist estimated_questions, return plan."""
        session_row = self._sessions.get_by_id(session_id)
        plan = generate_interview_plan(setup, user_name)
        estimated = plan.get("estimated_questions", 8)
        if session_row and session_row.get("desired_question_count") is not None:
            estimated = session_row["desired_question_count"]
        self._sessions.update_status(session_id, "active", estimated_questions=estimated)
        return InterviewPlanResponse(
            plan_id=plan.get("plan_id", "plan_1"),
            difficulty_progression=plan.get("difficulty_progression", []),
            evaluation_criteria=plan.get("evaluation_criteria", []),
            estimated_questions=estimated,
            message=plan.get("message", "Your interview is ready."),
        )

    def get_next_question(
        self,
        session_id: UUID,
        setup: InterviewSetupCreate,
        order_index: int,
        stage: str,
        user_name: Optional[str] = None,
    ) -> dict:
        """Generate next question via Gemini, persist, return question record."""
        existing = self._questions.get_by_session(session_id)
        asked_texts = [q["question_text"] for q in existing]
        question_text = generate_next_question(
            setup, str(session_id), asked_texts, order_index, stage, user_name
        )
        return self._questions.create(session_id, question_text, order_index, stage, None)

    def submit_answer(
        self,
        session_id: UUID,
        question_id: UUID,
        answer_text: str,
        is_voice: bool,
        question_text: str,
    ) -> tuple[dict, AnswerEvaluationResponse]:
        """Persist answer, evaluate via Gemini, persist score, return answer + evaluation."""
        answer = self._answers.create(question_id, answer_text, is_voice)
        evaluation = evaluate_answer(question_text, answer_text)
        self._scores.create(
            session_id=session_id,
            answer_id=UUID(answer["id"]),
            score_type="per_answer",
            clarity=evaluation.score_clarity,
            correctness=evaluation.score_correctness,
            confidence=evaluation.score_confidence,
            overall=(evaluation.score_clarity + evaluation.score_correctness + evaluation.score_confidence) / 3.0,
            feedback_text=evaluation.feedback_short,
            metadata_={
                "follow_up_question": evaluation.follow_up_question,
                "should_continue": evaluation.should_continue,
                "correct_answer": evaluation.correct_answer,
            },
        )
        return answer, evaluation

    def get_session_setup(self, session_id: UUID) -> Optional[InterviewSetupCreate]:
        """Reconstruct setup from session row for Gemini calls."""
        row = self._sessions.get_by_id(session_id)
        if not row:
            return None
        from app.schemas.interview import CompanyType, InterviewType
        return InterviewSetupCreate(
            job_role=row["job_role"],
            company_type=CompanyType(row["company_type"]),
            experience_level=row["experience_level"],
            interview_type=InterviewType(row["interview_type"]),
            scenario_or_context=row.get("scenario_or_context"),
        )

    def finalize_interview(self, session_id: UUID) -> FinalEvaluationResponse:
        """Collect Q&A and scores, call Gemini for final report, persist, update session."""
        session = self._sessions.get_by_id(session_id)
        if not session:
            raise ValueError("Session not found")
        setup = self.get_session_setup(session_id)
        if not setup:
            raise ValueError("Session setup not found")
        questions = self._questions.get_by_session(session_id)
        answers = self._answers.get_by_session(session_id)
        q_by_id = {q["id"]: q for q in questions}
        questions_and_answers: List[Dict[str, str]] = []
        per_answer_scores: List[Dict[str, Any]] = []
        score_rows = self._scores.get_by_session(session_id)
        for a in answers:
            q = q_by_id.get(a["question_id"])
            if q:
                questions_and_answers.append({
                    "question_text": q["question_text"],
                    "answer_text": a["answer_text"],
                })
            for s in score_rows:
                if s.get("answer_id") == a["id"]:
                    per_answer_scores.append({
                        "clarity": s.get("clarity"),
                        "correctness": s.get("correctness"),
                        "confidence": s.get("confidence"),
                        "feedback": s.get("feedback_text"),
                    })
                    break
        final = generate_final_evaluation(setup, questions_and_answers, per_answer_scores)
        self._scores.create(
            session_id=session_id,
            answer_id=None,
            score_type="final",
            overall=final.overall_score,
            feedback_text=final.summary,
            metadata_={
                "strengths": final.strengths,
                "weaknesses": final.weaknesses,
                "improvement_advice": final.improvement_advice,
                "readiness_level": final.readiness_level,
                "practical_tips": final.practical_tips,
            },
        )
        self._sessions.update_status(
            session_id,
            "completed",
            overall_score=final.overall_score,
            readiness_level=final.readiness_level,
        )
        return final

    def get_session_history(self, session_id: UUID) -> List[dict]:
        """Return list of { order_index, question_id, question_text, answer_text, feedback_text, clarity, correctness, confidence } for resume."""
        questions = self._questions.get_by_session(session_id)
        answers = self._answers.get_by_session(session_id)
        score_rows = self._scores.get_by_session(session_id)
        q_by_id = {str(q["id"]): q for q in questions}
        answer_by_question: Dict[str, dict] = {}
        for a in answers:
            answer_by_question[str(a["question_id"])] = a
        score_by_answer: Dict[str, dict] = {}
        for s in score_rows:
            if s.get("answer_id") and s.get("score_type") == "per_answer":
                score_by_answer[str(s["answer_id"])] = s
        out: List[dict] = []
        for q in questions:
            qid = str(q["id"])
            a = answer_by_question.get(qid)
            if not a:
                continue
            s = score_by_answer.get(str(a["id"]), {})
            meta = s.get("metadata") or {}
            out.append({
                "order_index": q["order_index"],
                "question_id": str(q["id"]),
                "question_text": q["question_text"],
                "answer_text": a["answer_text"],
                "feedback_text": s.get("feedback_text"),
                "correct_answer": meta.get("correct_answer"),
                "clarity": s.get("clarity"),
                "correctness": s.get("correctness"),
                "confidence": s.get("confidence"),
            })
        out.sort(key=lambda x: x["order_index"])
        return out

    def get_question_answer_feedback(self, session_id: UUID) -> List[dict]:
        """Same as history but for final summary detail."""
        return self.get_session_history(session_id)
