import io
import os
import re
import uuid
from typing import Annotated, Protocol, cast

import pdfplumber
from fastapi import APIRouter, File, Header, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field

import database as db
from interview import Question, Questions
from llm import call_json
from ml_service import load_processor
from persistence import owner

router = APIRouter(prefix="/resume")


class Support(BaseModel):
    skill: str = Field(max_length=100)
    line: str = Field(max_length=1000)


class MatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    score: float | None = Field(default=None, ge=0, le=100)
    matched_skills: list[str] = Field(max_length=100)
    missing_skills: list[str] = Field(max_length=100)
    supporting_lines: list[Support] = Field(max_length=100)


class ResumeMatcher(Protocol):
    def __call__(self, resume_text: str, jd_text: str) -> dict: ...


class ResumeInput(BaseModel):
    resume_text: str = Field(min_length=20, max_length=30000)
    jd_text: str = Field(min_length=10, max_length=15000)
    save: bool = False
    allow_llm: bool = False


@router.post("/extract")
def extract_resume(file: Annotated[UploadFile, File()]):
    try:
        if file.content_type != "application/pdf":
            raise HTTPException(415, "Upload a PDF resume.")
        data = file.file.read(5 * 1024 * 1024 + 1)
        if len(data) > 5 * 1024 * 1024:
            raise HTTPException(413, "Resume PDF must be at most 5 MiB.")
        if not data.startswith(b"%PDF-"):
            raise HTTPException(422, "This file is not a valid PDF.")
        try:
            with pdfplumber.open(io.BytesIO(data)) as document:
                if len(document.pages) > 15:
                    raise HTTPException(413, "Use a resume with at most 15 pages.")
                text = "\n".join(page.extract_text() or "" for page in document.pages).strip()
        except HTTPException:
            raise
        except Exception as error:
            raise HTTPException(422, "Could not read this PDF. Check for password protection or paste the text instead.") from error
        if not text:
            raise HTTPException(422, "No text found. Scanned PDFs need OCR; paste editable resume text instead.")
        if len(text) > 30000:
            raise HTTPException(413, "Resume text exceeds 30,000 characters. Use a shorter document.")
        return {"text": text, "stored": False, "source": "local_pdfplumber"}
    finally:
        file.file.close()


def match_resume(resume_text: str, jd_text: str):
    try:
        function = cast(ResumeMatcher, load_processor(os.getenv("RESUME_MATCHER", "ml.api:match")))
        result = MatchResult.model_validate(function(resume_text, jd_text))
        if any(support.line not in resume_text for support in result.supporting_lines):
            raise ValueError("Matcher evidence is not present in the resume")
        return result, "member_a_matcher", None
    except Exception:
        skills = ["python", "sql", "excel", "power bi", "tableau", "javascript", "typescript", "react", "fastapi", "docker", "kubernetes", "communication", "leadership", "machine learning", "data analysis", "git", "java", "testing", "statistics", "aws"]
        found = lambda text, skill: re.search(r"(?<!\w)" + re.escape(skill) + r"(?!\w)", text, re.IGNORECASE) is not None
        required = [skill for skill in skills if found(jd_text, skill)]
        matched = [skill for skill in required if found(resume_text, skill)]
        lines = [Support(skill=skill, line=next(line for line in resume_text.splitlines() if found(line, skill))[:1000]) for skill in matched]
        coverage = round(100 * len(matched) / len(required), 1) if required else None
        return MatchResult(score=None, matched_skills=matched, missing_skills=[skill for skill in required if skill not in matched], supporting_lines=lines), "keyword_fallback", coverage


@router.post("/prepare")
def prepare_resume(body: ResumeInput, x_user_id: str | None = Header(default=None)):
    user_id = owner(x_user_id)
    result, source, coverage = match_resume(body.resume_text, body.jd_text)
    lines = [line.strip() for line in body.resume_text.splitlines() if line.strip()]
    excerpts = [line[:160] for line in lines[:3]]
    while len(excerpts) < 3:
        excerpts.append(excerpts[-1])
    prompts = [
        f'Your resume says "{excerpts[0]}". Explain your specific contribution and its outcome.',
        f'You wrote "{excerpts[1]}". What challenge did you encounter and how did you respond?',
        f'Using "{excerpts[2]}" as an example, explain a technical trade-off you made.',
        f'This role asks for {result.missing_skills[0] if result.missing_skills else "clear communication"}. How would you demonstrate or develop that skill?',
        f'How does your experience in "{excerpts[0]}" prepare you for this job description?',
    ]
    questions = [Question(id=f"resume-{index}", question_text=text, target_skill="structure" if index < 3 else "relevance", difficulty=2, category="resume") for index, text in enumerate(prompts)]
    question_source = "grounded_local_fallback"
    if body.allow_llm:
        generated = call_json("Generate five interview questions quoting actual resume excerpts and probing missing skills", {"resume": body.resume_text, "job_description": body.jd_text, "missing_skills": result.missing_skills}, Questions)
        if generated and len(generated.questions) == 5 and all(any(excerpt[:30] in question.question_text for excerpt in excerpts) or any(skill in question.question_text.lower() for skill in result.missing_skills) for question in generated.questions):
            questions, question_source = generated.questions, "llm_grounded_questions"
    if body.save:
        with db.connection() as connection:
            if connection.get(db.User, user_id) is None:
                connection.add(db.User(id=user_id)); connection.flush()
            connection.add(db.SavedResume(id=str(uuid.uuid4()), user_id=user_id, resume_text=body.resume_text, job_text=body.jd_text))
            connection.commit()
    return {"match": result, "matcher_source": source, "keyword_coverage_percent": coverage,
            "questions": questions, "question_source": question_source, "resume_stored": body.save,
            "notice": "Keyword coverage is not Member A's trained match score." if source == "keyword_fallback" else "Member A matcher output validated against the handoff schema."}
