"""Google Gemini Notebook 공식 MCP (https://notebook.googleapis.com/mcp) 연동 모듈."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any

import google.auth
import requests
from dotenv import load_dotenv
from google.auth.transport.requests import Request

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
MCP_URL = "https://notebook.googleapis.com/mcp"
MCP_PROTOCOL_VERSION = "2026-07-28"
NOTEBOOK_SCOPES = [
    "https://www.googleapis.com/auth/cloud-platform",
    "https://www.googleapis.com/auth/notebook",
]
MAX_INLINE_UPLOAD_BYTES = 4 * 1024 * 1024  # 4 MiB (NotebookService.UploadSourceInline 제한)

_CACHED_CREDS = None
_RPC_ID = 100


def _get_project_id() -> str:
    load_dotenv(dotenv_path=ENV_PATH, override=True)
    return (os.getenv("GOOGLE_CLOUD_PROJECT") or "").strip()


def _get_access_token() -> str:
    global _CACHED_CREDS
    if _CACHED_CREDS is None:
        creds, _ = google.auth.default(scopes=NOTEBOOK_SCOPES)
        _CACHED_CREDS = creds
    if not _CACHED_CREDS.valid or not _CACHED_CREDS.token:
        _CACHED_CREDS.refresh(Request())
    return str(_CACHED_CREDS.token)


def _call_mcp_tool(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    global _RPC_ID
    _RPC_ID += 1
    token = _get_access_token()
    project_id = _get_project_id()
    headers = {
        "Authorization": f"Bearer {token}",
        "x-goog-user-project": project_id,
        "Content-Type": "application/json",
        "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
        "Mcp-Method": "tools/call",
    }
    payload = {
        "jsonrpc": "2.0",
        "id": _RPC_ID,
        "method": "tools/call",
        "params": {
            "name": tool_name,
            "arguments": arguments,
            "_meta": {"io.modelcontextprotocol/protocolVersion": MCP_PROTOCOL_VERSION},
        },
    }
    resp = requests.post(MCP_URL, headers=headers, json=payload, timeout=35)
    if resp.status_code != 200:
        raise RuntimeError(f"Notebook MCP HTTP {resp.status_code}: {resp.text[:300]}")
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"Notebook MCP RPC error: {data['error']}")
    result = data.get("result", {})
    if result.get("isError"):
        content = result.get("content", [])
        msg = content[0].get("text", "Unknown MCP tool error") if content else "Unknown MCP tool error"
        raise RuntimeError(msg)

    if "structuredContent" in result and isinstance(result["structuredContent"], dict):
        return result["structuredContent"]

    content = result.get("content", [])
    if content and isinstance(content[0], dict) and content[0].get("text"):
        try:
            return json.loads(content[0]["text"])
        except json.JSONDecodeError:
            return {"raw_text": content[0]["text"]}
    return {}


def list_notebooks() -> dict[str, Any]:
    """인증된 구글 계정의 NotebookLM 노트북 목록을 조회한다."""
    try:
        res = _call_mcp_tool("list_notebooks", {})
        notebooks = res.get("notebooks", [])
        formatted = []
        for nb in notebooks:
            name = nb.get("name", "")
            nb_id = name.split("/")[-1] if "/" in name else name
            formatted.append(
                {
                    "name": name,
                    "id": nb_id,
                    "display_name": nb.get("displayName") or "(제목 없음)",
                    "create_time": nb.get("createTime", ""),
                    "web_url": f"https://notebook.google.com/notebook/{nb_id}" if nb_id else "",
                }
            )
        return {
            "connected": True,
            "project_id": _get_project_id(),
            "notebooks": formatted,
        }
    except Exception as exc:
        return {
            "connected": False,
            "project_id": _get_project_id(),
            "notebooks": [],
            "error": str(exc),
        }


def list_sources(notebook_name: str) -> dict[str, Any]:
    """특정 NotebookLM 노트북에 들어 있는 소스 목록을 조회한다."""
    parent = notebook_name if notebook_name.startswith("notebooks/") else f"notebooks/{notebook_name}"
    try:
        res = _call_mcp_tool("list_sources", {"parent": parent})
        sources = res.get("sources", [])
        formatted = []
        for src in sources:
            mime = src.get("mimeType") or ""
            kind = "audio" if mime.startswith("audio/") else ("pdf" if "pdf" in mime else "text")
            formatted.append(
                {
                    "name": src.get("name", ""),
                    "display_name": src.get("displayName") or "(이름 없음)",
                    "mime_type": mime,
                    "kind": kind,
                    "state": src.get("state", ""),
                    "create_time": src.get("createTime", ""),
                    "original_url": src.get("originalUrl", ""),
                }
            )
        return {"ok": True, "notebook": parent, "sources": formatted}
    except Exception as exc:
        return {"ok": False, "notebook": parent, "sources": [], "error": str(exc)}


def create_notebook(display_name: str) -> dict[str, Any]:
    """새 NotebookLM 노트북을 생성한다."""
    res = _call_mcp_tool("create_notebook", {"notebook": {"displayName": display_name.strip()}})
    name = res.get("name", "")
    nb_id = name.split("/")[-1] if "/" in name else name
    return {
        "name": name,
        "id": nb_id,
        "display_name": res.get("displayName") or display_name,
        "web_url": f"https://notebook.google.com/notebook/{nb_id}" if nb_id else "",
    }


def upload_file_to_notebook(
    notebook_name: str,
    file_bytes: bytes,
    filename: str,
    mime_type: str,
) -> dict[str, Any]:
    """로컬 파일(<= 4 MiB)을 지정한 NotebookLM 노트북에 소스로 업로드한다."""
    if len(file_bytes) > MAX_INLINE_UPLOAD_BYTES:
        return {
            "synced": False,
            "reason": "NotebookLM MCP 직접 업로드는 4MB 이하 파일만 지원합니다. (Gemini 분석 기준 DB에는 정상 등록되었습니다.)",
        }

    parent = notebook_name if notebook_name.startswith("notebooks/") else f"notebooks/{notebook_name}"
    encoded = base64.b64encode(file_bytes).decode("ascii")
    try:
        res = _call_mcp_tool(
            "upload_source",
            {
                "parent": parent,
                "displayName": filename[:500],
                "mimeType": mime_type or "application/octet-stream",
                "content": encoded,
            },
        )
        return {
            "synced": True,
            "source_name": res.get("name", ""),
            "display_name": res.get("displayName", filename),
            "state": res.get("state", "PROCESSING"),
        }
    except Exception as exc:
        return {"synced": False, "reason": str(exc)}


def add_text_to_notebook(notebook_name: str, title: str, text_content: str) -> dict[str, Any]:
    """텍스트 형태의 형태소 분석 기준 문서를 NotebookLM 소스로 추가한다."""
    parent = notebook_name if notebook_name.startswith("notebooks/") else f"notebooks/{notebook_name}"
    try:
        res = _call_mcp_tool(
            "create_source",
            {
                "parent": parent,
                "source": {
                    "displayName": title[:500],
                    "textContent": {"content": text_content},
                },
            },
        )
        return {
            "synced": True,
            "source_name": res.get("name", ""),
            "display_name": res.get("displayName", title),
            "state": res.get("state", "ACTIVE"),
        }
    except Exception as exc:
        return {"synced": False, "reason": str(exc)}
