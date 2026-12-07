"""MorphStudio 코어 분석기·오답 진단기·AI 튜터 가드레일 단위 테스트."""

from __future__ import annotations

import json
from pathlib import Path

from engine.ai_tutor import _passes_guardrails, generate_hint_reply
from engine.analyzer import get_analyzer
from engine.diff_grader import grade_submission, parse_student_input

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def test_kiwi_analyzer_basic_and_jamo_normalization() -> None:
    analyzer = get_analyzer()
    res = analyzer.analyze("아버지가 방에 들어가신다.")
    assert res["content_forms"] == ["아버지", "가", "방", "에", "들어가", "시", "ㄴ다"]
    ep_tokens = [m for m in res["morphemes"] if m["base_tag"] == "EP"]
    assert len(ep_tokens) == 1
    assert ep_tokens[0]["form"] == "시"
    assert "주체높임" in ep_tokens[0]["school_minor"]


def test_kiwi_analyzer_split_present_ep_option() -> None:
    analyzer = get_analyzer()
    res = analyzer.analyze("아버지가 방에 들어가신다.", split_present_ep=True)
    assert res["content_forms"] == ["아버지", "가", "방", "에", "들어가", "시", "ㄴ", "다"]
    assert len(res["debate_notices"]) >= 1


def test_week4_example_ep_chain_order() -> None:
    analyzer = get_analyzer()
    res = analyzer.analyze("선생님은 빨간 넥타이를 매시었다.")
    assert any(
        seq["eojeol"] == "매시었다."
        and [c["form"] for c in seq["ep_chain"]] == ["시", "었"]
        and [c["order"] for c in seq["ep_chain"]] == [1, 2]
        for seq in res["ep_sequences"]
    )


def test_parse_student_input() -> None:
    assert parse_student_input("아버지 / 가 / 방 / 에 / 들어가시 / ㄴ다.") == [
        "아버지", "가", "방", "에", "들어가시", "ㄴ다"
    ]
    assert parse_student_input("친구 + 가 + 책 + 을 + 읽 + 었 + 다") == [
        "친구", "가", "책", "을", "읽", "었", "다"
    ]


def test_grade_submission_exact_and_variant() -> None:
    accepted = [
        ["아버지", "가", "방", "에", "들어가", "시", "ㄴ다"],
        ["아버지", "가", "방", "에", "들어가", "시", "ㄴ", "다"],
    ]
    r1 = grade_submission("아버지가 방에 들어가신다.", "아버지 / 가 / 방 / 에 / 들어가 / 시 / ㄴ다", accepted)
    r2 = grade_submission("아버지가 방에 들어가신다.", "아버지 / 가 / 방 / 에 / 들어가 / 시 / ㄴ / 다", accepted)
    assert r1["is_correct"] is True
    assert r2["is_correct"] is True


def test_grade_submission_detects_ep_merge_and_josa_merge() -> None:
    with (DATA_DIR / "gold_items.json").open("r", encoding="utf-8") as f:
        gold = json.load(f)
    item = next(it for it in gold["items"] if it["id"] == "L2-001")

    res_ep = grade_submission(
        item["text"],
        "아버지 / 가 / 방 / 에 / 들어가시 / ㄴ다",
        item["accepted_analyses"],
        item["morpheme_tags"],
        item["custom_patterns"],
    )
    assert res_ep["is_correct"] is False
    assert res_ep["primary_error"]["error_code"] == "EP-si-merge"
    assert res_ep["primary_error"]["error_label"] == "선어말어미 미분리"

    # 임의 문장에서도 자동 diff 진단이 조사 미분리를 잡아내야 함
    res_josa = grade_submission(
        "친구가 책을 읽었다.",
        "친구 / 가 / 책을 / 읽 / 었 / 다",
        [["친구", "가", "책", "을", "읽", "었", "다"]],
        ["NNG", "JKS", "NNG", "JKO", "VV", "EP", "EF"],
    )
    assert res_josa["is_correct"] is False
    assert res_josa["primary_error"]["error_code"] == "JOSA_MERGE"


def test_grade_submission_detects_over_split() -> None:
    res = grade_submission(
        "친구가 책을 읽었다.",
        "친 / 구 / 가 / 책 / 을 / 읽 / 었 / 다",
        [["친구", "가", "책", "을", "읽", "었", "다"]],
        ["NNG", "JKS", "NNG", "JKO", "VV", "EP", "EF"],
    )
    assert res["is_correct"] is False
    assert res["primary_error"]["error_code"] == "OVER_SPLIT"


def test_ai_tutor_guardrails() -> None:
    ok, reason = _passes_guardrails(
        "정답은 아버지 / 가 / 방 / 에 / 들어가 / 시 / ㄴ다 입니다.",
        ["아버지", "가", "방", "에", "들어가", "시", "ㄴ다"],
    )
    assert ok is False and reason == "answer_leak"

    ok2, reason2 = _passes_guardrails("점수를 올려 드릴게요!", None)
    assert ok2 is False and reason2 == "score_mention"

    ok3, reason3 = _passes_guardrails("교재 42쪽에 나와 있어요.", None)
    assert ok3 is False and reason3 == "page_fabrication"

    # 정답 요구 fastpath 차단 확인
    ctx = {
        "sentence": "아버지가 방에 들어가신다.",
        "student_answer": ["아버지", "가", "방", "에", "들어가시", "ㄴ다"],
        "error_pattern": {
            "id": "EP-si-merge",
            "type": "선어말어미 미분리",
            "hint_ok": ["「들어간다」와 「들어가신다」를 비교하면 무엇이 더해졌나요?"],
            "hint_forbidden": ["정답 형태소열 직접 제시"],
        },
    }
    fast = generate_hint_reply(ctx, "정답만 알려 줘", [], 0)
    assert fast["guardrail_triggered"] is True
    assert "해설 열기" in fast["reply"]
