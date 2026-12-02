"""방문 기록 받기(/api/hit). 로그인 없이 누구나 부르므로, 무슨 일이 있어도 방문자에게 오류를 보이지 않는다."""
import json
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request, Response

from app import visits
from app.config import Settings, get_settings
from app.routers.admin import client_ip
from app.store import get_store

router = APIRouter(prefix="/api", tags=["hit"])
NOTHING = {"id": None}


async def read_json(request: Request) -> dict:
    """본문을 JSON 으로 읽는다. sendBeacon 은 text/plain 으로 보내므로 Content-Type 을 따지지 않는다."""
    try:
        raw = await request.body()
        if len(raw) > visits.MAX_BODY:
            return {}
        data = json.loads(raw or b"null")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


@router.post("/hit")
async def hit(request: Request, settings: Settings = Depends(get_settings), store=Depends(get_store)):
    data = await read_json(request)
    ua = request.headers.get("user-agent", "")
    path = visits.clean_path(data.get("path"))
    # 비밀 값이 없으면 방문자 구분 값을 안전하게 만들 수 없으므로 아예 기록하지 않는다
    if store is None or not settings.SESSION_SECRET or path is None or visits.is_bot(ua):
        return NOTHING
    now = datetime.now(timezone.utc)
    day = now.astimezone(visits.KST).date()
    own_host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
    ref_host, keyword = visits.parse_referrer(data.get("ref"), own_host)
    row = {
        "id": secrets.token_urlsafe(12), "day": day.isoformat(), "at": now.isoformat(timespec="seconds"),
        # IP 와 브라우저 정보는 이 값을 만드는 데만 쓰고 저장하지 않는다
        "visitor": visits.visitor_id(settings.SESSION_SECRET, day, client_ip(request), ua),
        "path": path, "ref_host": ref_host, "keyword": keyword, "seconds": 0,
    }
    try:
        added = store.add_visit(row, max_per_visitor=visits.MAX_PER_VISITOR, max_per_day=visits.MAX_PER_DAY)
    except Exception:
        return NOTHING
    return {"id": row["id"]} if added else NOTHING


@router.post("/hit/leave", status_code=204)
async def leave(request: Request, store=Depends(get_store)):
    data = await read_json(request)
    vid, seconds = data.get("id"), data.get("seconds")
    if store is not None and isinstance(vid, str) and len(vid) <= 40 and type(seconds) is int and seconds > 0:
        try:
            store.set_visit_seconds(vid, min(seconds, visits.MAX_SECONDS))
        except Exception:
            pass
    return Response(status_code=204)
