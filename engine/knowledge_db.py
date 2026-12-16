"""Gemini File Search Store + NotebookLM 동기화 기반 형태소 분석 기준 DB 엔진."""

from __future__ import annotations

import json
import mimetypes
import os
import re
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

from engine import notebook_sync

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
ENV_PATH = BASE_DIR / ".env"
STATE_PATH = DATA_DIR / "knowledge_state.json"
LOCAL_PAPERS_DIR = BASE_DIR.parent / "4막_자료"

DEFAULT_STORE_DISPLAY_NAME = "morphstudio-criteria-db"


def _get_client() -> genai.Client:
    load_dotenv(dotenv_path=ENV_PATH, override=True)
    key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not key or key == "your_gemini_api_key_here":
        raise RuntimeError(".env 파일에 GEMINI_API_KEY가 설정되어 있지 않습니다.")
    return genai.Client(api_key=key)


def _get_candidate_models() -> list[str]:
    load_dotenv(dotenv_path=ENV_PATH, override=True)
    primary = (os.getenv("GEMINI_MODEL") or "gemini-3.8-flash").strip()
    candidates: list[str] = []
    for m in [primary, "gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite"]:
        if m and m not in candidates:
            candidates.append(m)
    return candidates


def _load_state() -> dict[str, Any]:
    if STATE_PATH.exists():
        try:
            with STATE_PATH.open("r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "store_name": None,
        "selected_notebook": None,
        "documents": [],
    }


def _save_state(state: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with STATE_PATH.open("w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def ensure_store() -> tuple[genai.Client, str, dict[str, Any]]:
    """영구 Gemini File Search Store를 확인하거나 새로 생성한다."""
    client = _get_client()
    state = _load_state()
    store_name = state.get("store_name")

    if store_name:
        try:
            client.file_search_stores.get(name=store_name)
            return client, store_name, state
        except Exception:
            store_name = None

    # 기존 동일 이름 스토어 재사용 확인
    try:
        for existing in client.file_search_stores.list():
            if getattr(existing, "display_name", "") == DEFAULT_STORE_DISPLAY_NAME:
                store_name = existing.name
                break
    except Exception:
        pass

    if not store_name:
        created = client.file_search_stores.create(
            config={"display_name": DEFAULT_STORE_DISPLAY_NAME}
        )
        store_name = created.name

    state["store_name"] = store_name
    _save_state(state)
    return client, store_name, state


def get_kb_status() -> dict[str, Any]:
    """NotebookLM 연결 상태, 선택 노트북, File Search 기준 DB 문서 목록을 반환한다."""
    state = _load_state()
    nb_status = notebook_sync.list_notebooks()

    # 기본 선택 노트북 자동 지정 ('국어문법' 노트북 04468634-1fd2-44f1-be3c-b845a6241dc4 최우선)
    selected_nb = state.get("selected_notebook")
    notebooks = nb_status.get("notebooks", [])
    if notebooks and not any(n["name"] == selected_nb for n in notebooks):
        preferred = next(
            (
                n
                for n in notebooks
                if n.get("id") == "04468634-1fd2-44f1-be3c-b845a6241dc4"
                or n.get("display_name") == "국어문법"
            ),
            None,
        ) or next(
            (n for n in notebooks if any(k in n["display_name"] for k in ("국어문법", "문법", "형태소"))),
            notebooks[0],
        )
        selected_nb = preferred["name"]
        state["selected_notebook"] = selected_nb
        _save_state(state)

    selected_sources: list[dict[str, Any]] = []
    if nb_status.get("connected") and selected_nb:
        src_res = notebook_sync.list_sources(selected_nb)
        if src_res.get("ok"):
            selected_sources = src_res.get("sources", [])

    # 로컬 4막_자료 PDF 존재 여부
    local_pdfs: list[dict[str, Any]] = []
    if LOCAL_PAPERS_DIR.exists():
        for p in sorted(LOCAL_PAPERS_DIR.glob("*.pdf")):
            already = any(d.get("display_name") == p.name for d in state.get("documents", []))
            local_pdfs.append(
                {
                    "filename": p.name,
                    "size_kb": round(p.stat().st_size / 1024, 1),
                    "imported": already,
                }
            )

    return {
        "store_name": state.get("store_name"),
        "documents": state.get("documents", []),
        "document_count": len(state.get("documents", [])),
        "notebook_mcp": nb_status,
        "selected_notebook": selected_nb,
        "selected_notebook_sources": selected_sources,
        "local_papers": local_pdfs,
    }


def set_selected_notebook(notebook_name: str) -> dict[str, Any]:
    state = _load_state()
    parent = notebook_name if notebook_name.startswith("notebooks/") else f"notebooks/{notebook_name}"
    state["selected_notebook"] = parent
    _save_state(state)
    return notebook_sync.list_sources(parent)


def upload_criteria_file(
    file_bytes: bytes,
    filename: str,
    mime_type: str | None = None,
    sync_notebook_name: str | None = None,
) -> dict[str, Any]:
    """분석 기준 파일(PDF/TXT/MD/DOCX)을 Gemini File Search DB에 등록하고 선택 시 NotebookLM에도 동기화한다."""
    client, store_name, state = ensure_store()
    safe_name = Path(filename).name
    suffix = Path(safe_name).suffix or ".txt"
    detected_mime = mime_type or mimetypes.guess_type(safe_name)[0] or "application/octet-stream"

    # 1) Gemini File Search Store 업로드 및 인덱싱 대기
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(file_bytes)
            tmp_path = tmp.name

        op = client.file_search_stores.upload_to_file_search_store(
            file=tmp_path,
            file_search_store_name=store_name,
            config={
                "display_name": safe_name,
                "mime_type": detected_mime,
            },
        )
        deadline = time.time() + 90
        while not getattr(op, "done", False) and time.time() < deadline:
            time.sleep(1.5)
            op = client.operations.get(op)

        if getattr(op, "error", None):
            raise RuntimeError(f"File Search 인덱싱 오류: {op.error}")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    # 2) 선택 시 NotebookLM MCP에도 동시 업로드
    nb_result: dict[str, Any] = {"synced": False}
    if sync_notebook_name:
        nb_result = notebook_sync.upload_file_to_notebook(
            notebook_name=sync_notebook_name,
            file_bytes=file_bytes,
            filename=safe_name,
            mime_type=detected_mime,
        )

    # 3) 로컬 상태 기록 (동일 이름이면 갱신)
    doc_entry = {
        "id": f"doc-{int(time.time() * 1000)}",
        "display_name": safe_name,
        "mime_type": detected_mime,
        "size_kb": round(len(file_bytes) / 1024, 1),
        "uploaded_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "synced_notebook": sync_notebook_name if nb_result.get("synced") else None,
        "notebook_source_name": nb_result.get("source_name"),
        "notebook_note": nb_result.get("reason") if not nb_result.get("synced") else "NotebookLM 동시 저장 완료",
    }
    docs = [d for d in state.get("documents", []) if d.get("display_name") != safe_name]
    docs.insert(0, doc_entry)
    state["documents"] = docs
    _save_state(state)

    return {
        "ok": True,
        "document": doc_entry,
        "notebook_sync": nb_result,
        "store_name": store_name,
    }


def upload_criteria_text(
    title: str,
    content: str,
    sync_notebook_name: str | None = None,
) -> dict[str, Any]:
    """텍스트 형태의 형태소 분석 기준 메모를 기준 DB + NotebookLM에 동시 등록한다."""
    clean_title = title.strip() or f"분석기준_{datetime.now().strftime('%m%d_%H%M')}"
    filename = clean_title if clean_title.endswith((".txt", ".md")) else f"{clean_title}.md"
    raw_bytes = f"# {clean_title}\n\n{content.strip()}\n".encode("utf-8")

    # File Search에 업로드
    res = upload_criteria_file(
        file_bytes=raw_bytes,
        filename=filename,
        mime_type="text/markdown",
        sync_notebook_name=None,  # 텍스트는 create_source로 깔끔하게 추가
    )

    # NotebookLM에도 텍스트 소스로 동시 추가
    if sync_notebook_name:
        nb_res = notebook_sync.add_text_to_notebook(
            notebook_name=sync_notebook_name,
            title=clean_title,
            text_content=content.strip(),
        )
        res["notebook_sync"] = nb_res
        state = _load_state()
        for d in state.get("documents", []):
            if d["id"] == res["document"]["id"]:
                d["synced_notebook"] = sync_notebook_name if nb_res.get("synced") else None
                d["notebook_source_name"] = nb_res.get("source_name")
                d["notebook_note"] = nb_res.get("reason") if not nb_res.get("synced") else "NotebookLM 텍스트 소스 동시 저장 완료"
                res["document"] = d
                break
        _save_state(state)

    return res


def import_local_papers(sync_notebook_name: str | None = None) -> dict[str, Any]:
    """프로젝트 4막_자료/ 폴더의 논문 PDF들을 분석 기준 DB에 일괄 등록한다."""
    if not LOCAL_PAPERS_DIR.exists():
        return {"ok": False, "imported": [], "error": "4막_자료 폴더를 찾을 수 없습니다."}

    state = _load_state()
    existing_names = {d.get("display_name") for d in state.get("documents", [])}
    imported: list[dict[str, Any]] = []
    skipped: list[str] = []

    for pdf_path in sorted(LOCAL_PAPERS_DIR.glob("*.pdf")):
        if pdf_path.name in existing_names:
            skipped.append(pdf_path.name)
            continue
        res = upload_criteria_file(
            file_bytes=pdf_path.read_bytes(),
            filename=pdf_path.name,
            mime_type="application/pdf",
            sync_notebook_name=sync_notebook_name,
        )
        imported.append(res["document"])

    return {"ok": True, "imported": imported, "skipped": skipped}


def _extract_citations(response: Any) -> list[dict[str, str]]:
    """Gemini File Search 응답의 grounding_metadata에서 실제 문서 인용만 추출한다."""
    citations: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    try:
        candidates = getattr(response, "candidates", None) or []
        if not candidates:
            return []
        gm = getattr(candidates[0], "grounding_metadata", None)
        chunks = getattr(gm, "grounding_chunks", None) or []
        for ch in chunks:
            rc = getattr(ch, "retrieved_context", None)
            if not rc:
                continue
            title = (getattr(rc, "title", None) or "업로드된 기준 문서").strip()
            snippet = (getattr(rc, "text", None) or "").strip()
            if len(snippet) > 260:
                snippet = snippet[:260].rstrip() + "…"
            key = (title, snippet[:60])
            if key not in seen:
                seen.add(key)
                citations.append({"title": title, "snippet": snippet})
    except Exception:
        pass
    return citations[:5]


def _extract_json_block(text: str) -> dict[str, Any] | None:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def verify_analysis_with_criteria(sentence: str, kiwi_analysis: dict[str, Any]) -> dict[str, Any]:
    """Kiwi 1차 형태소 분석 결과를 업로드된 기준 문서(File Search DB)와 교차검증한다."""
    state = _load_state()
    if not state.get("store_name") or not state.get("documents"):
        return {
            "ok": False,
            "needs_docs": True,
            "message": "아직 등록된 분석 기준 파일이 없어요. [기준 자료실] 탭에서 교재 PDF나 기준 문서를 먼저 올려 주세요!",
        }

    client, store_name, state = ensure_store()

    # Kiwi 분석 요약 텍스트 생성
    eojeol_lines = []
    for ej in kiwi_analysis.get("eojeols", []):
        m_str = " + ".join(
            f"{m['form']}({m['school_minor']}/{m['kiwi_tag']})"
            for m in ej.get("morphemes", [])
            if not m.get("is_punct")
        )
        eojeol_lines.append(f"- {ej['surface']}: {m_str}")

    prompt = f"""당신은 한국어학 형태소 분석 기준 검증기입니다.
반드시 File Search 도구로 검색된 **사용자의 분석 기준 문서 내용만 근거**로 아래 문장의 Kiwi 1차 분석 결과를 검증하세요.
문서에 없는 내용이나 쪽수는 절대 지어내지 말고, 관련 근거가 문서에 없으면 verdict를 "자료 근거 부족"으로 답하세요.

[분석 대상 문장]
{sentence}

[Kiwi 1차 형태소 분석 결과]
{chr(10).join(eojeol_lines)}

[출력 형식 — 반드시 아래 JSON 객체 하나만 출력]
{{
  "verdict": "기준 일치 | 일부 차이(수정 권장) | 학설·기준 분기 | 자료 근거 부족 중 택1",
  "summary": "업로드된 기준 문서에 비추어 본 핵심 판단 (2~3문장, 존댓말)",
  "criteria_morphemes": ["기준 문서 관점의 형태소1", "형태소2"],
  "differences": [
    {{
      "target": "차이가 있거나 주의할 어절/형태소",
      "kiwi_view": "Kiwi 분석 결과",
      "criteria_view": "업로드된 기준 문서의 분석 관점",
      "reason": "문서에 근거한 짧은 이유"
    }}
  ],
  "study_tip": "국어학 학습자가 이 문장에서 꼭 기억할 포인트 한 문장"
}}
"""

    response = None
    used_model = ""
    last_exc: Exception | None = None
    for model_name in _get_candidate_models():
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.2,
                    max_output_tokens=2048,
                    tools=[
                        types.Tool(
                            file_search=types.FileSearch(
                                file_search_store_names=[store_name]
                            )
                        )
                    ],
                ),
            )
            used_model = model_name
            break
        except Exception as exc:
            last_exc = exc
            continue

    if response is None:
        raise RuntimeError(f"기준 문서 검증 호출 실패: {last_exc}")

    raw_text = (response.text or "").strip()
    parsed = _extract_json_block(raw_text)
    citations = _extract_citations(response)

    if not parsed:
        parsed = {
            "verdict": "기준 확인 완료",
            "summary": raw_text or "기준 문서 검색 결과를 확인해 주세요.",
            "criteria_morphemes": kiwi_analysis.get("content_forms", []),
            "differences": [],
            "study_tip": "아래 인용 원문을 함께 확인해 보세요.",
        }

    return {
        "ok": True,
        "model": used_model,
        "document_count": len(state.get("documents", [])),
        "verdict": parsed.get("verdict", "기준 확인 완료"),
        "summary": parsed.get("summary", ""),
        "criteria_morphemes": parsed.get("criteria_morphemes") or kiwi_analysis.get("content_forms", []),
        "differences": parsed.get("differences") or [],
        "study_tip": parsed.get("study_tip", ""),
        "citations": citations,
    }
