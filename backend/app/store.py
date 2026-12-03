"""관리자 페이지의 저장 층.

PgStore 는 Postgres(Neon)에 저장하고, MemoryStore 는 같은 행동을 메모리로 흉내 낸다(시험·내 PC 용).
판단(무엇을 허용할지)은 라우터가 하고, 여기는 넣고 꺼내기만 한다.

글 dict 의 열쇠: slug, title, description, body_md, status('draft'|'published'), published, updated('YYYY-MM-DD' 또는 None),
sort_order, cta_label, cta_url, ever_published, saved_at(ISO 시각).
"""
import re
import ssl
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

from fastapi import Depends

from app.config import Settings, get_settings

SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
GUIDE_FIELDS = ("slug", "title", "description", "body_md", "status", "published", "updated",
                "sort_order", "cta_label", "cta_url", "ever_published")
GUIDE_DEFAULTS = {"title": "", "description": "", "body_md": "", "status": "draft", "published": None, "updated": None,
                  "sort_order": 99, "cta_label": "", "cta_url": "", "ever_published": False}
SCHEMA_FILE = Path(__file__).with_name("schema.sql")
# 키워드 수집이 새로 받을 때마다 바꾸는 열(상태·글 연결은 건드리지 않는다)
KEYWORD_NUMBERS = ("avg_monthly_searches", "competition", "bid_low", "bid_high", "score", "seed")


class SlugTaken(Exception):
    """같은 주소(slug)의 글이 이미 있다."""


class NotFound(Exception):
    """그 주소의 글(또는 그 이메일의 관리자)이 없다."""


class AdminExists(Exception):
    """같은 이메일의 관리자가 이미 있다."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MemoryStore:
    def __init__(self):
        self.guides: dict[str, dict] = {}
        self.failures: list[tuple[str, datetime]] = []
        self.settings: dict[str, str] = {}
        self.admins: dict[str, dict] = {}
        self.visits: dict[str, dict] = {}
        self.keywords: dict[tuple[str, str], dict] = {}
        self.seeds: dict[tuple[str, str], dict] = {}

    # --- 안내 글
    def list_guides(self) -> list[dict]:
        return sorted((dict(g) for g in self.guides.values()), key=lambda g: g["saved_at"], reverse=True)

    def get_guide(self, slug: str) -> dict:
        if slug not in self.guides:
            raise NotFound(slug)
        return dict(self.guides[slug])

    def create_guide(self, data: dict) -> dict:
        if data["slug"] in self.guides:
            raise SlugTaken(data["slug"])
        g = {**GUIDE_DEFAULTS, **{k: data[k] for k in GUIDE_FIELDS if k in data}, "saved_at": _now_iso()}
        self.guides[g["slug"]] = g
        return dict(g)

    def update_guide(self, slug: str, data: dict) -> dict:
        if slug not in self.guides:
            raise NotFound(slug)
        new_slug = data.get("slug", slug)
        if new_slug != slug and new_slug in self.guides:
            raise SlugTaken(new_slug)
        g = self.guides.pop(slug)
        g.update({k: data[k] for k in GUIDE_FIELDS if k in data})
        g["saved_at"] = _now_iso()
        self.guides[g["slug"]] = g
        return dict(g)

    def delete_guide(self, slug: str) -> None:
        if slug not in self.guides:
            raise NotFound(slug)
        del self.guides[slug]

    # --- 로그인 실패 기록
    def count_failures(self, ip: str, since: datetime) -> int:
        return sum(1 for i, at in self.failures if i == ip and at >= since)

    def add_failure(self, ip: str, at: datetime) -> None:
        self.failures.append((ip, at))

    # --- 설정 값(처음 넣기 끝남 표시, 마지막 배포 요청 시각 등)
    def get_setting(self, key: str) -> str | None:
        return self.settings.get(key)

    def set_setting(self, key: str, value: str) -> None:
        self.settings[key] = value


    # --- 일반 관리자(대표는 환경 변수에 있고 여기에 없다)
    def list_admins(self) -> list[dict]:
        return sorted((dict(a) for a in self.admins.values()), key=lambda a: a["email"])

    def get_admin(self, email: str) -> dict | None:
        a = self.admins.get(email)
        return dict(a) if a else None

    def add_admin(self, email: str, password_hash: str) -> None:
        if email in self.admins:
            raise AdminExists(email)
        self.admins[email] = {"email": email, "password_hash": password_hash, "created_at": _now_iso()}

    def set_admin_password(self, email: str, password_hash: str) -> None:
        if email not in self.admins:
            raise NotFound(email)
        self.admins[email]["password_hash"] = password_hash

    def remove_admin(self, email: str) -> None:
        if email not in self.admins:
            raise NotFound(email)
        del self.admins[email]


    # --- 방문 기록(한 줄 = 페이지 한 번 열기). row 의 열쇠: id, day, at, visitor, path, ref_host, keyword, seconds
    def add_visit(self, row: dict, max_per_visitor: int | None = None, max_per_day: int | None = None) -> bool:
        """한도를 넘지 않았으면 넣고 True. 넘었으면 넣지 않고 False."""
        today = [v for v in self.visits.values() if v["day"] == row["day"]]
        if max_per_day is not None and len(today) >= max_per_day:
            return False
        if max_per_visitor is not None and sum(v["visitor"] == row["visitor"] for v in today) >= max_per_visitor:
            return False
        self.visits[row["id"]] = dict(row)
        return True

    def set_visit_seconds(self, visit_id: str, seconds: int) -> None:
        if visit_id in self.visits:
            self.visits[visit_id]["seconds"] = seconds

    def visits_since(self, day: date) -> list[dict]:
        return [dict(v) for v in self.visits.values() if v["day"] >= day.isoformat()]

    def purge_visits(self, before: date) -> None:
        self.visits = {k: v for k, v in self.visits.items() if v["day"] >= before.isoformat()}

    # --- 키워드 대기열(keyword_queue)과 시드(keyword_seeds). 줄의 열쇠는 schema.sql 의 열 이름과 같다.
    def list_seeds(self, site: str, active_only: bool = False) -> list[dict]:
        rows = [s for (st, _), s in self.seeds.items() if st == site and (s["active"] or not active_only)]
        return [{"site": s["site"], "seed": s["seed"], "active": s["active"]} for s in sorted(rows, key=lambda s: s["n"])]

    def add_seeds(self, site: str, seeds: list[str]) -> None:
        for s in seeds:
            self.seeds.setdefault((site, s), {"site": site, "seed": s, "active": True, "n": len(self.seeds)})

    def set_seed_active(self, site: str, seed: str, active: bool) -> None:
        if (site, seed) in self.seeds:
            self.seeds[(site, seed)]["active"] = active

    def delete_seed(self, site: str, seed: str) -> None:
        self.seeds.pop((site, seed), None)

    def count_keywords(self, site: str, status: str) -> int:
        return sum(1 for (st, _), k in self.keywords.items() if st == site and k["status"] == status)

    def list_keywords(self, site: str, status: str | None = None, limit: int = 1000) -> list[dict]:
        rows = [dict(k) for (st, _), k in self.keywords.items() if st == site and (status is None or k["status"] == status)]
        return sorted(rows, key=lambda k: (-k["score"], -k["avg_monthly_searches"], k["keyword"]))[:limit]

    def upsert_keywords(self, site: str, rows: list[dict], min_searches: int = 0) -> tuple[int, int]:
        """없던 키워드는 넣고(검색수가 min_searches 미만이면 '제외'), 있던 키워드는 숫자만 바꾼다. (새로 넣은 수, 바꾼 수)"""
        new = updated = 0
        for r in rows:
            key = (site, r["keyword"])
            numbers = {k: r[k] for k in KEYWORD_NUMBERS}
            if key in self.keywords:
                self.keywords[key].update(numbers, fetched_at=_now_iso())
                updated += 1
            else:
                status = "대기" if r["avg_monthly_searches"] >= min_searches else "제외"
                self.keywords[key] = {"site": site, "keyword": r["keyword"], **numbers, "status": status, "fetched_at": _now_iso(),
                                      "post_id": None, "claimed_at": None, "attempts": 0}
                new += 1
        return new, updated

    def claim_keyword(self, site: str, avoid_seeds: list[str] = ()) -> dict | None:
        """'대기' 중 점수가 가장 높은 키워드를 '작성중'으로 바꿔 돌려준다. avoid_seeds 의 시드에서 나온 키워드는
        다른 시드에 대기 키워드가 없을 때만 고른다. 없으면 None."""
        rows = self.list_keywords(site, "대기")
        if not rows:
            return None
        best = min(rows, key=lambda r: (r["seed"] in avoid_seeds, -r["score"], -r["avg_monthly_searches"], r["keyword"]))
        k = self.keywords[(site, best["keyword"])]
        self.claim_seq = getattr(self, "claim_seq", 0) + 1
        k.update(status="작성중", claimed_at=datetime.now(timezone.utc), seq=self.claim_seq)
        return dict(k)

    def recent_written_seeds(self, site: str, n: int) -> list[str]:
        """최근에 글을 쓴(발행됨) 키워드 n 개의 시드(최근 순, 겹치면 하나만)."""
        rows = sorted((k for (st, _), k in self.keywords.items() if st == site and k["status"] == "발행됨" and k.get("claimed_at")),
                      key=lambda k: (k["claimed_at"], k.get("seq", 0)), reverse=True)[:n]
        return list(dict.fromkeys(k["seed"] for k in rows))

    def set_keyword_status(self, site: str, keyword: str, status: str, post_id: str | None = None, attempts: int | None = None) -> None:
        k = self.keywords[(site, keyword)]
        k["status"] = status
        if post_id is not None:
            k["post_id"] = post_id
        if attempts is not None:
            k["attempts"] = attempts

    def release_stale_claims(self, site: str, minutes: int) -> int:
        """'작성중'인 채로 minutes 분이 지난 키워드(함수가 중간에 끊긴 경우)를 '대기'로 돌린다."""
        limit = datetime.now(timezone.utc) - timedelta(minutes=minutes)
        n = 0
        for (st, _), k in self.keywords.items():
            if st == site and k["status"] == "작성중" and k["claimed_at"] and k["claimed_at"] <= limit:
                k["status"] = "대기"
                n += 1
        return n


def _connect(database_url: str):
    """요청마다 새로 연결한다(Vercel 함수는 연결을 오래 들고 있을 수 없다)."""
    import pg8000.native
    u = urlparse(database_url)
    return pg8000.native.Connection(
        user=unquote(u.username or ""), password=unquote(u.password or ""), host=u.hostname, port=u.port or 5432,
        database=u.path.lstrip("/"), ssl_context=False if u.hostname in ("localhost", "127.0.0.1") else ssl.create_default_context(),
        timeout=15,
    )


def schema_statements() -> list[str]:
    lines = [ln for ln in SCHEMA_FILE.read_text(encoding="utf-8").splitlines() if not ln.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


class PgStore:
    _ready: set[str] = set()   # 이 프로세스에서 표를 이미 확인한 DB

    def __init__(self, database_url: str, connect=_connect):
        self.url = database_url
        self._connect = connect

    def _run(self, sql: str, **params) -> list[dict]:
        conn = self._connect(self.url)
        try:
            if self.url not in PgStore._ready:
                for stmt in schema_statements():
                    conn.run(stmt)
                PgStore._ready.add(self.url)
            rows = conn.run(sql, **params)
            names = [c["name"] for c in (conn.columns or [])]
            return [dict(zip(names, r)) for r in (rows or [])]
        finally:
            conn.close()

    @staticmethod
    def _guide(row: dict) -> dict:
        g = dict(row)
        for k in ("published", "updated"):
            g[k] = g[k].isoformat() if isinstance(g.get(k), date) else g.get(k)
        if isinstance(g.get("saved_at"), datetime):
            g["saved_at"] = g["saved_at"].astimezone(timezone.utc).isoformat(timespec="seconds")
        g.pop("created_at", None)
        return g

    # --- 안내 글
    def list_guides(self) -> list[dict]:
        return [self._guide(r) for r in self._run("SELECT * FROM guides ORDER BY saved_at DESC")]

    def get_guide(self, slug: str) -> dict:
        rows = self._run("SELECT * FROM guides WHERE slug = :slug", slug=slug)
        if not rows:
            raise NotFound(slug)
        return self._guide(rows[0])

    def create_guide(self, data: dict) -> dict:
        g = {**GUIDE_DEFAULTS, **{k: data[k] for k in GUIDE_FIELDS if k in data}}
        cols = ", ".join(GUIDE_FIELDS)
        vals = ", ".join(f":{k}" for k in GUIDE_FIELDS)
        rows = self._run(f"INSERT INTO guides ({cols}) VALUES ({vals}) ON CONFLICT (slug) DO NOTHING RETURNING *", **_dates(g))
        if not rows:
            raise SlugTaken(g["slug"])
        return self._guide(rows[0])

    def update_guide(self, slug: str, data: dict) -> dict:
        changes = {k: data[k] for k in GUIDE_FIELDS if k in data}
        new_slug = changes.get("slug", slug)
        if new_slug != slug and self._run("SELECT 1 FROM guides WHERE slug = :slug", slug=new_slug):
            raise SlugTaken(new_slug)
        sets = ", ".join(f"{k} = :{k}" for k in changes) + (", " if changes else "") + "saved_at = now()"
        rows = self._run(f"UPDATE guides SET {sets} WHERE slug = :old_slug RETURNING *", old_slug=slug, **_dates(changes))
        if not rows:
            raise NotFound(slug)
        return self._guide(rows[0])

    def delete_guide(self, slug: str) -> None:
        if not self._run("DELETE FROM guides WHERE slug = :slug RETURNING slug", slug=slug):
            raise NotFound(slug)

    # --- 로그인 실패 기록
    def count_failures(self, ip: str, since: datetime) -> int:
        return self._run("SELECT count(*) AS n FROM login_attempts WHERE ip = :ip AND at >= :since", ip=ip, since=since)[0]["n"]

    def add_failure(self, ip: str, at: datetime) -> None:
        self._run("INSERT INTO login_attempts (ip, at) VALUES (:ip, :at)", ip=ip, at=at)
        self._run("DELETE FROM login_attempts WHERE at < now() - interval '1 day'")

    # --- 설정 값
    def get_setting(self, key: str) -> str | None:
        rows = self._run("SELECT value FROM settings WHERE key = :key", key=key)
        return rows[0]["value"] if rows else None

    def set_setting(self, key: str, value: str) -> None:
        self._run("INSERT INTO settings (key, value) VALUES (:key, :value) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
                  key=key, value=value)


    # --- 일반 관리자
    @staticmethod
    def _admin(row: dict) -> dict:
        a = dict(row)
        if isinstance(a.get("created_at"), datetime):
            a["created_at"] = a["created_at"].astimezone(timezone.utc).isoformat(timespec="seconds")
        return a

    def list_admins(self) -> list[dict]:
        return [self._admin(r) for r in self._run("SELECT * FROM admins ORDER BY email")]

    def get_admin(self, email: str) -> dict | None:
        rows = self._run("SELECT * FROM admins WHERE email = :email", email=email)
        return self._admin(rows[0]) if rows else None

    def add_admin(self, email: str, password_hash: str) -> None:
        if not self._run("INSERT INTO admins (email, password_hash) VALUES (:email, :hash) ON CONFLICT (email) DO NOTHING RETURNING email",
                         email=email, hash=password_hash):
            raise AdminExists(email)

    def set_admin_password(self, email: str, password_hash: str) -> None:
        if not self._run("UPDATE admins SET password_hash = :hash WHERE email = :email RETURNING email", email=email, hash=password_hash):
            raise NotFound(email)

    def remove_admin(self, email: str) -> None:
        if not self._run("DELETE FROM admins WHERE email = :email RETURNING email", email=email):
            raise NotFound(email)


    # --- 방문 기록
    def add_visit(self, row: dict, max_per_visitor: int | None = None, max_per_day: int | None = None) -> bool:
        """한도를 넘지 않았으면 넣고 True. 넘었으면 넣지 않고 False. (세는 것과 넣는 것을 한 문장으로)"""
        big = 2_000_000_000
        added = self._run(
            "INSERT INTO visits (id, day, at, visitor, path, ref_host, keyword, seconds) "
            "SELECT CAST(:id AS text), CAST(:day AS date), CAST(:at AS timestamptz), CAST(:visitor AS text), CAST(:path AS text), "
            "       CAST(:ref_host AS text), CAST(:keyword AS text), CAST(:seconds AS integer) "
            "WHERE (SELECT count(*) FROM visits WHERE day = CAST(:day AS date)) < CAST(:max_day AS integer) "
            "  AND (SELECT count(*) FROM visits WHERE day = CAST(:day AS date) AND visitor = CAST(:visitor AS text)) < CAST(:max_visitor AS integer) "
            "RETURNING id",
            **{**row, "day": date.fromisoformat(row["day"]), "at": datetime.fromisoformat(row["at"]),
               "max_day": max_per_day if max_per_day is not None else big,
               "max_visitor": max_per_visitor if max_per_visitor is not None else big})
        return bool(added)

    def set_visit_seconds(self, visit_id: str, seconds: int) -> None:
        self._run("UPDATE visits SET seconds = :seconds WHERE id = :id", id=visit_id, seconds=seconds)

    def visits_since(self, day: date) -> list[dict]:
        rows = self._run("SELECT * FROM visits WHERE day >= :day ORDER BY at", day=day)
        return [{**r, "day": r["day"].isoformat(), "at": r["at"].astimezone(timezone.utc).isoformat(timespec="seconds")} for r in rows]

    def purge_visits(self, before: date) -> None:
        self._run("DELETE FROM visits WHERE day < :day", day=before)

    # --- 키워드 대기열과 시드
    @staticmethod
    def _kw(row: dict) -> dict:
        k = dict(row)
        k["score"] = float(k["score"])
        for f in ("fetched_at", "claimed_at"):
            if isinstance(k.get(f), datetime):
                k[f] = k[f].astimezone(timezone.utc).isoformat(timespec="seconds")
        return k

    def list_seeds(self, site: str, active_only: bool = False) -> list[dict]:
        rows = self._run("SELECT site, seed, active FROM keyword_seeds WHERE site = :site"
                         + (" AND active" if active_only else "") + " ORDER BY created_at, seed", site=site)
        return [dict(r) for r in rows]

    def add_seeds(self, site: str, seeds: list[str]) -> None:
        for s in seeds:
            self._run("INSERT INTO keyword_seeds (site, seed) VALUES (:site, :seed) ON CONFLICT (site, seed) DO NOTHING", site=site, seed=s)

    def set_seed_active(self, site: str, seed: str, active: bool) -> None:
        self._run("UPDATE keyword_seeds SET active = :active WHERE site = :site AND seed = :seed", site=site, seed=seed, active=active)

    def delete_seed(self, site: str, seed: str) -> None:
        self._run("DELETE FROM keyword_seeds WHERE site = :site AND seed = :seed", site=site, seed=seed)

    def count_keywords(self, site: str, status: str) -> int:
        return self._run("SELECT count(*) AS n FROM keyword_queue WHERE site = :site AND status = :status", site=site, status=status)[0]["n"]

    def list_keywords(self, site: str, status: str | None = None, limit: int = 1000) -> list[dict]:
        extra = {"status": status} if status else {}
        rows = self._run("SELECT * FROM keyword_queue WHERE site = :site" + (" AND status = :status" if status else "")
                         + " ORDER BY score DESC, avg_monthly_searches DESC, keyword LIMIT :limit", site=site, limit=limit, **extra)
        return [self._kw(r) for r in rows]

    def upsert_keywords(self, site: str, rows: list[dict], min_searches: int = 0) -> tuple[int, int]:
        """키워드가 수천 개라 한 줄씩 넣으면(줄마다 연결) Vercel 시간 한도를 넘는다. 500개씩 한 문장으로 넣는다."""
        new = updated = 0
        for start in range(0, len(rows), 500):
            batch = rows[start:start + 500]
            got = self._run(
                "INSERT INTO keyword_queue (site, keyword, avg_monthly_searches, competition, bid_low, bid_high, score, seed, status) "
                "SELECT CAST(:site AS text), k, n, c, lo, hi, s, sd, "
                "       CASE WHEN n >= CAST(:min AS integer) THEN '대기' ELSE '제외' END "
                "FROM unnest(CAST(:k AS text[]), CAST(:n AS integer[]), CAST(:c AS text[]), CAST(:lo AS integer[]), "
                "            CAST(:hi AS integer[]), CAST(:s AS numeric[]), CAST(:sd AS text[])) AS t(k, n, c, lo, hi, s, sd) "
                "ON CONFLICT (site, keyword) DO UPDATE SET avg_monthly_searches = EXCLUDED.avg_monthly_searches, "
                "  competition = EXCLUDED.competition, bid_low = EXCLUDED.bid_low, bid_high = EXCLUDED.bid_high, "
                "  score = EXCLUDED.score, seed = EXCLUDED.seed, fetched_at = now() "
                "RETURNING (xmax = 0) AS inserted",
                site=site, min=min_searches,
                k=[r["keyword"] for r in batch], n=[int(r["avg_monthly_searches"]) for r in batch],
                c=[r["competition"] for r in batch], lo=[int(r["bid_low"]) for r in batch], hi=[int(r["bid_high"]) for r in batch],
                s=[str(r["score"]) for r in batch], sd=[r["seed"] for r in batch])
            inserted = sum(1 for g in got if g["inserted"])
            new += inserted
            updated += len(got) - inserted
        return new, updated

    def claim_keyword(self, site: str, avoid_seeds: list[str] = ()) -> dict | None:
        # 피할 시드에서 나온 키워드를 뒤로 보낸다(다른 시드가 없으면 그래도 고른다). 빈 배열은 형식을 못 정해서 자리 값을 넣는다
        rows = self._run(
            "UPDATE keyword_queue SET status = '작성중', claimed_at = clock_timestamp() "
            "WHERE site = :site AND keyword = (SELECT keyword FROM keyword_queue WHERE site = :site AND status = '대기' "
            "  ORDER BY (seed = ANY(CAST(:avoid AS text[]))), score DESC, avg_monthly_searches DESC, keyword "
            "  LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING *", site=site, avoid=list(avoid_seeds) or ["(없음)"])
        return self._kw(rows[0]) if rows else None

    def recent_written_seeds(self, site: str, n: int) -> list[str]:
        rows = self._run("SELECT seed FROM keyword_queue WHERE site = :site AND status = '발행됨' AND claimed_at IS NOT NULL "
                         "ORDER BY claimed_at DESC, keyword LIMIT :n", site=site, n=n)
        return list(dict.fromkeys(r["seed"] for r in rows))

    def set_keyword_status(self, site: str, keyword: str, status: str, post_id: str | None = None, attempts: int | None = None) -> None:
        self._run("UPDATE keyword_queue SET status = :status, post_id = COALESCE(CAST(:post_id AS text), post_id), "
                  "attempts = COALESCE(CAST(:attempts AS integer), attempts) WHERE site = :site AND keyword = :keyword",
                  site=site, keyword=keyword, status=status, post_id=post_id, attempts=attempts)

    def release_stale_claims(self, site: str, minutes: int) -> int:
        rows = self._run("UPDATE keyword_queue SET status = '대기' WHERE site = :site AND status = '작성중' "
                         "AND claimed_at <= now() - make_interval(mins => CAST(:minutes AS integer)) RETURNING keyword",
                         site=site, minutes=minutes)
        return len(rows)


def _dates(d: dict) -> dict:
    """'YYYY-MM-DD' 글자열을 date 로(DB 의 date 열에 넣기 위해)."""
    out = dict(d)
    for k in ("published", "updated"):
        if isinstance(out.get(k), str):
            out[k] = date.fromisoformat(out[k])
    return out


def get_store(settings: Settings = Depends(get_settings)):
    """DB 가 연결되지 않았으면 None. 관리자 주소는 auth.require_configured 가 먼저 503 으로 막고,
    방문 기록(/api/hit)은 None 이면 조용히 넘어간다."""
    return PgStore(settings.DATABASE_URL) if settings.DATABASE_URL else None
