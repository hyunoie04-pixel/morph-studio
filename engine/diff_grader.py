"""학생 형태소 분리 답안 자동 채점 및 오답 유형 진단 엔진."""

from __future__ import annotations

import difflib
import re
from typing import Any

EP_FORMS = {"시", "으시", "었", "았", "였", "겠", "는", "ㄴ", "옵", "더", "느", "리"}
JOSA_TAGS = {"JKS", "JKC", "JKG", "JKO", "JKB", "JKV", "JKQ", "JX", "JC", "VCP"}
VERB_TAGS = {"VV", "VA", "VX", "VCN"}
EOMI_TAGS = {"EF", "EC", "ETN", "ETM"}
AFFIX_TAGS = {"XPN", "XSN", "XSV", "XSA", "XSM", "XR"}
PUNCT_RE = re.compile(r"^[.,?!~\"'()\[\]「」『』·…]+|[.,?!~\"'()\[\]「」『』·…]+$")


def parse_student_input(raw: str) -> list[str]:
    """슬래시(/), 플러스(+), 파이프(|) 등으로 구분된 학생 입력을 토큰 배열로 정규화한다."""
    if not raw or not raw.strip():
        return []
    parts = re.split(r"[/|+,\n]+", raw)
    tokens: list[str] = []
    for part in parts:
        cleaned = part.strip()
        if not cleaned:
            continue
        # 끝에 붙은 문장부호만 제거 (단, 형태소 기호 '-'는 제거)
        cleaned = cleaned.strip("-")
        cleaned = PUNCT_RE.sub("", cleaned).strip()
        if cleaned:
            tokens.append(cleaned)
    return tokens


from engine.analyzer import normalize_jamo


def _normalize_for_compare(tok: str) -> str:
    return normalize_jamo(tok.strip().strip("-"))


def _similarity(a: list[str], b: list[str]) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


def _build_hint(error_code: str, student_chunk: str, target_tags: list[str], eojeol_hint: str) -> list[str]:
    """정답 형태소열을 노출하지 않는 소크라테스식 질문형 힌트를 생성한다."""
    if error_code == "EP_MERGE":
        return [
            f"「{student_chunk}」 안에 높임이나 시제를 나타내는 요소가 함께 묶여 있을 수도 있어요. 기본형과 나란히 비교해 볼까요?",
            f"「{student_chunk}」에서 어간과 시제·높임 표시를 따로 떼어 볼 수 있을까요?",
        ]
    if error_code == "JOSA_MERGE":
        return [
            f"「{student_chunk}」에서 대상(이름)을 가리키는 부분과 문법적 관계를 나타내는 부분을 나눌 수 있을까요?",
            f"「{student_chunk}」 뒤에 붙은 말을 빼고 단독으로 써 보면 무엇이 달라지나요?",
        ]
    if error_code == "EOMI_MERGE":
        return [
            f"「{student_chunk}」을 다른 말로 활용(예: '-고', '-니', '-어')해 보면 변하지 않는 부분과 변하는 부분이 어떻게 나뉘나요?",
            f"「{student_chunk}」에서 중심 뜻을 지닌 어간과 끝맺음·연결을 맡은 어미를 분리해 볼까요?",
        ]
    if error_code == "AFFIX_MERGE":
        return [
            f"「{student_chunk}」 안에 중심 뜻(어근)에 덧붙어 새 단어나 품사를 만드는 요소가 숨어 있을 수도 있어요. 어디서 끊길까요?",
            f"「{student_chunk}」에서 뜻을 더해 주는 접사 부분을 따로 떼어 볼 수 있을까요?",
        ]
    if error_code == "BASE_FORM_MISS":
        return [
            f"「{student_chunk}」은 발음·표기 과정에서 줄어들거나 형태가 바뀌었을 수도 있어요. 원래 형태(기본형)로 되돌려 적어 볼까요?",
            f"「{student_chunk}」의 활용 전 원래 어간과 결합한 어미를 각각 떠올려 볼까요?",
        ]
    if error_code == "OVER_SPLIT":
        return [
            f"「{student_chunk}」을 더 이상 나누면 원래 뜻이 사라지지는 않나요? 뜻을 가진 가장 작은 단위인지 확인해 볼까요?",
            f"「{student_chunk}」은 하나의 덩어리로 묶어야 하는 단일 형태소일 수도 있어요.",
        ]
    return [
        f"「{student_chunk}」 부분을 어떤 기준으로 나누셨는지 조금 더 살펴볼까요?",
        "어절 안에서 자립해 쓰이는 말과 문법적 기능을 하는 말을 먼저 구분해 볼까요?",
    ]


def _classify_mismatch(
    stu_slice: list[str],
    tgt_slice: list[str],
    tgt_tags: list[str],
) -> tuple[str, str]:
    """불일치 구간을 보고 학교문법 오답 유형 코드를 판별한다."""
    stu_joined = "".join(stu_slice)
    tgt_joined = "".join(tgt_slice)

    # 1) 학생이 덜 쪼갠 경우 (병합 오류)
    if len(stu_slice) < len(tgt_slice):
        if "EP" in tgt_tags:
            return "EP_MERGE", "선어말어미 미분리"
        if any(t in JOSA_TAGS for t in tgt_tags):
            return "JOSA_MERGE", "조사 미분리"
        if any(t in AFFIX_TAGS for t in tgt_tags):
            return "AFFIX_MERGE", "접사·어근 미분리"
        if any(t in VERB_TAGS for t in tgt_tags) and any(t in EOMI_TAGS for t in tgt_tags):
            return "EOMI_MERGE", "어간·어말어미 미분리"
        # 축약·불규칙 때문에 글자 수/형태가 달라진 경우
        if stu_joined != tgt_joined:
            return "BASE_FORM_MISS", "불규칙·축약 원형 미복원"
        return "UNDER_SPLIT", "형태소 미분리"

    # 2) 학생이 과하게 쪼갠 경우 (과분리)
    if len(stu_slice) > len(tgt_slice) and stu_joined == tgt_joined:
        return "OVER_SPLIT", "단일 형태소 과분리"

    # 3) 길이는 같거나 비슷하지만 형태가 다름 -> 원형 복원 누락 / 선어말어미 혼동
    if "EP" in tgt_tags and any(ep in stu_joined for ep in ("셨", "었", "았", "였", "겠", "시")):
        return "BASE_FORM_MISS", "불규칙·축약 원형 미복원"
    if any(t in VERB_TAGS for t in tgt_tags):
        return "BASE_FORM_MISS", "용언 어간·어미 원형 미복원"
    if any(t in JOSA_TAGS for t in tgt_tags):
        return "JOSA_MISMATCH", "조사 분석 오류"

    return "GENERAL_MISMATCH", "형태소 경계·형태 오류"


def grade_submission(
    sentence: str,
    student_raw: str,
    accepted_analyses: list[list[str]],
    morpheme_tags: list[str] | None = None,
    custom_patterns: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """학생 답안을 결정론적으로 채점하고 오답 유형을 자동 진단한다.

    주의: 반환 객체 중 `ai_context`에는 정답 형태소열을 절대 포함하지 않는다.
    """
    student_tokens = parse_student_input(student_raw)
    if not student_tokens:
        return {
            "valid": False,
            "error": "형태소를 '/'로 구분해 입력해 주세요.",
        }

    norm_student = [_normalize_for_compare(t) for t in student_tokens]
    norm_accepted = [[_normalize_for_compare(t) for t in ans] for ans in accepted_analyses if ans]

    # 가장 가까운 허용 답안 선택
    best_idx = 0
    best_score = -1.0
    for i, cand in enumerate(norm_accepted):
        if norm_student == cand:
            best_idx = i
            best_score = 1.0
            break
        score = _similarity(norm_student, cand)
        if score > best_score:
            best_score = score
            best_idx = i

    target = norm_accepted[best_idx]
    is_correct = norm_student == target
    tags = morpheme_tags if (morpheme_tags and len(morpheme_tags) == len(target)) else ["UNK"] * len(target)

    if is_correct:
        return {
            "valid": True,
            "is_correct": True,
            "score_percent": 100,
            "student_tokens": norm_student,
            "matched_count": len(target),
            "target_count": len(target),
            "diagnostics": [],
            "primary_error": None,
            "feedback_message": "정확하게 나눴어요! 아래 [해설 열기]에서 문법 근거를 확인해 보세요.",
            "ai_context": None,
            "answer_reveal": target,
        }

    # 1) 문항에 미리 승인된 오답 패턴이 있으면 최우선 매칭 (교재 근거 힌트)
    diagnostics: list[dict[str, Any]] = []
    if custom_patterns:
        for pat in custom_patterns:
            match_token = pat.get("match_token")
            if match_token and match_token in norm_student:
                diagnostics.append(
                    {
                        "error_code": pat.get("id", "CUSTOM_PATTERN"),
                        "error_label": pat.get("type", "지정 오답 패턴"),
                        "student_chunk": match_token,
                        "hint_ok": pat.get("hint_ok", []),
                        "hint_forbidden": pat.get("hint_forbidden", ["정답 형태소열 직접 제시"]),
                        "source": "approved_pattern",
                    }
                )

    # 2) 시퀀스 diff 기반 자동 오답 유형 판별
    matcher = difflib.SequenceMatcher(None, norm_student, target)
    matched_count = sum(block.size for block in matcher.get_matching_blocks())

    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            continue
        stu_slice = norm_student[i1:i2]
        tgt_slice = target[j1:j2]
        tgt_tag_slice = tags[j1:j2]

        student_chunk = " / ".join(stu_slice) if stu_slice else "(누락된 구간)"
        if op == "insert":
            err_code, err_label = "MISSING_TOKEN", "형태소 누락"
        elif op == "delete":
            err_code, err_label = "EXTRA_TOKEN", "불필요한 형태소 추가"
        else:
            err_code, err_label = _classify_mismatch(stu_slice, tgt_slice, tgt_tag_slice)

        # 이미 custom_pattern으로 잡힌 chunk는 중복 추가하지 않음
        if any(d["student_chunk"] == student_chunk for d in diagnostics):
            continue

        diagnostics.append(
            {
                "error_code": err_code,
                "error_label": err_label,
                "student_chunk": student_chunk,
                "hint_ok": _build_hint(err_code, student_chunk, tgt_tag_slice, sentence),
                "hint_forbidden": ["정답 형태소열 직접 제시"],
                "source": "auto_diff",
            }
        )

    score_percent = round(best_score * 100)
    primary = diagnostics[0] if diagnostics else None

    # AI에 전달할 안전 컨텍스트 (정답 형태소열 절대 미포함)
    ai_context = (
        {
            "sentence": sentence,
            "student_answer": norm_student,
            "error_pattern": {
                "id": primary["error_code"],
                "type": primary["error_label"],
                "student_chunk": primary["student_chunk"],
                "hint_ok": primary["hint_ok"],
                "hint_forbidden": primary["hint_forbidden"],
            },
        }
        if primary
        else None
    )

    return {
        "valid": True,
        "is_correct": False,
        "score_percent": score_percent,
        "student_tokens": norm_student,
        "matched_count": matched_count,
        "target_count": len(target),
        "diagnostics": diagnostics,
        "primary_error": primary,
        "feedback_message": (
            f"「{primary['error_label']}」 유형이 감지되었어요. 마스코트의 질문 힌트를 보고 다시 도전해 볼까요?"
            if primary
            else "다시 한 번 형태소 경계를 확인해 보세요."
        ),
        "ai_context": ai_context,
        "answer_reveal": target,
    }
