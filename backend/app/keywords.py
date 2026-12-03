"""키워드 수집: Google Ads 키워드 플래너(REST)에서 시드마다 키워드 아이디어를 받아 keyword_queue 에 넣는다.

부르는 곳: Vercel Cron(/api/cron/keywords, 매주 월요일 09시 KST)과 내 PC 의 tools/keyword-api/keyword_ideas.py.
조건은 ipsi.blog 의 keyword_ideas.py 와 같다: 한국어(languageConstants/1012), 대한민국(geoTargetConstants/2410), 구글 검색.
  score = 상단 입찰가 상한(원) × ln(월 검색수 + 1), 월 검색수 50 미만은 '제외'.
  같은 키워드는 숫자만 바꾸고 상태(대기·작성중·발행됨·제외)와 글 연결은 그대로 둔다.
  '대기'가 20개 이상 남아 있으면 수집하지 않는다.
인증: refresh token 으로 매번 access token 을 새로 받는다. 개발자 토큰은 2026-09-09 에 폐지되어 보내지 않는다
(구글 문서: 지금은 무시하지만 앞으로 나올 버전에서는 거절할 수 있다).
"""
import asyncio
import math

import httpx

from app.config import Settings

MIN_SEARCHES = 50
ENOUGH_WAITING = 20
MAX_PAGES = 10
TOKEN_URL = "https://oauth2.googleapis.com/token"
DEFAULT_VERSION = "v26"
DEFAULT_CUSTOMER = "6824069909"

# 처음 한 번만 keyword_seeds 에 넣는 시드(이 사이트의 기존 글 주제에서 골랐다). 그 뒤로는 표에서만 읽는다.
# 표에서 지우거나 active 를 끈 시드는 되살아나지 않는다.
DEFAULT_SEEDS = [
    "50대 재취업", "중장년 일자리", "국비지원 교육", "실업급여", "국민내일배움카드",
    "중장년 자격증", "기능사 시험 일정", "기능사 응시료", "지게차 운전기능사", "조리기능사",
    "경비원 일자리", "새일센터 직업교육", "폴리텍 신중년", "노인 일자리",
]


class NotConfigured(Exception):
    """필요한 환경 변수가 비어 있다(메시지에 이름)."""


def score(bid_high: int, searches: int) -> float:
    return round(bid_high * math.log(searches + 1), 2)


def _won(micros) -> int:
    return round(int(micros or 0) / 1_000_000)


def parse_ideas(data: dict, seed: str) -> list[dict]:
    rows = []
    for item in data.get("results", []):
        text = (item.get("text") or "").strip()
        if not text:
            continue
        m = item.get("keywordIdeaMetrics") or {}
        searches = int(m.get("avgMonthlySearches") or 0)
        bid_high = _won(m.get("highTopOfPageBidMicros"))
        rows.append({
            "keyword": text, "avg_monthly_searches": searches, "competition": m.get("competition") or "UNSPECIFIED",
            "bid_low": _won(m.get("lowTopOfPageBidMicros")), "bid_high": bid_high, "score": score(bid_high, searches), "seed": seed,
        })
    return rows


def queue_view(store, site: str, limit: int = 30) -> dict:
    """시드 목록, 상태별 개수, 점수 상위 '대기' 키워드(관리자 화면과 cron 확인용)."""
    return {
        "seeds": store.list_seeds(site),
        "counts": {s: store.count_keywords(site, s) for s in ("대기", "작성중", "발행됨", "제외")},
        "waiting": [{k: r[k] for k in ("keyword", "avg_monthly_searches", "bid_high", "score", "seed")}
                    for r in store.list_keywords(site, "대기", limit=limit)],
        "written": [{k: r[k] for k in ("keyword", "post_id")} for r in store.list_keywords(site, "발행됨", limit=limit)],
    }


def ensure_default_seeds(store, site: str) -> None:
    mark = f"keyword_seeds_inited:{site}"
    if store.get_setting(mark):
        return
    if not store.list_seeds(site):          # 사람이 먼저 넣어 둔 시드가 있으면 그것만 쓴다
        store.add_seeds(site, DEFAULT_SEEDS)
    store.set_setting(mark, "1")


def _require(settings: Settings) -> None:
    for name in ("GOOGLE_ADS_CLIENT_ID", "GOOGLE_ADS_CLIENT_SECRET", "GOOGLE_ADS_REFRESH_TOKEN"):
        if not getattr(settings, name):
            raise NotConfigured(f"{name} 환경 변수가 비어 있습니다.")


async def access_token(settings: Settings, http: httpx.AsyncClient) -> str:
    r = await http.post(TOKEN_URL, data={
        "grant_type": "refresh_token", "client_id": settings.GOOGLE_ADS_CLIENT_ID,
        "client_secret": settings.GOOGLE_ADS_CLIENT_SECRET, "refresh_token": settings.GOOGLE_ADS_REFRESH_TOKEN,
    })
    if r.status_code != 200:
        # 응답 본문에는 비밀값이 없지만, 길게 남기지 않는다
        raise RuntimeError(f"Google 로그인 토큰을 받지 못했습니다({r.status_code}): {r.text[:200]}")
    return r.json()["access_token"]


async def fetch_ideas(settings: Settings, token: str, seed: str, http: httpx.AsyncClient) -> list[dict]:
    customer = (settings.GOOGLE_ADS_CUSTOMER_ID or DEFAULT_CUSTOMER).replace("-", "")
    version = settings.GOOGLE_ADS_API_VERSION or DEFAULT_VERSION      # 환경 변수를 빈 값으로 넣어도 기본값
    url = f"https://googleads.googleapis.com/{version}/customers/{customer}:generateKeywordIdeas"
    headers = {"Authorization": f"Bearer {token}"}
    if settings.GOOGLE_ADS_LOGIN_CUSTOMER_ID:
        headers["login-customer-id"] = settings.GOOGLE_ADS_LOGIN_CUSTOMER_ID.replace("-", "")
    body = {
        "language": "languageConstants/1012",                 # 한국어
        "geoTargetConstants": ["geoTargetConstants/2410"],    # 대한민국
        "keywordPlanNetwork": "GOOGLE_SEARCH",
        "includeAdultKeywords": False,
        "keywordSeed": {"keywords": [seed]},
    }
    rows: list[dict] = []
    for _ in range(MAX_PAGES):
        r = await http.post(url, json=body, headers=headers)
        if r.status_code != 200:
            raise RuntimeError(f"키워드 플래너 요청 실패({r.status_code}, 시드 '{seed}'): {r.text[:300]}")
        data = r.json()
        rows += parse_ideas(data, seed)
        if not data.get("nextPageToken"):
            break
        body["pageToken"] = data["nextPageToken"]
    return rows


async def collect(store, settings: Settings, http: httpx.AsyncClient | None = None, force: bool = False,
                  seeds: list[str] | None = None, pause: float = 1.0) -> dict:
    """수집해서 저장하고 요약을 돌려준다. seeds 를 주면 표 대신 그 시드를 쓴다(내 PC 에서 시험할 때)."""
    site = settings.KEYWORD_SITE or "jobmatch"
    waiting = store.count_keywords(site, "대기")
    if waiting >= ENOUGH_WAITING and not force:
        return {"skipped": True, "waiting": waiting, "reason": f"'대기' 키워드가 {waiting}개 남아 있어 수집하지 않았습니다."}
    _require(settings)
    if seeds is None:
        ensure_default_seeds(store, site)
        seeds = [s["seed"] for s in store.list_seeds(site, active_only=True)]
    if not seeds:
        return {"skipped": True, "waiting": waiting, "reason": "켜져 있는 시드가 없습니다(keyword_seeds 표)."}

    own = http is None
    http = http or httpx.AsyncClient(timeout=30)
    try:
        token = await access_token(settings, http)
        found: dict[str, dict] = {}
        failed = []
        for i, seed in enumerate(seeds):
            if i and pause:
                await asyncio.sleep(pause)      # 키워드 플래너 요청 한도에 걸리지 않게 천천히
            try:
                rows = await fetch_ideas(settings, token, seed, http)
            except RuntimeError as e:
                failed.append({"seed": seed, "error": str(e)[:200]})
                continue
            for r in rows:
                if r["keyword"] not in found or r["score"] > found[r["keyword"]]["score"]:
                    found[r["keyword"]] = r
    finally:
        if own:
            await http.aclose()

    if failed and not found:
        raise RuntimeError(failed[0]["error"])
    rows = sorted(found.values(), key=lambda r: r["score"], reverse=True)
    new, updated = store.upsert_keywords(site, rows, min_searches=MIN_SEARCHES)
    return {
        "skipped": False, "seeds": len(seeds), "found": len(rows), "new": new, "updated": updated,
        "excluded_under_50": sum(1 for r in rows if r["avg_monthly_searches"] < MIN_SEARCHES),
        "waiting_now": store.count_keywords(site, "대기"), "failed_seeds": failed,
        "top": [{k: r[k] for k in ("keyword", "avg_monthly_searches", "bid_high", "score")}
                for r in rows if r["avg_monthly_searches"] >= MIN_SEARCHES][:10],
    }
