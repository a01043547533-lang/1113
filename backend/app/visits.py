"""방문 통계의 계산 부분(저장·주소와 떨어진 순수 함수).

쿠키를 쓰지 않고, IP 와 브라우저 정보를 저장하지 않는다.
방문자를 가르는 값(visitor)은 (비밀 값 + 날짜 + IP + 브라우저 정보)를 한 방향으로 섞은 것의 앞 16자라서,
원래 IP 를 되찾을 수 없고 날짜가 바뀌면 값도 바뀐다(같은 사람을 여러 날에 걸쳐 따라갈 수 없다).
"""
import hashlib
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
MAX_SECONDS = 30 * 60          # 한 페이지에 머문 시간으로 인정하는 최대
KEEP_DAYS = 180                # 이보다 오래된 기록은 지운다
PERIODS = (7, 30, 90)
DIRECT = "직접 방문"            # 이전 주소가 없을 때(주소 입력, 즐겨찾기, 메신저 앱 등)
RECENT_LIMIT = 50
# 누가 일부러 기록을 쏟아부어도 DB 가 차지 않게 하는 하루 한도(넘으면 조용히 기록하지 않는다)
MAX_PER_VISITOR = 200          # 한 방문자가 하루에 남길 수 있는 줄 수
MAX_PER_DAY = 5000             # 사이트 전체가 하루에 남길 수 있는 줄 수
MAX_BODY = 2048                # /api/hit 요청 본문 크기(바이트)

ALLOWED_PATH = re.compile(r"^/($|guide/([a-z0-9-]+/|page/[0-9]{1,4}/)?$|(privacy|about|contact)/$)")
NO_SLASH = re.compile(r"^/(guide(/[a-z0-9-]+|/page/[0-9]{1,4})?|privacy|about|contact)$")
BOT_RE = re.compile(r"bot|crawl|spider|preview|headless", re.I)
KEYWORD_PARAMS = ("query", "q", "wd")


def visitor_id(secret: str, day: date, ip: str, ua: str) -> str:
    return hashlib.sha256(f"{secret}|{day.isoformat()}|{ip}|{ua}".encode()).hexdigest()[:16]


def is_bot(ua: str) -> bool:
    return not ua or bool(BOT_RE.search(ua))


def clean_path(path) -> str | None:
    """사이트에 실제로 있는 주소 꼴만 받는다(아무 글자열이나 쌓이지 않게)."""
    if not isinstance(path, str) or len(path) > 120:
        return None
    if NO_SLASH.match(path):          # /guide/글주소 처럼 끝 빗금 없이 열어도 같은 페이지로 센다
        path += "/"
    return path if ALLOWED_PATH.match(path) else None


def bare_host(host: str) -> str:
    host = (host or "").lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def parse_referrer(ref, own_host: str) -> tuple[str, str]:
    """이전 주소에서 (누리집 이름, 검색어)만 남긴다. 우리 사이트 안에서 옮겨 다닌 것은 ("", "")."""
    try:
        u = urlparse(ref if isinstance(ref, str) else "")
        if u.scheme not in ("http", "https") or not u.hostname:
            return "", ""
        host = bare_host(u.hostname)
        if host == bare_host(own_host):
            return "", ""
        query = parse_qs(u.query)
        keyword = next((query[k][0].strip() for k in KEYWORD_PARAMS if query.get(k) and query[k][0].strip()), "")
        return host[:100], keyword[:100]
    except ValueError:
        return "", ""


def summarize(rows: list[dict], today: date, days: int) -> dict:
    """방문 기록(한 줄 = 페이지 한 번 열기)을 통계 화면에 보일 꼴로 묶는다."""
    first_day = today - timedelta(days=days - 1)
    rows = sorted((r for r in rows if first_day.isoformat() <= r["day"] <= today.isoformat()), key=lambda r: r["at"])

    per_day_views = Counter(r["day"] for r in rows)
    per_day_visitors = defaultdict(set)
    for r in rows:
        per_day_visitors[r["day"]].add(r["visitor"])
    day_list = [(first_day + timedelta(days=i)).isoformat() for i in range(days)]
    days_out = [{"day": d, "visitors": len(per_day_visitors[d]), "views": per_day_views[d]} for d in day_list]

    def of(d: date) -> dict:
        key = d.isoformat()
        return {"visitors": len(per_day_visitors[key]), "views": per_day_views[key]}

    # 한 사람의 하루 방문을 한 건으로 묶는다(시간 순서)
    grouped: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        grouped[(r["day"], r["visitor"])].append(r)
    visits_out = []
    for group in grouped.values():
        visits_out.append({
            "at": group[0]["at"],
            "ref_host": next((r["ref_host"] for r in group if r["ref_host"]), DIRECT),
            "keyword": next((r["keyword"] for r in group if r["keyword"]), ""),
            "pages": [{"path": r["path"], "seconds": r["seconds"]} for r in group],
            "total_seconds": sum(r["seconds"] for r in group),
        })

    sources = Counter(v["ref_host"] for v in visits_out)
    keywords = Counter(r["keyword"] for r in rows if r["keyword"])
    hours = [0] * 24
    for r in rows:
        hours[datetime.fromisoformat(r["at"]).astimezone(KST).hour] += 1

    views = Counter(r["path"] for r in rows)
    stay = defaultdict(list)
    for r in rows:
        if r["seconds"] > 0:                      # 떠나는 신호가 안 온 줄(0초)은 평균에서 뺀다
            stay[r["path"]].append(r["seconds"])
    pages = [{"path": p, "views": n, "avg_seconds": round(sum(stay[p]) / len(stay[p])) if stay[p] else 0}
             for p, n in sorted(views.items(), key=lambda kv: (-kv[1], kv[0]))]

    return {
        "today": of(today),
        "yesterday": of(today - timedelta(days=1)),
        "days": days_out,
        "sources": [{"ref_host": h, "visitors": n} for h, n in sorted(sources.items(), key=lambda kv: (-kv[1], kv[0]))][:20],
        "keywords": [{"keyword": k, "visits": n} for k, n in sorted(keywords.items(), key=lambda kv: (-kv[1], kv[0]))][:30],
        "hours": hours,
        "pages": pages[:20],
        "recent": sorted(visits_out, key=lambda v: v["at"], reverse=True)[:RECENT_LIMIT],
    }
