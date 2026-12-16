"""GitHub Pages 정적 배포용 Kiwi 사전 분석 데이터 번들 생성기."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from engine.analyzer import get_analyzer

DATA_DIR = BASE_DIR / "data"
OUT_PATH = BASE_DIR / "web" / "data" / "static_bundle.json"

EXTRA_SAMPLE_SENTENCES = [
    "영호는 신문을 보면서 밥을 먹는다.",
    "철호가 넥타이를 고쳐 매면서 나에게 인사를 했어요.",
    "잡으시었었겠사옵나이다.",
    "그 사람은 학생이다.",
    "책상 위에 사과가 있다.",
    "아이들이 안전하게 길을 건넜다.",
    "봄 바람",
]

PRECOMPUTED_VERIFICATIONS = {
    "할아버지께서 그 일을 하시었겠더구나.": {
        "ok": True,
        "model": "기준 문서 검증 스냅샷 (박재희 2024)",
        "document_count": 2,
        "verdict": "일부 차이(수정 권장)",
        "summary": "업로드된 기준 문서(박재희 2024, 구본관 외 2016 인용)에서는 해당 문장의 서술어를 '하 + 시 + 었 + 겠 + 더 + 구나'로 분절합니다. '더구나'를 단일 종결어미(EF)로 처리한 Kiwi 분석과 달리, 회상 선어말어미 '-더-'와 어말어미 '-구나'를 분리해 분석해야 합니다.",
        "criteria_morphemes": ["할아버지", "께서", "그", "일", "을", "하", "시", "었", "겠", "더", "구나"],
        "differences": [
            {
                "target": "하시었겠더구나.",
                "kiwi_view": "하(VV) + 시(EP) + 었(EP) + 겠(EP) + 더구나(EF)",
                "criteria_view": "하(용언 어간) + 시(주체높임 EP) + 었(과거 EP) + 겠(추측 EP) + 더(회상 EP) + 구나(종결어미)",
                "reason": "기준 문서(박재희 2024: 21-22) 및 한국민족문화대백과 「선어말어미」 기준에서 '-더-'는 회상을 나타내는 독립된 선어말어미로 분리합니다.",
            }
        ],
        "study_tip": "선어말어미 배열 순서 [주체높임(-시-) → 시제(-었-) → 추측(-겠-) → 회상(-더-)]를 떠올리면 '-더구나' 속 '-더-'를 놓치지 않을 수 있어요.",
        "citations": [
            {
                "title": "박재희(2024), 「국어 어미 체계에 대한 재고」, 『어문연구』 120",
                "snippet": "현행 학교문법 및 구본관 외(2016) 기준 선어말어미 배열 예시: '하-시-었-겠-더-구나' (주체높임·시제·추측·회상 선어말어미 연속 결합).",
            }
        ],
    },
    "선생님은 빨간 넥타이를 매시었다.": {
        "ok": True,
        "model": "기준 문서 검증 스냅샷 (수업 Week4)",
        "document_count": 2,
        "verdict": "기준 일치",
        "summary": "수업 Week4.pdf 원문 예문과 정확히 일치합니다. 서술어 '매시었다'에서 주체높임 선어말어미 '-시-'(순서 1)와 과거 시제 선어말어미 '-었-'(순서 2)이 어간 '매-' 및 종결어미 '-다'와 올바르게 분리되었습니다.",
        "criteria_morphemes": ["선생", "님", "은", "빨갛", "ㄴ", "넥타이", "를", "매", "시", "었", "다"],
        "differences": [],
        "study_tip": "형용사 '빨간'은 ㅎ 불규칙 활용이므로 어간 원형 '빨갛-'과 관형사형 전성어미 '-ㄴ'으로 복원하는 점을 함께 기억하세요.",
        "citations": [
            {
                "title": "국어문법 수업 Week4.pdf (분리적 선어말어미)",
                "snippet": "예문 '선생님은 빨간 넥타이를 매시었다 (매-시-었-다)': 1 주체높임 –시– → 2 시제 –었– 결합 순서.",
            }
        ],
    },
    "아버지가 방에 들어가신다.": {
        "ok": True,
        "model": "기준 문서 검증 스냅샷 (수업 Week4 · 박재희 2024)",
        "document_count": 2,
        "verdict": "학설·기준 분기",
        "summary": "주체높임 선어말어미 '-시-' 분리는 수업 Week4 기준과 일치합니다. 다만 종결부 '-ㄴ다'는 단일 종결어미로 두는 분석과 현재시제 선어말어미 '-ㄴ-' + '-다'로 나누는 분석이 있으며, 합성동사 '들어가-'도 '들- + -어 + 가-'로 세분할 수 있어 복수 허용 구간입니다.",
        "criteria_morphemes": ["아버지", "가", "방", "에", "들어가", "시", "ㄴ", "다"],
        "differences": [
            {
                "target": "들어가신다.",
                "kiwi_view": "들어가(VV) + 시(EP) + ㄴ다(EF)",
                "criteria_view": "들어가(어간) + 시(선어말어미) + ㄴ(현재시제 EP) + 다(종결어미) [복수 허용]",
                "reason": "상단 '현재시제 -는-/-ㄴ- 분리' 토글을 켜면 학교문법 세분 분석과 동일하게 표시됩니다.",
            }
        ],
        "study_tip": "합성동사와 현재시제 '-는-/-ㄴ-'은 교재·학설에 따라 분절 단위가 달라질 수 있으므로 기준을 통일해 적는 것이 중요해요.",
        "citations": [
            {
                "title": "김철희 외(2021), 「한국어 교육을 위한 형태소 분석기의 조건과 향후 과제」, 『새국어교육』 129",
                "snippet": "세종 태그 기반 분석기는 선어말어미·종결어미의 교육적 세부 기능을 단일 태그로 처리해 학습자 기준과 차이를 보일 수 있음.",
            }
        ],
    },
    "아이들이 길을 안전하게 건널 수 있도록 보살펴야 한다.": {
        "ok": True,
        "model": "기준 문서 검증 스냅샷 (김철희 외 2021)",
        "document_count": 2,
        "verdict": "기준 일치",
        "summary": "김철희 외(2021)에서 기존 규칙 기반 분석기 오류의 40% 이상이 집중된 연결어미('-게', '-도록', '-어야')와 의존명사('수')·보조용언('하-') 경계가 모두 정확히 분리되었습니다.",
        "criteria_morphemes": ["아이", "들", "이", "길", "을", "안전", "하", "게", "건너", "ㄹ", "수", "있", "도록", "보살피", "어야", "하", "ㄴ다"],
        "differences": [],
        "study_tip": "'보살펴야'는 '보살피- + -어야'의 모음 축약이므로 어간 원형 '보살피-'로 복원해 적어야 합니다.",
        "citations": [
            {
                "title": "김철희 외(2021), 『새국어교육』 129",
                "snippet": "대학생 텍스트 200편 검증에서 전체 오류의 40% 이상이 연결어미(25.16%)와 보조용언(15.6%)에서 발생.",
            }
        ],
    },
}


def main() -> None:
    analyzer = get_analyzer()
    with (DATA_DIR / "gold_items.json").open("r", encoding="utf-8") as f:
        gold = json.load(f)

    sentences: list[str] = []
    for it in gold.get("items", []):
        if it["text"] not in sentences:
            sentences.append(it["text"])
    for s in EXTRA_SAMPLE_SENTENCES:
        if s not in sentences:
            sentences.append(s)

    preanalyzed_default = {}
    preanalyzed_split = {}
    for s in sentences:
        preanalyzed_default[s] = analyzer.analyze(s, split_present_ep=False)
        preanalyzed_split[s] = analyzer.analyze(s, split_present_ep=True)

    bundle = {
        "levels": gold.get("levels", []),
        "items": gold.get("items", []),
        "notebook_source": analyzer._notebook_meta,
        "preanalyzed_default": preanalyzed_default,
        "preanalyzed_split": preanalyzed_split,
        "precomputed_verifications": PRECOMPUTED_VERIFICATIONS,
        "reference_docs": [
            {
                "display_name": "김철희외_2021_한국어교육을위한형태소분석기의조건과향후과제_새국어교육129.pdf",
                "size_kb": 482.5,
                "uploaded_at": "기준 문헌 반영",
                "synced_notebook": True,
            },
            {
                "display_name": "박재희_2024_국어어미체계에대한재고_어문연구120.pdf",
                "size_kb": 626.6,
                "uploaded_at": "기준 문헌 반영",
                "synced_notebook": True,
            },
        ],
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", encoding="utf-8") as f:
        json.dump(bundle, f, ensure_ascii=False, indent=2)
    print(f"WROTE_BUNDLE: {OUT_PATH} ({OUT_PATH.stat().st_size} bytes, {len(sentences)} sentences, {len(gold['items'])} items)")


if __name__ == "__main__":
    main()
