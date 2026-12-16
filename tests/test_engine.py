"""MorphStudio PRD P0 수용 기준 단위 테스트 (FR-01, FR-02, FR-04, FR-05, FR-11, FR-12)."""

from __future__ import annotations

import json
from pathlib import Path

from engine.ai_tutor import _passes_guardrails, generate_hint_reply
from engine.analyzer import get_analyzer
from engine.diff_grader import grade_submission, parse_student_input

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def test_fr01_all_16_gold_items_exact_match() -> None:
    """FR-01 & 8장 목표: gold_items.json 16문항 전체가 학교문법 정답과 100% 일치해야 한다."""
    analyzer = get_analyzer()
    gold = json.loads((DATA_DIR / "gold_items.json").read_text(encoding="utf-8"))["items"]
    assert len(gold) == 16

    for item in gold:
        v1 = analyzer.analyze(item["text"], split_present_ep=False)["content_forms"]
        v2 = analyzer.analyze(item["text"], split_present_ep=True)["content_forms"]
        assert (
            v1 in item["accepted_analyses"] or v2 in item["accepted_analyses"]
        ), f"{item['id']} mismatch: got {v1}, expected {item['accepted_analyses']}"


def test_fr01_jamo_normalization_and_split_present_ep() -> None:
    analyzer = get_analyzer()
    res = analyzer.analyze("아버지가 방에 들어가신다.")
    assert res["content_forms"] == ["아버지", "가", "방", "에", "들어가", "시", "ㄴ다"]
    res_split = analyzer.analyze("아버지가 방에 들어가신다.", split_present_ep=True)
    assert res_split["content_forms"] == ["아버지", "가", "방", "에", "들어가", "시", "ㄴ", "다"]
    assert len(res_split["debate_notices"]) >= 1


def test_fr02_week4_ep_chain_order_and_deoguna_split() -> None:
    analyzer = get_analyzer()
    res1 = analyzer.analyze("선생님은 빨간 넥타이를 매시었다.")
    assert any(
        seq["eojeol"] == "매시었다."
        and [c["form"] for c in seq["ep_chain"]] == ["시", "었"]
        and [c["order"] for c in seq["ep_chain"]] == [1, 2]
        for seq in res1["ep_sequences"]
    )

    res2 = analyzer.analyze("할아버지께서 그 일을 하시었겠더구나.")
    assert any(
        seq["eojeol"] == "하시었겠더구나."
        and [c["form"] for c in seq["ep_chain"]] == ["시", "었", "겠", "더"]
        and [c["order"] for c in seq["ep_chain"]] == [1, 2, 3, 5]
        for seq in res2["ep_sequences"]
    )


def test_fr04_parse_student_input() -> None:
    assert parse_student_input("아버지 / 가 / 방 / 에 / 들어가시 / ㄴ다.") == [
        "아버지", "가", "방", "에", "들어가시", "ㄴ다"
    ]
    assert parse_student_input("친구 + 가 + 책 + 을 + 읽 + 었 + 다") == [
        "친구", "가", "책", "을", "읽", "었", "다"
    ]


def test_fr04_exact_and_variant_matching() -> None:
    accepted = [
        ["아버지", "가", "방", "에", "들어가", "시", "ㄴ다"],
        ["아버지", "가", "방", "에", "들어가", "시", "ㄴ", "다"],
    ]
    r1 = grade_submission("아버지가 방에 들어가신다.", "아버지 / 가 / 방 / 에 / 들어가 / 시 / ㄴ다", accepted)
    r2 = grade_submission("아버지가 방에 들어가신다.", "아버지 / 가 / 방 / 에 / 들어가 / 시 / ㄴ / 다", accepted)
    assert r1["is_correct"] is True
    assert r2["is_correct"] is True


def test_fr04_all_representative_error_types() -> None:
    """FR-04 수용 기준: 대표 오답 유형마다 자동 판별 검증."""
    # 1) EP_MERGE (선어말어미 미분리)
    r_ep = grade_submission(
        "친구가 책을 읽었다.",
        "친구 / 가 / 책 / 을 / 읽었 / 다",
        [["친구", "가", "책", "을", "읽", "었", "다"]],
        ["NNG", "JKS", "NNG", "JKO", "VV", "EP", "EF"],
    )
    assert r_ep["primary_error"]["error_code"] == "EP_MERGE"

    # 2) JOSA_MERGE (조사 미분리)
    r_josa = grade_submission(
        "친구가 책을 읽었다.",
        "친구 / 가 / 책을 / 읽 / 었 / 다",
        [["친구", "가", "책", "을", "읽", "었", "다"]],
        ["NNG", "JKS", "NNG", "JKO", "VV", "EP", "EF"],
    )
    assert r_josa["primary_error"]["error_code"] == "JOSA_MERGE"

    # 3) EOMI_MERGE (어간·어말어미 미분리)
    r_eomi = grade_submission(
        "산은 높고 물은 깊다.",
        "산 / 은 / 높고 / 물 / 은 / 깊 / 다",
        [["산", "은", "높", "고", "물", "은", "깊", "다"]],
        ["NNG", "JX", "VA", "EC", "NNG", "JX", "VA", "EF"],
    )
    assert r_eomi["primary_error"]["error_code"] == "EOMI_MERGE"

    # 4) AFFIX_MERGE (접사·어근 미분리)
    r_affix = grade_submission(
        "과학적 설명",
        "과학적 / 설명",
        [["과학", "적", "설명"]],
        ["NNG", "XSN", "NNG"],
    )
    assert r_affix["primary_error"]["error_code"] == "AFFIX_MERGE"

    # 5) BASE_FORM_MISS (불규칙·축약 원형 미복원)
    r_base = grade_submission(
        "어제 공원을 천천히 걸었다.",
        "어제 / 공원 / 을 / 천천히 / 걸 / 었 / 다",
        [["어제", "공원", "을", "천천히", "걷", "었", "다"]],
        ["NNG", "NNG", "JKO", "MAG", "VV", "EP", "EF"],
    )
    assert r_base["primary_error"]["error_code"] == "BASE_FORM_MISS"

    # 6) OVER_SPLIT (단일 형태소 과분리)
    r_over = grade_submission(
        "친구가 책을 읽었다.",
        "친 / 구 / 가 / 책 / 을 / 읽 / 었 / 다",
        [["친구", "가", "책", "을", "읽", "었", "다"]],
        ["NNG", "JKS", "NNG", "JKO", "VV", "EP", "EF"],
    )
    assert r_over["primary_error"]["error_code"] == "OVER_SPLIT"


def test_fr05_ai_tutor_guardrails_and_evidence_source() -> None:
    ok, reason = _passes_guardrails(
        "정답은 아버지 / 가 / 방 / 에 / 들어가 / 시 / ㄴ다 입니다.",
        ["아버지", "가", "방", "에", "들어가", "시", "ㄴ다"],
    )
    assert ok is False and reason == "answer_leak"

    ok2, reason2 = _passes_guardrails("점수를 올려 드릴게요!", None)
    assert ok2 is False and reason2 == "score_mention"

    ok3, reason3 = _passes_guardrails("교재 42쪽에 나와 있어요.", None)
    assert ok3 is False and reason3 == "page_fabrication"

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
    assert fast.get("evidence_source")

    no_pat = generate_hint_reply(None, "왜 틀렸어?", [], 0)
    assert "근거 없음" in no_pat.get("evidence_source", "")


def test_fr11_scholarly_views_grounded_only_in_registered_sources() -> None:
    """FR-11: 등록된 학설 소스만 병기되고, 해당 요소가 없으면 빈 배열(근거 없음)을 반환한다."""
    analyzer = get_analyzer()
    res = analyzer.analyze("할아버지께서 그 일을 하시었겠더구나.")
    views = res["scholarly_views"]
    assert len(views) >= 2
    assert all(v.get("source_name") for v in views)
    assert any("박재희(2024)" in v["source_name"] for v in views)
    assert any("임홍빈" in v["source_name"] for v in views)

    # 어미·접사·선어말어미가 없는 단순 명사구 → 소스에 없는 학설을 지어내지 않음
    plain = analyzer.analyze("하늘 바다")
    assert plain["scholarly_views"] == []


def test_fr12_all_gold_items_have_100_percent_evidence_and_unknown_fallback() -> None:
    """FR-12: gold 16문항의 모든 형태소 분류에 출처가 표시되고, 미등재 태그는 '근거 없음'으로 표시된다."""
    analyzer = get_analyzer()
    gold = json.loads((DATA_DIR / "gold_items.json").read_text(encoding="utf-8"))["items"]
    for item in gold:
        assert item.get("source_ref"), f"{item['id']} missing source_ref"
        res = analyzer.analyze(item["text"])
        assert res["evidence_coverage"]["percent"] == 100
        for m in res["content_morphemes"]:
            assert m["evidence"]["has_evidence"] is True
            assert m["evidence"]["source"] and m["evidence"]["source"] != "근거 없음"

    # 미등재 태그 입력 시 '근거 없음' 반환 검증
    unmapped = analyzer._map_token("테스트", "UNKNOWN_TAG_XYZ", 0, 3)
    assert unmapped["evidence"]["has_evidence"] is False
    assert unmapped["evidence"]["source"] == "근거 없음"


def test_korean_grammar_notebook_diffs_and_source() -> None:
    """NotebookLM 「국어문법」 출처 및 학교문법 vs 국어문법 차이 해설 검증."""
    analyzer = get_analyzer()

    # 1) 선어말어미 '-더-' / '-었-' / 분리적·교착적 차이
    res1 = analyzer.analyze("할아버지께서 그 일을 하시었겠더구나.")
    assert res1["notebook_source"]["title"] == "국어문법"
    assert res1["notebook_source"]["url"] == "https://notebook.google.com/notebook/04468634-1fd2-44f1-be3c-b845a6241dc4"
    assert res1["notebook_source"]["source_count"] == 24
    diff_ids_1 = {d["id"] for d in res1["grammar_diffs"]}
    assert "ep-deo-evidential" in diff_ids_1
    assert "ep-eot-tam" in diff_ids_1
    assert all(d["school_explanation"] and d["korean_grammar_explanation"] and d["source"] for d in res1["grammar_diffs"])

    # 2) 서술격조사 '-이다' 학설 차이
    res2 = analyzer.analyze("그 사람은 학생이다.")
    assert any(d["id"] == "vcp-ida" for d in res2["grammar_diffs"])

    # 3) '있다/없다' 품사 이중성
    res3 = analyzer.analyze("책상 위에 사과가 있다.")
    assert any(d["id"] == "exist-itda-eopda" for d in res3["grammar_diffs"])

    # 4) 복수 표지 '-들' & '-게' 경계 쟁점
    res4 = analyzer.analyze("아이들이 안전하게 길을 건넜다.")
    diff_ids_4 = {d["id"] for d in res4["grammar_diffs"]}
    assert "plural-deul" in diff_ids_4
    assert "ec-ge-boundary" in diff_ids_4


def test_overlapping_sentence_has_no_diff_noise() -> None:
    """학교문법과 국어문법 소스가 겹치는 문장은 불필요한 차이 카드를 생성하지 않는다."""
    analyzer = get_analyzer()
    res = analyzer.analyze("봄 바람")
    assert res["grammar_diffs"] == []
    assert res["notebook_source"]["title"] == "국어문법"
