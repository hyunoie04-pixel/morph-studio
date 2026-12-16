"""Kiwi 기반 한국어 형태소 분석기 + 학교문법 변환 + FR-11 학설 병기 + FR-12 근거 출처 엔진."""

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
    """bab2min/kiwi(kiwipiepy) 결과를 학교문법·국어학 학설 근거와 함께 분석하는 엔진."""

    def __init__(self) -> None:
        # 학교문법 표층 이형태('-아/-아서', '-았-') 보존을 위해 integrate_allomorph=False 사용
        self._kiwi = Kiwi(integrate_allomorph=False)
        self.tag_map = self._load_json(DATA_DIR / "tag_map.json")
        self.override_rules = self._load_json(DATA_DIR / "override_rules.json")
        self._tag_info: dict[str, dict[str, str]] = self.tag_map.get("tags", {})
        self._ep_subtypes: dict[str, dict[str, Any]] = self.tag_map.get("ep_subtypes", {})
        self._always_split_rules = {
            (r["pattern_form"], r["pattern_tag"]): r
            for r in self.override_rules.get("always_split_rules", [])
        }
        self._split_ef_rules = {
            (r["pattern_form"], r["pattern_tag"]): r
            for r in self.override_rules.get("split_ef_to_ep_ef", [])
        }
        self._compound_notes: dict[str, str] = self.override_rules.get("compound_verb_notes", {})
        self._debate_tags: dict[str, str] = self.override_rules.get("school_debate_tags", {})
        self._evidence_sources: dict[str, str] = self.override_rules.get("evidence_sources", {})
        self._grammar_diff_rules: list[dict[str, Any]] = self.override_rules.get("grammar_diff_rules", [])
        self._notebook_meta: dict[str, Any] = self.override_rules.get("notebook_source_meta", {})

    def _match_grammar_diffs(self, form: str, tag: str, base_tag: str) -> list[dict[str, Any]]:
        """NotebookLM 「국어문법」 소스 기반 학교문법 vs 국어문법 차이 규칙을 매칭한다."""
        matched: list[dict[str, Any]] = []
        for rule in self._grammar_diff_rules:
            match_tags = rule.get("match_tags")
            match_base_tags = rule.get("match_base_tags")
            if match_tags or match_base_tags:
                tag_ok = bool(
                    (match_tags and tag in match_tags)
                    or (match_base_tags and base_tag in match_base_tags)
                )
                if not tag_ok:
                    continue
            match_forms = rule.get("match_forms")
            if match_forms and form not in match_forms:
                continue
            matched.append(
                {
                    "id": rule["id"],
                    "title": rule["title"],
                    "school_explanation": rule["school_explanation"],
                    "korean_grammar_explanation": rule["korean_grammar_explanation"],
                    "source": rule["source"],
                }
            )
        return matched

    @staticmethod
    def _build_sentence_grammar_diffs(morphemes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """문장 전체에서 학교문법과 국어문법 소스가 다른 항목만 중복 제거해 반환한다."""
        by_id: dict[str, dict[str, Any]] = {}
        order: list[str] = []
        for m in morphemes:
            if m.get("is_punct"):
                continue
            for d in m.get("grammar_diffs") or []:
                rid = d["id"]
                if rid not in by_id:
                    by_id[rid] = {
                        "id": rid,
                        "title": d["title"],
                        "matched_forms": [m["form"]],
                        "school_explanation": d["school_explanation"],
                        "korean_grammar_explanation": d["korean_grammar_explanation"],
                        "source": d["source"],
                    }
                    order.append(rid)
                elif m["form"] not in by_id[rid]["matched_forms"]:
                    by_id[rid]["matched_forms"].append(m["form"])
        return [by_id[rid] for rid in order]

    @staticmethod
    def _load_json(path: Path) -> dict[str, Any]:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)

    def _build_evidence(
        self,
        form: str,
        tag: str,
        base_tag: str,
        is_mapped: bool,
        override_source: str | None = None,
        ep_meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """FR-12: 모든 형태소 분류에 근거 출처를 부착하고, 미등재 태그는 '근거 없음'으로 표시한다."""
        if not is_mapped:
            return {
                "has_evidence": False,
                "source": "근거 없음",
                "basis": f"등록된 학교문법 매핑표에 '{tag}' 태그 근거가 없습니다.",
            }
        if override_source:
            return {
                "has_evidence": True,
                "source": override_source,
                "basis": f"보정 규칙 적용 ('-{form}-' 학교문법 분절)",
            }
        if base_tag == "EP" and ep_meta:
            return {
                "has_evidence": True,
                "source": self._evidence_sources.get("EP", "국어문법 수업 Week4.pdf"),
                "basis": ep_meta.get("note") or f"{ep_meta.get('category', '선어말어미')} (순서 {ep_meta.get('order', '-')})",
            }
        source = self._evidence_sources.get(base_tag) or self._evidence_sources.get(
            "DEFAULT", "학교문법 품사 매핑표 (국립국어원 표준국어대사전)"
        )
        return {
            "has_evidence": True,
            "source": source,
            "basis": f"Kiwi 태그 {tag} → 학교문법 매핑",
        }

    def _map_token(
        self,
        form: str,
        tag: str,
        start: int,
        length: int,
        extra_note: str | None = None,
        override_source: str | None = None,
    ) -> dict[str, Any]:
        base_tag = tag.split("-")[0] if "-" in tag else tag
        raw_info = self._tag_info.get(tag) or self._tag_info.get(base_tag)
        is_mapped = raw_info is not None
        info = raw_info or {
            "school_major": "근거 없음",
            "school_minor": f"미분류({tag})",
            "color_key": "etc",
            "brief": "등록된 매핑표에 없는 태그입니다.",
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

        evidence = self._build_evidence(
            form=form,
            tag=tag,
            base_tag=base_tag,
            is_mapped=is_mapped,
            override_source=override_source,
            ep_meta=ep_meta,
        )
        grammar_diffs = self._match_grammar_diffs(form=form, tag=tag, base_tag=base_tag)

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
            "evidence": evidence,
            "has_grammar_diff": bool(grammar_diffs),
            "grammar_diffs": grammar_diffs,
            "start": start,
            "len": length,
            "is_punct": base_tag in PUNCT_TAGS,
        }

    def _build_scholarly_views(self, morphemes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """FR-11: 등록된 국어학 소스(박재희 2024, 임홍빈/최현배, 김철희 외 2021) 근거만 사용해 학설 병기 뷰를 생성한다.
        소스에 없는 학설은 절대 생성하지 않으며, 해당 요소가 없으면 빈 배열을 반환한다.
        """
        content = [m for m in morphemes if not m["is_punct"]]
        if not content:
            return []

        views: list[dict[str, Any]] = []
        eps = [m for m in content if m["base_tag"] == "EP"]
        eomis = [m for m in content if m["base_tag"] in ("EF", "EC", "ETM", "ETN")]
        affixes = [m for m in content if m["base_tag"] in ("XSN", "XSV", "XSA", "XSM")]
        vxs = [m for m in content if m["base_tag"] == "VX"]
        ecs = [m for m in content if m["base_tag"] == "EC"]

        # 학설 1: 박재희(2024) 「국어 어미 체계에 대한 재고」 — 어말어미 연속체(Continuum)
        if eps or eomis:
            continuum_tags: list[dict[str, str]] = []
            for m in content:
                bt = m["base_tag"]
                if bt == "EP":
                    continuum_tags.append({"form": m["form"], "label": "어미 체계 제외(교착 요소)"})
                elif bt == "EF":
                    continuum_tags.append({"form": m["form"], "label": "연속체·정동사 극(종결)"})
                elif bt in ("ETM", "ETN"):
                    continuum_tags.append({"form": m["form"], "label": "연속체·관형/명사형 구간"})
                elif bt == "EC":
                    continuum_tags.append({"form": m["form"], "label": "연속체·연결/부동사 구간"})

            ep_list_str = ", ".join(f"-{e['form']}-" for e in eps)
            summary = (
                f"학교문법은 {ep_list_str}을 '선어말어미'로 어미 체계에 포함하지만, "
                "박재희(2024)는 수의적·중첩적인 선어말어미를 어미 체계에서 제외하고 "
                "어말어미만을 '선어말어미 공기 가능 여부(부동사↔정동사)' 연속체로 재분류합니다."
                if eps
                else "박재희(2024)는 학교문법의 '비종결어미' 같은 중간 범주를 두지 않고, "
                "어말어미를 선어말어미와의 공기 가능성에 따른 단일 연속체(부사형—연결—관형·명사형—종결)로 봅니다."
            )
            views.append(
                {
                    "id": "park-2024",
                    "theory_name": "어말어미 연속체 학설 (박재희 2024)",
                    "source_name": "박재희(2024), 「국어 어미 체계에 대한 재고」, 『어문연구』 120, 5-37쪽",
                    "stance_note": "학설 비교 · 어느 쪽이 옳다고 단정하지 않음",
                    "summary": summary,
                    "highlights": continuum_tags,
                }
            )

        # 학설 2: 임홍빈(한국민족문화대백과) — 선어말어미론 vs 최현배(1959) 보조어간론
        if eps or affixes:
            hl: list[dict[str, str]] = []
            for m in eps:
                hl.append({"form": m["form"], "label": "선어말어미(굴절) / 최현배: 보조어간"})
            for m in affixes:
                hl.append({"form": m["form"], "label": "파생접사(어간 내부) / 학교문법 분리"})
            views.append(
                {
                    "id": "im-encykorea",
                    "theory_name": "보조어간론 vs 선어말어미론 (임홍빈 · 최현배)",
                    "source_name": "임홍빈(2023), 한국민족문화대백과사전 「선어말어미」",
                    "stance_note": "학설 비교 · 굴절 vs 파생 경계",
                    "summary": (
                        "최현배(1959)의 보조어간론은 선어말 요소와 피동·사동 접미사를 모두 '보조어간'으로 묶었습니다. "
                        "반면 현행 학교문법(선어말어미론)은 어휘적 파생인 접미사와 굴절 요소인 선어말어미를 엄격히 구분합니다."
                    ),
                    "highlights": hl,
                }
            )

        # 학설 3: 김철희 외(2021) — 한국어 교육용 세부 어미·보조용언 분류
        if eps or ecs or vxs:
            edu_hl: list[dict[str, str]] = []
            for m in content:
                bt = m["base_tag"]
                if bt == "EP":
                    sub = "EPH(높임)" if m["form"] in ("시", "으시") else ("EPT(시제)" if m["form"] in ("었", "았", "였", "는", "ㄴ") else "EP(양태·회상)")
                    edu_hl.append({"form": m["form"], "label": f"교육 세부: {sub}"})
                elif bt == "EC":
                    edu_hl.append({"form": m["form"], "label": "교육 세부: EC(대등·종속·보조 세분 필요)"})
                elif bt == "VX":
                    edu_hl.append({"form": m["form"], "label": "교육 세부: VXV/VXA(보조용언 오류 주의)"})
                elif bt == "EF":
                    edu_hl.append({"form": m["form"], "label": "교육 세부: EF(평서·의문·감탄 문형 세분)"})
            views.append(
                {
                    "id": "kim-2021",
                    "theory_name": "교육용 세부 품사·어미 분류 관점 (김철희 외 2021)",
                    "source_name": "김철희 외(2021), 「한국어 교육을 위한 형태소 분석기의 조건과 향후 과제」, 『새국어교육』 129, 635-672쪽",
                    "stance_note": "전산 분석기 vs 교육 문법 비교",
                    "summary": (
                        "세종 태그 기반 분석기는 선어말어미(EP)·연결어미(EC)·종결어미(EF)를 단일 태그로 단순화해 "
                        "교육 진단에 한계가 있으며, 특히 연결어미(25.16%)와 보조용언(15.6%)에서 오류가 집중됩니다. "
                        "형태소 스튜디오는 학교문법 세부 매핑으로 이 공백을 보완합니다."
                    ),
                    "highlights": edu_hl,
                }
            )

        return views

    def analyze(self, text: str, split_present_ep: bool = False) -> dict[str, Any]:
        """문장을 어절·형태소 단위로 분석하고 학교문법·학설 병기·근거 출처를 부여한다."""
        cleaned = text.strip()
        if not cleaned:
            return {
                "text": "",
                "eojeols": [],
                "morphemes": [],
                "content_forms": [],
                "content_morphemes": [],
                "summary": {},
                "ep_sequences": [],
                "debate_notices": [],
                "scholarly_views": [],
                "grammar_diffs": [],
                "notebook_source": self._notebook_meta,
                "evidence_coverage": {"evidenced": 0, "total": 0, "percent": 100},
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

            # 1) 항상 적용하는 학교문법 보정 규칙 (예: 더구나/EF -> 더/EP + 구나/EF)
            always_rule = self._always_split_rules.get((norm_form, tok.tag))
            if always_rule:
                if always_rule.get("debate_note") and always_rule["debate_note"] not in debate_notices:
                    debate_notices.append(always_rule["debate_note"])
                for sub in always_rule["school_tokens"]:
                    morphemes.append(
                        self._map_token(
                            normalize_jamo(sub["form"]),
                            sub["tag"],
                            tok.start,
                            tok.len,
                            extra_note=sub.get("note"),
                            override_source=always_rule.get("source"),
                        )
                    )
                continue

            # 2) 현재시제 '-는-/-ㄴ-' 분리 토글 규칙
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
                                override_source="국어문법 수업 Week4.pdf (현재시제 선어말어미 분리)",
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

        # 대분류 통계 및 근거 표시율(FR-12) 계산
        summary: dict[str, int] = {}
        content_forms: list[str] = []
        content_morphemes: list[dict[str, Any]] = []
        evidenced_count = 0
        for m in morphemes:
            if not m["is_punct"]:
                content_forms.append(m["form"])
                content_morphemes.append(m)
                major = m["school_major"]
                summary[major] = summary.get(major, 0) + 1
                if m.get("evidence", {}).get("has_evidence"):
                    evidenced_count += 1

        total_content = len(content_morphemes)
        ev_percent = round((evidenced_count / total_content) * 100) if total_content else 100

        return {
            "text": cleaned,
            "eojeols": eojeols,
            "morphemes": morphemes,
            "content_forms": content_forms,
            "content_morphemes": content_morphemes,
            "summary": summary,
            "ep_sequences": ep_sequences,
            "debate_notices": debate_notices,
            "scholarly_views": self._build_scholarly_views(morphemes),
            "grammar_diffs": self._build_sentence_grammar_diffs(morphemes),
            "notebook_source": self._notebook_meta,
            "evidence_coverage": {
                "evidenced": evidenced_count,
                "total": total_content,
                "percent": ev_percent,
            },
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
