"""Kiwi 기반 한국어 형태소 분석기 + 학교문법 변환 계층."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from kiwipiepy import Kiwi

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PUNCT_TAGS = {"SF", "SP", "SS", "SSO", "SSC", "SE", "SO", "SW"}

# Kiwi는 받침 형태소를 유니코드 종성 자모(U+11A8~U+11C2)로 출력하므로 호환 자모(ㄴ, ㄹ, ㅁ, ㅂ 등)로 통일
_JONGSEONG_TO_COMPAT = {
    "\u11a8": "ㄱ", "\u11a9": "ㄲ", "\u11aa": "ㄳ", "\u11ab": "ㄴ", "\u11ac": "ㄵ",
    "\u11ad": "ㄶ", "\u11ae": "ㄷ", "\u11af": "ㄹ", "\u11b0": "ㄺ", "\u11b1": "ㄻ",
    "\u11b2": "ㄼ", "\u11b3": "ㄽ", "\u11b4": "ㄾ", "\u11b5": "ㄿ", "\u11b6": "ㅀ",
    "\u11b7": "ㅁ", "\u11b8": "ㅂ", "\u11b9": "ㅄ", "\u11ba": "ㅅ", "\u11bb": "ㅆ",
    "\u11bc": "ㅇ", "\u11bd": "ㅈ", "\u11be": "ㅊ", "\u11bf": "ㅋ", "\u11c0": "ㅌ",
    "\u11c1": "ㅍ", "\u11c2": "ㅎ",
    "\u1100": "ㄱ", "\u1101": "ㄲ", "\u1102": "ㄴ", "\u1103": "ㄷ", "\u1104": "ㄸ",
    "\u1105": "ㄹ", "\u1106": "ㅁ", "\u1107": "ㅂ", "\u1108": "ㅃ", "\u1109": "ㅅ",
    "\u110a": "ㅆ", "\u110b": "ㅇ", "\u110c": "ㅈ", "\u110d": "ㅉ", "\u110e": "ㅊ",
    "\u110f": "ㅋ", "\u1110": "ㅌ", "\u1111": "ㅍ", "\u1112": "ㅎ",
}
_JAMO_TRANS = str.maketrans(_JONGSEONG_TO_COMPAT)


def normalize_jamo(text: str) -> str:
    return text.translate(_JAMO_TRANS)


class SchoolMorphAnalyzer:
    """bab2min/kiwi(kiwipiepy) 결과를 학교문법·국어학 수업 기준으로 변환하는 분석기."""

    def __init__(self) -> None:
        self._kiwi = Kiwi()
        self.tag_map = self._load_json(DATA_DIR / "tag_map.json")
        self.override_rules = self._load_json(DATA_DIR / "override_rules.json")
        self._tag_info: dict[str, dict[str, str]] = self.tag_map.get("tags", {})
        self._ep_subtypes: dict[str, dict[str, Any]] = self.tag_map.get("ep_subtypes", {})
        self._split_ef_rules = {
            (r["pattern_form"], r["pattern_tag"]): r
            for r in self.override_rules.get("split_ef_to_ep_ef", [])
        }
        self._compound_notes: dict[str, str] = self.override_rules.get("compound_verb_notes", {})
        self._debate_tags: dict[str, str] = self.override_rules.get("school_debate_tags", {})

    @staticmethod
    def _load_json(path: Path) -> dict[str, Any]:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)

    def _map_token(self, form: str, tag: str, start: int, length: int, extra_note: str | None = None) -> dict[str, Any]:
        base_tag = tag.split("-")[0] if "-" in tag else tag
        info = self._tag_info.get(tag) or self._tag_info.get(base_tag) or {
            "school_major": "기타",
            "school_minor": tag,
            "color_key": "etc",
            "brief": "기타 형태소",
        }
        school_minor = info["school_minor"]
        ep_meta = None
        if base_tag == "EP" and form in self._ep_subtypes:
            ep_meta = self._ep_subtypes[form]
            school_minor = ep_meta["subtype"]

        notes: list[str] = []
        if extra_note:
            notes.append(extra_note)
        if ep_meta and ep_meta.get("note"):
            notes.append(ep_meta["note"])
        if base_tag in ("VV", "VA") and form in self._compound_notes:
            notes.append(self._compound_notes[form])
        if base_tag in self._debate_tags:
            notes.append(self._debate_tags[base_tag])

        return {
            "form": form,
            "kiwi_tag": tag,
            "base_tag": base_tag,
            "school_major": info["school_major"],
            "school_minor": school_minor,
            "color_key": info["color_key"],
            "brief": info["brief"],
            "ep_category": ep_meta["category"] if ep_meta else None,
            "ep_order": ep_meta["order"] if ep_meta else None,
            "notes": notes,
            "start": start,
            "len": length,
            "is_punct": base_tag in PUNCT_TAGS,
        }

    def analyze(self, text: str, split_present_ep: bool = False) -> dict[str, Any]:
        """문장을 어절·형태소 단위로 분석하고 학교문법 메타데이터를 부여한다."""
        cleaned = text.strip()
        if not cleaned:
            return {
                "text": "",
                "eojeols": [],
                "morphemes": [],
                "content_forms": [],
                "summary": {},
                "ep_sequences": [],
                "debate_notices": [],
            }

        raw_tokens = self._kiwi.tokenize(cleaned)

        # 어절 경계 계산
        eojeol_spans: list[tuple[int, int, str]] = [
            (m.start(), m.end(), m.group(0)) for m in re.finditer(r"\S+", cleaned)
        ]

        morphemes: list[dict[str, Any]] = []
        debate_notices: list[str] = []

        for tok in raw_tokens:
            norm_form = normalize_jamo(tok.form)
            rule = self._split_ef_rules.get((norm_form, tok.tag))
            if rule:
                if rule.get("debate_note") and rule["debate_note"] not in debate_notices:
                    debate_notices.append(rule["debate_note"])
                if split_present_ep:
                    for sub in rule["school_tokens"]:
                        morphemes.append(
                            self._map_token(
                                normalize_jamo(sub["form"]),
                                sub["tag"],
                                tok.start,
                                tok.len,
                                extra_note=sub.get("note"),
                            )
                        )
                    continue

            mapped = self._map_token(norm_form, tok.tag, tok.start, tok.len)
            morphemes.append(mapped)

        # 어절별 그룹핑
        eojeols: list[dict[str, Any]] = []
        ep_sequences: list[dict[str, Any]] = []

        for idx, (e_start, e_end, surface) in enumerate(eojeol_spans):
            e_morphs = [
                m for m in morphemes if m["start"] >= e_start and m["start"] < e_end
            ]
            # 선어말어미 결합 순서 체크 (수업 Week4 기준)
            eps = [m for m in e_morphs if m["base_tag"] == "EP"]
            if eps:
                ep_sequences.append(
                    {
                        "eojeol": surface,
                        "ep_chain": [
                            {
                                "form": ep["form"],
                                "minor": ep["school_minor"],
                                "category": ep["ep_category"],
                                "order": ep["ep_order"],
                            }
                            for ep in eps
                        ],
                    }
                )
            eojeols.append(
                {
                    "index": idx,
                    "surface": surface,
                    "morphemes": e_morphs,
                }
            )

        # 대분류 통계 (기호 제외)
        summary: dict[str, int] = {}
        content_forms: list[str] = []
        for m in morphemes:
            if not m["is_punct"]:
                content_forms.append(m["form"])
                major = m["school_major"]
                summary[major] = summary.get(major, 0) + 1

        return {
            "text": cleaned,
            "eojeols": eojeols,
            "morphemes": morphemes,
            "content_forms": content_forms,
            "content_morphemes": [m for m in morphemes if not m["is_punct"]],
            "summary": summary,
            "ep_sequences": ep_sequences,
            "debate_notices": debate_notices,
        }

    def get_accepted_variants(self, text: str) -> list[list[str]]:
        """임의 문장에 대해 학교문법 기준 복수 허용 형태소열 후보를 반환한다."""
        base = self.analyze(text, split_present_ep=False)["content_forms"]
        split = self.analyze(text, split_present_ep=True)["content_forms"]
        variants: list[list[str]] = [base]
        if split != base:
            variants.append(split)
        return variants


_ANALYZER_INSTANCE: SchoolMorphAnalyzer | None = None


def get_analyzer() -> SchoolMorphAnalyzer:
    global _ANALYZER_INSTANCE
    if _ANALYZER_INSTANCE is None:
        _ANALYZER_INSTANCE = SchoolMorphAnalyzer()
    return _ANALYZER_INSTANCE
