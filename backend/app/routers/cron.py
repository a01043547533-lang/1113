"""Vercel Cron 이 부르는 주소. 서버에서만 돌고, 인증값은 서버 환경 변수에만 있다(브라우저 코드에 없음).

Vercel 은 cron 을 부를 때 환경 변수 CRON_SECRET 을 'Authorization: Bearer <값>' 으로 붙여 보낸다.
값이 맞지 않으면 401, CRON_SECRET 이 비어 있으면 503 으로 아무것도 실행하지 않는다.
일정은 vercel.json 의 crons(UTC 기준):
  /api/cron/keywords  매주 월요일 00:00 UTC = 09:00 KST  키워드 수집
  /api/cron/write     매일 22:00 UTC = 다음 날 07:00 KST   글 1편 '검토 대기'로 저장
"""
import hmac

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app import autowrite, keywords
from app.config import Settings, get_settings
from app.store import get_store

router = APIRouter(prefix="/api/cron", tags=["cron"])


def require_cron(request: Request, settings: Settings = Depends(get_settings)) -> None:
    if not settings.CRON_SECRET:
        raise HTTPException(503, "CRON_SECRET 이 설정되지 않아 실행하지 않습니다.")
    given = request.headers.get("authorization", "")
    if not hmac.compare_digest(given.encode(), f"Bearer {settings.CRON_SECRET}".encode()):
        raise HTTPException(401, "권한이 없습니다.")


def _store_or_503(store):
    if store is None:
        raise HTTPException(503, "DB(DATABASE_URL)가 연결되지 않았습니다.")
    return store


@router.get("/keywords", dependencies=[Depends(require_cron)])
async def collect_keywords(response: Response, settings: Settings = Depends(get_settings), store=Depends(get_store)):
    response.headers["Cache-Control"] = "no-store"
    try:
        return await keywords.collect(_store_or_503(store), settings)
    except keywords.NotConfigured as e:
        raise HTTPException(503, str(e))
    except RuntimeError as e:
        raise HTTPException(502, str(e))


@router.get("/queue", dependencies=[Depends(require_cron)])
def queue(response: Response, settings: Settings = Depends(get_settings), store=Depends(get_store)):
    """읽기만 한다: 시드·상태별 개수·점수 상위 대기 키워드."""
    response.headers["Cache-Control"] = "no-store"
    return keywords.queue_view(_store_or_503(store), settings.KEYWORD_SITE or "jobmatch")


@router.get("/write", dependencies=[Depends(require_cron)])
async def write_post(response: Response, settings: Settings = Depends(get_settings), store=Depends(get_store)):
    response.headers["Cache-Control"] = "no-store"
    try:
        return await autowrite.write_one(_store_or_503(store), settings)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"글을 쓰지 못했습니다: {str(e)[:300]}")
