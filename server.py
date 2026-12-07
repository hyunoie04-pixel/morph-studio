"""MorphStudio FastAPI 서버 — Kiwi 형태소 분석 + 오답 진단 + Gemini AI 힌트 + 정적 HTML 제공."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from engine import knowledge_db, notebook_sync
from engine.ai_tutor import generate_hint_reply, reload_env
from engine.analyzer import get_analyzer
from engine.diff_grader import grade_submission

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
WEB_DIR = BASE_DIR / "web"

load_dotenv(dotenv_path=BASE_DIR / ".env", override=True)

app = FastAPI(title="MorphStudio — 한국어 형태소 스튜디오", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _load_gold_data() -> dict[str, Any]:
    with (DATA_DIR / "gold_items.json").open("r", encoding="utf-8") as f:
        return json.load(f)


class AnalyzeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=500)
    split_present_ep: bool = False


class GradeRequest(BaseModel):
    item_id: str | None = None
    sentence: str | None = None
    student_input: str = Field(..., min_length=1, max_length=600)


class HintRequest(BaseModel):
    item_id: str | None = None
    sentence: str | None = None
    ai_context: dict[str, Any] | None = None
    user_message: str = Field(..., min_length=1, max_length=400)
    history: list[dict[str, str]] = Field(default_factory=list)
    turn_count: int = Field(default=0, ge=0, le=10)


class SelectNotebookRequest(BaseModel):
    notebook_name: str = Field(..., min_length=1, max_length=200)


class CreateNotebookRequest(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=120)


class UploadTextRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=5, max_length=50000)
    sync_notebook: bool = True
    notebook_name: str | None = None


class ImportLocalRequest(BaseModel):
    sync_notebook: bool = False
    notebook_name: str | None = None


class VerifyCriteriaRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=500)
    split_present_ep: bool = False


@app.get("/api/health")
def health() -> dict[str, Any]:
    env_state = reload_env()
    bgm_files = [
        p.name
        for p in (WEB_DIR / "assets").glob("bgm.*")
        if p.suffix.lower() in {".mp3", ".wav", ".ogg", ".m4a", ".mp4"}
    ]
    return {
        "status": "ok",
        "engine": "kiwipiepy",
        "gemini_configured": env_state["configured"],
        "gemini_model": env_state["model"],
        "bgm_file": f"/assets/{bgm_files[0]}" if bgm_files else None,
    }


@app.post("/api/analyze")
def api_analyze(req: AnalyzeRequest) -> dict[str, Any]:
    analyzer = get_analyzer()
    return analyzer.analyze(req.text, split_present_ep=req.split_present_ep)


@app.get("/api/items")
def api_items(level: int | None = None) -> dict[str, Any]:
    data = _load_gold_data()
    items = data.get("items", [])
    if level is not None:
        items = [it for it in items if it.get("level") == level]
    # 제출 전 정답 누설 방지를 위해 목록 응답에서는 accepted_analyses / explanation을 제외
    safe_items = [
        {
            "id": it["id"],
            "level": it["level"],
            "text": it["text"],
            "focus_tags": it.get("focus_tags", []),
            "source_ref": it.get("source_ref", ""),
        }
        for it in items
    ]
    return {"levels": data.get("levels", []), "items": safe_items}


@app.get("/api/items/{item_id}/explanation")
def api_item_explanation(item_id: str) -> dict[str, Any]:
    data = _load_gold_data()
    item = next((it for it in data.get("items", []) if it["id"] == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="문항을 찾을 수 없습니다.")
    analyzer = get_analyzer()
    analysis = analyzer.analyze(item["text"], split_present_ep=False)
    return {
        "id": item["id"],
        "text": item["text"],
        "accepted_analyses": item["accepted_analyses"],
        "explanation": item["explanation"],
        "source_ref": item.get("source_ref", ""),
        "eojeols": analysis["eojeols"],
        "ep_sequences": analysis["ep_sequences"],
    }


@app.post("/api/grade")
def api_grade(req: GradeRequest) -> dict[str, Any]:
    data = _load_gold_data()
    analyzer = get_analyzer()

    if req.item_id:
        item = next((it for it in data.get("items", []) if it["id"] == req.item_id), None)
        if not item:
            raise HTTPException(status_code=404, detail="문항을 찾을 수 없습니다.")
        result = grade_submission(
            sentence=item["text"],
            student_raw=req.student_input,
            accepted_analyses=item["accepted_analyses"],
            morpheme_tags=item.get("morpheme_tags"),
            custom_patterns=item.get("custom_patterns"),
        )
        # 제출 후 [해설 열기]를 누르기 전까지는 answer_reveal을 클라이언트에서 숨겨야 함
        result.pop("answer_reveal", None)
        return result

    if req.sentence and req.sentence.strip():
        analysis = analyzer.analyze(req.sentence.strip(), split_present_ep=False)
        accepted = analyzer.get_accepted_variants(req.sentence.strip())
        tags = [m["base_tag"] for m in analysis["content_morphemes"]]
        result = grade_submission(
            sentence=req.sentence.strip(),
            student_raw=req.student_input,
            accepted_analyses=accepted,
            morpheme_tags=tags,
        )
        result["analysis_for_explanation"] = {
            "accepted_analyses": accepted,
            "eojeols": analysis["eojeols"],
            "debate_notices": analysis["debate_notices"],
        }
        result.pop("answer_reveal", None)
        return result

    raise HTTPException(status_code=400, detail="item_id 또는 sentence 중 하나가 필요합니다.")


@app.post("/api/hint")
def api_hint(req: HintRequest) -> dict[str, Any]:
    # 코드 누설 검사용으로만 내부적으로 정답 토큰을 조회(AI 프롬프트에는 절대 넣지 않음)
    answer_tokens: list[str] | None = None
    if req.item_id:
        data = _load_gold_data()
        item = next((it for it in data.get("items", []) if it["id"] == req.item_id), None)
        if item and item.get("accepted_analyses"):
            answer_tokens = item["accepted_analyses"][0]
    elif req.sentence:
        answer_tokens = get_analyzer().analyze(req.sentence)["content_forms"]

    return generate_hint_reply(
        ai_context=req.ai_context,
        user_message=req.user_message,
        history=req.history,
        turn_count=req.turn_count,
        answer_tokens=answer_tokens,
    )


# ==================== NotebookLM + 분석 기준 DB 엔드포인트 ====================
@app.get("/api/kb/status")
def api_kb_status() -> dict[str, Any]:
    return knowledge_db.get_kb_status()


@app.post("/api/kb/select-notebook")
def api_kb_select_notebook(req: SelectNotebookRequest) -> dict[str, Any]:
    return knowledge_db.set_selected_notebook(req.notebook_name)


@app.post("/api/kb/create-notebook")
def api_kb_create_notebook(req: CreateNotebookRequest) -> dict[str, Any]:
    try:
        created = notebook_sync.create_notebook(req.display_name)
        knowledge_db.set_selected_notebook(created["name"])
        return {"ok": True, "notebook": created}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/kb/upload")
async def api_kb_upload(
    file: UploadFile = File(...),
    sync_notebook: bool = Form(True),
    notebook_name: str | None = Form(None),
) -> dict[str, Any]:
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="빈 파일은 업로드할 수 없습니다.")
    if len(raw) > 25 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="파일 크기는 최대 25MB까지 지원합니다.")
    target_nb = None
    if sync_notebook:
        target_nb = notebook_name or knowledge_db._load_state().get("selected_notebook")
    try:
        return knowledge_db.upload_criteria_file(
            file_bytes=raw,
            filename=file.filename or "criteria.txt",
            mime_type=file.content_type,
            sync_notebook_name=target_nb,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/kb/upload-text")
def api_kb_upload_text(req: UploadTextRequest) -> dict[str, Any]:
    target_nb = None
    if req.sync_notebook:
        target_nb = req.notebook_name or knowledge_db._load_state().get("selected_notebook")
    try:
        return knowledge_db.upload_criteria_text(
            title=req.title,
            content=req.content,
            sync_notebook_name=target_nb,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/kb/import-local")
def api_kb_import_local(req: ImportLocalRequest) -> dict[str, Any]:
    target_nb = None
    if req.sync_notebook:
        target_nb = req.notebook_name or knowledge_db._load_state().get("selected_notebook")
    try:
        return knowledge_db.import_local_papers(sync_notebook_name=target_nb)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/kb/verify")
def api_kb_verify(req: VerifyCriteriaRequest) -> dict[str, Any]:
    analyzer = get_analyzer()
    kiwi_result = analyzer.analyze(req.text, split_present_ep=req.split_present_ep)
    try:
        verification = knowledge_db.verify_analysis_with_criteria(req.text, kiwi_result)
        return {"kiwi": kiwi_result, "verification": verification}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


if (WEB_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="assets")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


if __name__ == "__main__":
    import uvicorn

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("server:app", host=host, port=port, reload=False)
