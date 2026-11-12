"""CPU-friendly resume to job-description matching with skill evidence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import spacy
from spacy.matcher import PhraseMatcher

from ml.features.text_similarity import cosine_similarity

ML_DIR = Path(__file__).resolve().parents[1]
SKILLS_PATH = ML_DIR / "data" / "skills_catalog.json"
WEIGHTS_PATH = ML_DIR / "config" / "relevance_weights.json"
_MATCHER: PhraseMatcher | None = None
_NLP: Any = None
_SKILL_CATEGORIES: dict[str, list[str]] | None = None


def _load_matcher() -> tuple[Any, PhraseMatcher, dict[str, list[str]]]:
    global _MATCHER, _NLP, _SKILL_CATEGORIES
    if _MATCHER is None:
        with SKILLS_PATH.open("r", encoding="utf-8") as source:
            catalog = json.load(source)
        _NLP = spacy.blank("en")
        _MATCHER = PhraseMatcher(_NLP.vocab, attr="LOWER")
        _SKILL_CATEGORIES = catalog["categories"]
        for skills in _SKILL_CATEGORIES.values():
            for skill in skills:
                _MATCHER.add(skill, [_NLP.make_doc(skill)])
    assert _SKILL_CATEGORIES is not None
    return _NLP, _MATCHER, _SKILL_CATEGORIES


def _find_skills(text: str) -> tuple[set[str], dict[str, list[str]]]:
    nlp, matcher, categories = _load_matcher()
    doc = nlp(text)
    found: set[str] = set()
    evidence: dict[str, list[str]] = {}
    lines = text.splitlines(keepends=True) or [text]
    offsets: list[tuple[int, int, str]] = []
    cursor = 0
    for raw_line in lines:
        line = raw_line.rstrip("\r\n")
        offsets.append((cursor, cursor + len(line), line.strip()))
        cursor += len(raw_line)
    for match_id, start_token, end_token in matcher(doc):
        skill = doc.vocab.strings[match_id]
        # A skill can be repeated; retain each distinct supporting resume line.
        found.add(skill)
        span = doc[start_token:end_token]
        for line_start, line_end, line in offsets:
            if span.start_char < line_end and span.end_char > line_start and line:
                evidence.setdefault(skill, [])
                if line not in evidence[skill]:
                    evidence[skill].append(line)
    return found, evidence


def match(resume_text: str, jd_text: str) -> dict[str, Any]:
    """Return match score, matched/missing skills, and resume evidence lines."""
    if not isinstance(resume_text, str) or not resume_text.strip():
        raise ValueError("resume_text must be a non-empty string")
    if not isinstance(jd_text, str) or not jd_text.strip():
        raise ValueError("jd_text must be a non-empty string")
    resume_skills, resume_evidence = _find_skills(resume_text)
    jd_skills, _ = _find_skills(jd_text)
    matched = sorted(resume_skills & jd_skills, key=str.casefold)
    missing = sorted(jd_skills - resume_skills, key=str.casefold)
    coverage = len(matched) / len(jd_skills) if jd_skills else 0.0
    similarity = cosine_similarity(resume_text, jd_text)
    embedding_score = min(100.0, max(0.0, similarity * 100.0))
    with WEIGHTS_PATH.open("r", encoding="utf-8") as source:
        weights = json.load(source)["resume_match"]
    embedding_weight = max(0.0, float(weights["embedding_weight"]))
    coverage_weight = max(0.0, float(weights["skills_coverage_weight"]))
    total_weight = embedding_weight + coverage_weight
    if total_weight <= 0:
        raise ValueError("Resume match weights must sum to a positive value")
    score = (embedding_score * embedding_weight + coverage * 100.0 * coverage_weight) / total_weight
    return {
        "match_score": round(min(100.0, max(0.0, float(score))), 2),
        "matched_skills": matched,
        "missing_skills": missing,
        "skill_evidence": [
            {"skill": skill, "resume_lines": resume_evidence.get(skill, [])}
            for skill in matched
        ],
        "embedding_similarity": round(float(similarity), 4),
        "jd_skill_coverage": round(coverage, 4),
    }


__all__ = ["match"]
