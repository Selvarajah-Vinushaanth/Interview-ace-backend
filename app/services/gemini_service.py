"""Gemini API: question generation, per-answer evaluation, final evaluation. No mocks."""
import json
import logging
import re
from typing import Any, Dict, List, Optional

import google.generativeai as genai

from app.config import get_settings
from app.schemas.interview import (
    AnswerEvaluationResponse,
    CompanyType,
    FinalEvaluationResponse,
    InterviewSetupCreate,
    InterviewType,
)

logger = logging.getLogger(__name__)


def _get_model():
    settings = get_settings()
    if not settings.gemini_api_key:
        raise ValueError("GEMINI_API_KEY is not set")
    genai.configure(api_key=settings.gemini_api_key)
    return genai.GenerativeModel("gemini-flash-latest")


def _parse_json_block(text: str) -> Optional[dict]:
    """Extract JSON from markdown code block or raw JSON in response."""
    if not text:
        return None
    # Try ```json ... ```
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if m:
        raw = m.group(1).strip()
    else:
        raw = text.strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # Find first { ... }
        start = raw.find("{")
        if start >= 0:
            depth = 0
            for i in range(start, len(raw)):
                if raw[i] == "{":
                    depth += 1
                elif raw[i] == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(raw[start : i + 1])
                        except json.JSONDecodeError:
                            break
        return None


def generate_interview_plan(setup: InterviewSetupCreate, user_name: Optional[str] = None) -> Dict[str, Any]:
    """Analyze role + scenario and return structured plan (difficulty progression, criteria, estimated count)."""
    model = _get_model()
    prompt = f"""You are an expert interview coach. Based on the following interview setup, produce a structured interview plan.

Interview setup:
- Job role: {setup.job_role}
- Company type: {setup.company_type.value}
- Experience level: {setup.experience_level}
- Interview type: {setup.interview_type.value}
- Scenario/context: {setup.scenario_or_context or "None"}

{f"Candidate name: {user_name}" if user_name else ""}

Respond with ONLY a valid JSON object (no markdown, no explanation) with these exact keys:
- "difficulty_progression": array of 3-5 short strings describing how difficulty will progress (e.g. ["Warm-up", "Core concepts", "Depth", "Scenario"])
- "evaluation_criteria": array of 4-6 criteria you will use to score answers (e.g. "Clarity", "Technical accuracy", "Structure")
- "estimated_questions": integer between 5 and 15
- "message": one short sentence to show the user (e.g. "Your Backend Engineer technical interview is ready.")
"""
    response = model.generate_content(prompt)
    if not response or not response.text:
        raise RuntimeError("Gemini returned empty response for interview plan")
    data = _parse_json_block(response.text)
    if not data:
        raise RuntimeError("Could not parse Gemini response as JSON for interview plan")
    return {
        "plan_id": "plan_1",
        "difficulty_progression": data.get("difficulty_progression", []),
        "evaluation_criteria": data.get("evaluation_criteria", []),
        "estimated_questions": int(data.get("estimated_questions", 8)),
        "message": data.get("message", "Your interview is ready."),
    }


def generate_next_question(
    setup: InterviewSetupCreate,
    session_id: str,
    asked_question_texts: List[str],
    order_index: int,
    stage: str,
    user_name: Optional[str] = None,
) -> str:
    """Generate the next interview question dynamically. Returns question text only."""
    model = _get_model()
    asked = "\n".join([f"- {q}" for q in asked_question_texts]) if asked_question_texts else "(none yet)"
    prompt = f"""You are the interviewer. Generate exactly ONE new interview question.

Context:
- Job role: {setup.job_role}
- Company type: {setup.company_type.value}
- Experience level: {setup.experience_level}
- Interview type: {setup.interview_type.value}
- Scenario: {setup.scenario_or_context or "General"}

Current stage: {stage}. Question number: {order_index + 1}.

Questions already asked (do not repeat):
{asked}

{f"Candidate: {user_name}" if user_name else ""}

Respond with ONLY the next question text, nothing else. No numbering, no "Question:", no quotes. One clear sentence or short paragraph."""

    response = model.generate_content(prompt)
    if not response or not response.text:
        raise RuntimeError("Gemini returned empty response for next question")
    return response.text.strip().strip('"').strip()


def evaluate_answer(question_text: str, answer_text: str) -> AnswerEvaluationResponse:
    """Score and short feedback for one answer. Returns structured evaluation."""
    model = _get_model()
    prompt = f"""You are an interview evaluator. Score this Q&A and give short feedback.

Question: {question_text}

Answer: {answer_text}

Respond with ONLY a valid JSON object (no markdown, no explanation) with these exact keys:
- "score_clarity": float 0-10
- "score_correctness": float 0-10
- "score_confidence": float 0-10
- "feedback_short": string, 1-3 sentences
- "correct_answer": string, a well-structured ideal/correct answer that demonstrates best practices (2-4 sentences or bullet points). This helps the candidate learn.
- "follow_up_question": string or null, optional follow-up only if needed to probe deeper
- "should_continue": boolean, true to continue to next question
"""

    response = model.generate_content(prompt)
    if not response or not response.text:
        raise RuntimeError("Gemini returned empty response for evaluation")
    data = _parse_json_block(response.text)
    if not data:
        raise RuntimeError("Could not parse Gemini evaluation response as JSON")
    return AnswerEvaluationResponse(
        score_clarity=float(data.get("score_clarity", 5.0)),
        score_correctness=float(data.get("score_correctness", 5.0)),
        score_confidence=float(data.get("score_confidence", 5.0)),
        feedback_short=str(data.get("feedback_short", "No feedback.")),
        correct_answer=data.get("correct_answer"),
        follow_up_question=data.get("follow_up_question"),
        should_continue=bool(data.get("should_continue", True)),
    )


def generate_final_evaluation(
    setup: InterviewSetupCreate,
    questions_and_answers: List[Dict[str, str]],
    per_answer_scores: List[Dict[str, Any]],
) -> FinalEvaluationResponse:
    """Overall score, strengths, weaknesses, advice, readiness, tips."""
    model = _get_model()
    qa_block = "\n".join(
        [f"Q: {x.get('question_text', '')}\nA: {x.get('answer_text', '')}" for x in questions_and_answers]
    )
    scores_block = json.dumps(per_answer_scores, indent=2)

    prompt = f"""You are an interview coach. Produce a final evaluation report.

Interview context:
- Job role: {setup.job_role}
- Company type: {setup.company_type.value}
- Experience level: {setup.experience_level}
- Interview type: {setup.interview_type.value}

Questions and answers:
{qa_block}

Per-answer scores (for reference):
{scores_block}

Respond with ONLY a valid JSON object (no markdown) with these exact keys:
- "overall_score": float 0-100
- "strengths": array of 3-5 short strings
- "weaknesses": array of 2-4 short strings
- "improvement_advice": array of 3-5 actionable advice strings
- "readiness_level": one of "Ready", "Nearly ready", "Needs practice", "Needs significant practice"
- "practical_tips": array of 3-5 short tips for real interviews
- "summary": one short paragraph
"""

    response = model.generate_content(prompt)
    if not response or not response.text:
        raise RuntimeError("Gemini returned empty response for final evaluation")
    data = _parse_json_block(response.text)
    if not data:
        raise RuntimeError("Could not parse Gemini final evaluation as JSON")
    return FinalEvaluationResponse(
        overall_score=float(data.get("overall_score", 50.0)),
        strengths=list(data.get("strengths", [])),
        weaknesses=list(data.get("weaknesses", [])),
        improvement_advice=list(data.get("improvement_advice", [])),
        readiness_level=str(data.get("readiness_level", "Needs practice")),
        practical_tips=list(data.get("practical_tips", [])),
        summary=data.get("summary"),
    )
