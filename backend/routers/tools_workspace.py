import fnmatch
import errno
import json
import os
import re
import shutil
import sqlite3
import subprocess
from datetime import date, datetime, time
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_ollama import ChatOllama
from pydantic import BaseModel, Field
from send2trash import send2trash

from config.settings import DEFAULT_PROFILE, MODEL_PROFILES
from tools import browser, web_shopping

router = APIRouter(tags=["tools-workspace"])


class BrowserQuery(BaseModel):
    keyword: str = ""
    domain: str = ""
    start: date | None = None
    end: date | None = None
    sort: Literal["recent", "visits"] = "recent"


class ShoppingQuery(BaseModel):
    query: str = Field(min_length=1, max_length=300)
    min_price: int | None = Field(default=None, ge=0)
    max_price: int | None = Field(default=None, ge=0)
    sort: Literal["price", "popular", "recent"] = "popular"


class FilesQuery(BaseModel):
    path: str = Field(min_length=1)
    pattern: str = ""
    extension: str = ""
    start: date | None = None
    end: date | None = None
    min_size: int | None = Field(default=None, ge=0)
    max_size: int | None = Field(default=None, ge=0)
    recursive: bool = True


class FileAction(BaseModel):
    path: str = Field(min_length=1)


class MoveAction(FileAction):
    destination: str = Field(min_length=1)


class DeleteAction(FileAction):
    mode: Literal["trash", "permanent"]
    confirmed: Literal[True]


class AssistantQuery(BaseModel):
    tool: Literal["browser", "shopping", "files"]
    message: str = Field(min_length=1, max_length=4000)
    filters: dict = Field(default_factory=dict)
    results: list[dict] = Field(default_factory=list, max_length=30)
    history: list[dict] = Field(default_factory=list, max_length=12)


def _validate_dates(start, end):
    if start and end and start > end:
        raise HTTPException(422, "시작일이 종료일보다 늦습니다.")


def _check_origin(request: Request):
    origin = request.headers.get("origin")
    if origin:
        parsed = urlsplit(origin)
        if parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1", "::1"} or parsed.port not in {5173, 8000}:
            raise HTTPException(403, "허용되지 않은 요청 출처입니다.")


def _file_path(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise HTTPException(422, "절대 파일 경로가 필요합니다.")
    if path.is_symlink() or not path.is_file():
        raise HTTPException(400, "일반 파일만 사용할 수 있습니다.")
    return path


@router.post("/api/tools/browser/search")
def browser_search(query: BrowserQuery):
    _validate_dates(query.start, query.end)
    path = Path(browser._get_chrome_history_path())
    if not path.is_file():
        raise HTTPException(404, "Chrome 방문 기록을 찾을 수 없습니다.")
    clauses = ["is_localhost_url(url)=0", "(title LIKE ? OR url LIKE ?)", "domain_matches(url, ?)=1"]
    params = [f"%{query.keyword.strip()}%", f"%{query.keyword.strip()}%", query.domain.strip().lower()]
    if query.start:
        clauses.append("last_visit_time >= ?")
        params.append(browser._to_webkit_timestamp(datetime.combine(query.start, time.min)))
    if query.end:
        clauses.append("last_visit_time <= ?")
        params.append(browser._to_webkit_timestamp(datetime.combine(query.end, time.max)))
    order = "visit_count DESC, last_visit_time DESC" if query.sort == "visits" else "last_visit_time DESC"
    try:
        connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=1)
        try:
            connection.create_function("is_localhost_url", 1, browser._is_localhost_url)
            def domain_matches(url, domain):
                try:
                    host = (urlsplit(url).hostname or "").lower()
                    return not domain or host == domain or host.endswith("." + domain)
                except ValueError:
                    return False
            connection.create_function("domain_matches", 2, domain_matches)
            rows = connection.execute(f"SELECT title,url,visit_count,datetime(last_visit_time / 1000000 - 11644473600,'unixepoch','localtime') FROM urls WHERE {' AND '.join(clauses)} ORDER BY {order} LIMIT 200", params).fetchall()
        finally:
            connection.close()
    except sqlite3.Error as error:
        raise HTTPException(503, f"브라우저 기록 조회 실패: {error}") from error
    return {"items": [{"title": title or "(제목 없음)", "url": url, "visits": visits, "visited_at": visited} for title, url, visits, visited in rows if urlsplit(url).scheme in {"http", "https"}]}


@router.post("/api/tools/shopping/search")
def shopping_search(query: ShoppingQuery):
    if query.min_price is not None and query.max_price is not None and query.min_price > query.max_price:
        raise HTTPException(422, "최소 가격이 최대 가격보다 큽니다.")
    try:
        items, source = web_shopping._collect_shopping_raw(query.query.strip())
    except Exception as error:
        raise HTTPException(502, f"상품 검색 실패: {error}") from error
    results = []
    for item in items:
        digits = re.sub(r"[^0-9]", "", str(item.get("price") or ""))
        price = int(digits) if digits else None
        if query.min_price is not None and (price is None or price < query.min_price):
            continue
        if query.max_price is not None and (price is None or price > query.max_price):
            continue
        results.append({**item, "price_value": price})
    if query.sort == "price":
        results.sort(key=lambda item: (item["price_value"] is None, item["price_value"] or 0))
    return {"items": results, "source": source, "sort_notice": "수집처에서 인기순·최신순 정보를 제공하지 않아 검색 결과 순서로 표시합니다." if query.sort != "price" else None}


@router.post("/api/tools/files/search")
def files_search(query: FilesQuery):
    _validate_dates(query.start, query.end)
    if query.min_size is not None and query.max_size is not None and query.min_size > query.max_size:
        raise HTTPException(422, "최소 크기가 최대 크기보다 큽니다.")
    root = Path(query.path).expanduser()
    if not root.is_absolute() or not root.is_dir():
        raise HTTPException(422, "존재하는 폴더의 절대 경로가 필요합니다.")
    extension = query.extension.strip().lower().lstrip(".")
    matches = []
    scanned = 0
    for folder, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [name for name in dirs if not Path(folder, name).is_symlink()] if query.recursive else []
        for name in names:
            scanned += 1
            if scanned > 50000 or len(matches) >= 500:
                return {"items": matches, "truncated": True}
            path = Path(folder, name)
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                if query.pattern and not fnmatch.fnmatch(name.lower(), query.pattern.lower()):
                    continue
                if extension and path.suffix.lower() != "." + extension:
                    continue
                stat = path.stat()
                modified = datetime.fromtimestamp(stat.st_mtime)
                if (query.start and modified.date() < query.start) or (query.end and modified.date() > query.end):
                    continue
                if (query.min_size is not None and stat.st_size < query.min_size) or (query.max_size is not None and stat.st_size > query.max_size):
                    continue
                matches.append({"name": name, "path": str(path), "size": stat.st_size, "modified": modified.isoformat(timespec="seconds")})
            except OSError:
                continue
    return {"items": matches, "truncated": False}


@router.post("/api/files/open")
def file_open(action: FileAction, request: Request):
    _check_origin(request)
    path = _file_path(action.path)
    if os.name != "nt":
        raise HTTPException(501, "이 기능은 Windows에서 지원됩니다.")
    os.startfile(str(path))
    return {"ok": True}


@router.post("/api/files/reveal")
def file_reveal(action: FileAction, request: Request):
    _check_origin(request)
    path = _file_path(action.path)
    if os.name != "nt":
        raise HTTPException(501, "이 기능은 Windows에서 지원됩니다.")
    subprocess.Popen(["explorer.exe", "/select," + str(path)])
    return {"ok": True}


@router.post("/api/files/move")
def file_move(action: MoveAction, request: Request):
    _check_origin(request)
    path = _file_path(action.path)
    destination = Path(action.destination).expanduser()
    if not destination.is_absolute() or not destination.is_dir() or destination.is_symlink():
        raise HTTPException(422, "존재하는 대상 폴더의 절대 경로가 필요합니다.")
    target = destination / path.name
    try:
        try:
            os.link(path, target)
        except OSError as error:
            if error.errno != errno.EXDEV:
                raise
            with path.open("rb") as source:
                source_stat = os.fstat(source.fileno())
                created = False
                try:
                    with target.open("xb") as output:
                        created = True
                        shutil.copyfileobj(source, output)
                    shutil.copystat(path, target, follow_symlinks=False)
                    current = path.stat()
                    if (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns) != (source_stat.st_dev, source_stat.st_ino, source_stat.st_size, source_stat.st_mtime_ns):
                        raise OSError("복사 중 원본 파일이 변경되었습니다.")
                except Exception:
                    if created and target.exists():
                        target.unlink()
                    raise
        try:
            path.unlink()
        except OSError:
            target.unlink()
            raise
    except FileExistsError as error:
        raise HTTPException(409, "같은 이름의 파일이 이미 있습니다.") from error
    except OSError as error:
        raise HTTPException(400, f"파일 이동 실패: {error}") from error
    return {"ok": True, "path": str(target)}


@router.post("/api/files/delete")
def file_delete(action: DeleteAction, request: Request):
    _check_origin(request)
    path = _file_path(action.path)
    try:
        if action.mode == "trash":
            send2trash(str(path))
        else:
            path.unlink()
    except OSError as error:
        raise HTTPException(400, f"파일 삭제 실패: {error}") from error
    return {"ok": True}


@router.post("/api/tools/assistant")
def assistant(query: AssistantQuery):
    fields = {"browser": BrowserQuery, "shopping": ShoppingQuery, "files": FilesQuery}[query.tool]
    allowed = set(fields.model_fields)
    profile = MODEL_PROFILES[DEFAULT_PROFILE]
    model = ChatOllama(model=profile["name"], temperature=0.1, num_ctx=profile.get("options", {}).get("num_ctx", 16384), num_predict=800, format="json", reasoning=False)
    prompt = "도구 보조자입니다. 사용자의 자연어를 필터 JSON으로 변환하거나 결과를 간결하게 설명하세요. 도구를 실행하거나 삭제를 제안하지 마세요. 응답 형식: {\"message\":\"설명\",\"filters\":{}}. 허용 필드: " + ", ".join(sorted(allowed))
    try:
        response = model.invoke([SystemMessage(content=prompt), HumanMessage(content=json.dumps({"message": query.message, "filters": query.filters, "results": query.results, "history": query.history}, ensure_ascii=False))])
        result = json.loads(response.content)
        if not isinstance(result, dict) or not isinstance(result.get("filters", {}), dict):
            raise ValueError("Invalid assistant response")
        return {"message": str(result.get("message", "")), "filters": {key: value for key, value in result.get("filters", {}).items() if key in allowed and isinstance(value, (str, int, float, bool, type(None)))}}
    except Exception as error:
        raise HTTPException(502, f"보조 채팅 실패: {error}") from error