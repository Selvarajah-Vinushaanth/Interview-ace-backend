"""Interview session, questions, answers, scores - request/response schemas."""
from datetime import datetime
from enum import Enum
from typing import Any, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class CompanyType(str, Enum):
    startup = "startup"
    enterprise = "enterprise"
    faang = "FAANG"


class InterviewType(str, Enum):
    hr = "HR"
    technical = "Technical"
    system_design = "System Design"
    behavioral = "Behavioral"


# ---------- Session setup (user input) ----------
class InterviewSetupCreate(BaseModel):
    job_role: str = Field(..., min_length=1, max_length=200)
    company_type: CompanyType
    experience_level: str = Field(..., min_length=1, max_length=100)
    interview_type: InterviewType
    scenario_or_context: Optional[str] = Field(None, max_length=2000)
    number_of_questions: Optional[int] = Field(None, ge=1, le=20, description="Fixed count: 3 for test, 10 for full")


# ---------- AI preparation phase ----------
class InterviewPlanResponse(BaseModel):
    plan_id: str
    difficulty_progression: List[str]
    evaluation_criteria: List[str]
    estimated_questions: int
    message: str


# ---------- Session ----------
class InterviewSessionCreate(BaseModel):
    setup: InterviewSetupCreate
    user_id: UUID  # set from auth


class InterviewSessionResponse(BaseModel):
    id: UUID
    user_id: UUID
    job_role: str
    company_type: str
    experience_level: str
    interview_type: str
    scenario_or_context: Optional[str] = None
    status: str
    overall_score: Optional[float] = None
    readiness_level: Optional[str] = None
    estimated_questions: Optional[int] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True




# ---------- Questions ----------
class InterviewQuestionCreate(BaseModel):
    session_id: UUID
    question_text: str
    order_index: int
    stage: str = Field(..., max_length=100)
    difficulty: Optional[str] = None


class InterviewQuestionResponse(BaseModel):
    id: UUID
    session_id: UUID
    question_text: str
    order_index: int
    stage: str
    difficulty: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ---------- Answers ----------
class InterviewAnswerCreate(BaseModel):
    question_id: UUID
    answer_text: str = Field(..., min_length=1)
    is_voice: bool = False


class InterviewAnswerResponse(BaseModel):
    id: UUID
    question_id: UUID
    answer_text: str
    is_voice: bool
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ---------- Per-answer evaluation (real-time) ----------
class AnswerEvaluationCreate(BaseModel):
    answer_id: UUID
    question_text: str
    answer_text: str


class AnswerEvaluationResponse(BaseModel):
    score_clarity: float
    score_correctness: float
    score_confidence: float
    feedback_short: str
    correct_answer: Optional[str] = None  # Ideal/correct answer for learning
    follow_up_question: Optional[str] = None
    should_continue: bool = True


# ---------- Final evaluation ----------
class FinalEvaluationResponse(BaseModel):
    overall_score: float
    strengths: List[str]
    weaknesses: List[str]
    improvement_advice: List[str]
    readiness_level: str
    practical_tips: List[str]
    summary: Optional[str] = None


class HistoryItem(BaseModel):
    order_index: int
    question_id: str
    question_text: str
    answer_text: str
    feedback_text: Optional[str] = None
    correct_answer: Optional[str] = None
    clarity: Optional[float] = None
    correctness: Optional[float] = None
    confidence: Optional[float] = None


class FinalEvaluationWithDetail(FinalEvaluationResponse):
    question_answer_feedback: List[dict] = []


# ---------- Interview scores (stored) ----------
class InterviewScoreCreate(BaseModel):
    session_id: UUID
    answer_id: Optional[UUID] = None
    score_type: str  # "per_answer" | "final"
    clarity: Optional[float] = None
    correctness: Optional[float] = None
    confidence: Optional[float] = None
    overall: Optional[float] = None
    feedback_text: Optional[str] = None
    metadata_: Optional[dict] = None


class InterviewScoreResponse(BaseModel):
    id: UUID
    session_id: UUID
    answer_id: Optional[UUID] = None
    score_type: str
    clarity: Optional[float] = None
    correctness: Optional[float] = None
    confidence: Optional[float] = None
    overall: Optional[float] = None
    feedback_text: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ---------- User feedback (on system) ----------
class UserFeedbackCreate(BaseModel):
    session_id: Optional[UUID] = None
    rating: int = Field(..., ge=1, le=5)
    comment: Optional[str] = Field(None, max_length=2000)


class UserFeedbackResponse(BaseModel):
    id: UUID
    user_id: UUID
    session_id: Optional[UUID] = None
    rating: int
    comment: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True
