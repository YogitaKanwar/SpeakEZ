import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import interview


def test_existing_bank_schema_is_validated_without_mutation():
    path = Path(interview.__file__).with_name("questions.json")
    before = path.read_bytes()
    raw = json.loads(before)
    bank = interview.load_question_bank()
    assert len(bank) == 60
    assert [question.model_dump() for question in bank] == raw
    assert all({"target_skill", "difficulty", "question_text"} <= question.keys() for question in raw)
    assert {question.target_skill for question in bank} == interview.QUESTION_BANK_SKILLS
    assert all(type(question.difficulty) is int and 1 <= question.difficulty <= 5 for question in bank)
    assert path.read_bytes() == before


@pytest.mark.parametrize("field", ["target_skill", "difficulty", "question_text"])
def test_missing_question_fields_are_rejected(tmp_path, field):
    question = interview.load_question_bank()[0].model_dump()
    del question[field]
    path = tmp_path / "invalid-bank.json"
    path.write_text(json.dumps([question]), encoding="utf-8")
    with pytest.raises(ValueError):
        interview.load_question_bank(path)


@pytest.mark.parametrize("changes", [
    {"target_skill": "unknown"}, {"target_skill": ""}, {"target_skill": None},
    {"question_text": ""}, {"question_text": 12}, {"question_text": None},
    *[{"difficulty": value} for value in [None, 0, 6, 2.5, True, "3", "NaN"]],
])
def test_invalid_question_fields_are_rejected(tmp_path, changes):
    question = {**interview.load_question_bank()[0].model_dump(), **changes}
    path = tmp_path / "invalid-bank.json"
    path.write_text(json.dumps([question]), encoding="utf-8")
    with pytest.raises(ValueError):
        interview.load_question_bank(path)


@pytest.mark.parametrize("contents", ["not json", "null", "{}", "[]"])
def test_invalid_question_bank_container_is_rejected(tmp_path, contents):
    path = tmp_path / "invalid-bank.json"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError):
        interview.load_question_bank(path)
