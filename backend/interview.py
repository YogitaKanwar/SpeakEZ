import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from llm import call_json
from content_feedback import ContentFeedback, Structure
from relevance_rubric import assess_relevance

router = APIRouter(prefix="/interview")


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=100)
    question_text: str = Field(min_length=5, max_length=1500)
    target_skill: str = Field(min_length=1, max_length=80)
    difficulty: int = Field(ge=1, le=5)
    category: str = Field(max_length=80)


class Questions(BaseModel):
    questions: list[Question] = Field(min_length=1, max_length=12)


class QuestionInput(BaseModel):
    role: str = Field(default="", max_length=100)
    difficulty: int = Field(default=2, ge=1, le=5)
    count: int = Field(default=1, ge=1, le=6)
    target_skill: str = Field(default="", max_length=80)


class FollowupInput(BaseModel):
    question_text: str = Field(max_length=1500)
    transcript: str = Field(default="", max_length=20000)
    difficulty: int = Field(default=2, ge=1, le=5)


class StructureInput(BaseModel):
    transcript: str = Field(default="", max_length=20000)
    question_text: str = Field(default="", max_length=1500)
    allow_llm: bool = False


# Existing bank schema uses target_skill, the frontend's equivalent of skill.
# Keep the file and its metadata intact; selection stays in its existing owner.
QUESTION_BANK_SKILLS = frozenset({"self_introduction", "fluency", "structure", "relevance", "delivery"})


def load_question_bank(path: Path | None = None) -> list[Question]:
    raw = json.loads((path or Path(__file__).with_name("questions.json")).read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError("Question bank must be a nonempty list.")
    bank = [Question.model_validate(item, strict=True) for item in raw]
    if any(question.target_skill not in QUESTION_BANK_SKILLS for question in bank):
        raise ValueError("Question bank contains an unsupported target_skill.")
    return bank


def bank_questions(body: QuestionInput) -> list[Question]:
    bank = load_question_bank()
    candidates = sorted(bank, key=lambda question: (question.target_skill != body.target_skill if body.target_skill else False, abs(question.difficulty - body.difficulty), question.id))
    selected = []
    seen = set()
    for question in candidates:
        # Each level has comparable questions; don't repeat a template within one interview.
        template = question.id.split("-")[0]
        if template in seen:
            continue
        seen.add(template)
        text = question.question_text
        if body.role.strip():
            text += f" Relate your answer to the {body.role.strip()} role."
        selected.append(question.model_copy(update={"question_text": text, "difficulty": body.difficulty}))
        if len(selected) == body.count:
            break
    return selected


@router.post("/questions")
def questions(body: QuestionInput):
    generated = call_json("Generate the requested number of role-appropriate interview questions", body.model_dump(), Questions)
    if generated and len(generated.questions) == body.count:
        return {"questions": generated.questions, "source": "llm", "notice": "Generated questions; no trained communication scores."}
    return {"questions": bank_questions(body), "source": "local_question_bank", "notice": "Local question bank fallback; API is absent or unavailable."}


@router.post("/followup")
def followup(body: FollowupInput):
    generated = call_json("Generate exactly one follow-up grounded in the previous answer", body.model_dump(), Questions)
    if generated and len(generated.questions) == 1:
        return {"question": generated.questions[0], "source": "llm"}
    excerpt = body.transcript.strip().replace("\n", " ")[:120]
    text = f'You mentioned "{excerpt}". What specific action did you take, and what changed?' if excerpt else "Could you give a concrete example to support your answer, including your action and the result?"
    return {"question": Question(id="local-followup", question_text=text, target_skill="structure", difficulty=body.difficulty, category="followup"), "source": "local_question_bank"}


@router.post("/structure", response_model=ContentFeedback)
def structure(body: StructureInput):
    if not body.transcript.strip():
        return {"source": "unavailable", "prep": [], "star": [], "score": None,
                "relevance_rubric_score": None, "relevance_rubric_reason": None,
                "reasons": ["No transcript is available. No structure score was invented."]}
    task = "Evaluate PREP and STAR with short exact transcript quotes as evidence."
    assessed = call_json(task, body.model_dump(exclude={"allow_llm"}), Structure) if body.allow_llm else None
    rubric = assess_relevance(body.question_text, body.transcript) if body.allow_llm else None
    rubric_fields = {"relevance_rubric_score": rubric.score if rubric else None,
                     "relevance_rubric_reason": rubric.reason if rubric else None}
    if assessed:
        for check in assessed.prep + assessed.star:
            if check.evidence and check.evidence not in body.transcript:
                assessed = None
                break
    if assessed:
        return {"source": "llm_assessment", **assessed.model_dump(), **rubric_fields}
    # Keyword cues are deliberately only a checklist, never an invented numerical score.
    text = body.transcript.lower()
    def checks(mapping):
        return [{"name": name, "present": any(cue in text for cue in cues), "evidence": "Heuristic cue only; review the transcript."} for name, cues in mapping]
    return {"source": "llm_assessment" if rubric else "heuristic_checklist", "score": None,
            **rubric_fields,
            "prep": checks([("Point", ["i believe", "my view", "i think"]), ("Reason", ["because", "reason"]), ("Example", ["for example", "instance"]), ("Point restated", ["therefore", "in summary"])]),
            "star": checks([("Situation", ["when", "during"]), ("Task", ["needed", "goal", "task"]), ("Action", ["i built", "i led", "i created", "i implemented"]), ("Result", ["result", "reduced", "improved"])]),
            "reasons": ["Local keyword checklist only; not a trained structure model or a measured score."]}
