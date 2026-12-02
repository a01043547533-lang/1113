import json
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app import visits

KST = ZoneInfo("Asia/Seoul")
TODAY = datetime.now(KST).date()
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130.0 Safari/537.36"


def hit(client, path="/guide/abc/", ref="", ip="1.1.1.1", ua=UA):
    return client.post("/api/hit", json={"path": path, "ref": ref}, headers={"x-forwarded-for": ip, "user-agent": ua})


def stats(owner, days=7):
    return owner.client.get(f"/api/admin/stats?days={days}").json()


# --- 순수 함수

def test_visitor_id_is_stable_within_a_day_and_changes_the_next_day():
    a = visits.visitor_id("secret", date(2026, 12, 2), "1.2.3.4", UA)
    assert a == visits.visitor_id("secret", date(2026, 12, 2), "1.2.3.4", UA)
    assert a != visits.visitor_id("secret", date(2026, 12, 3), "1.2.3.4", UA)
    assert a != visits.visitor_id("secret", date(2026, 12, 2), "1.2.3.5", UA)
    assert a != visits.visitor_id("other", date(2026, 12, 2), "1.2.3.4", UA)
    assert len(a) == 16 and "1.2.3.4" not in a


@pytest.mark.parametrize("ref, expected", [
    ("https://search.naver.com/search.naver?query=%EC%A7%80%EA%B2%8C%EC%B0%A8", ("search.naver.com", "지게차")),
    ("https://www.google.com/", ("google.com", "")),
    ("https://search.daum.net/search?w=tot&q=50%EB%8C%80+%EC%9E%90%EA%B2%A9%EC%A6%9D", ("search.daum.net", "50대 자격증")),
    ("https://m.blog.naver.com/someone/123", ("m.blog.naver.com", "")),
    ("https://jobmatch50.biz/guide/", ("", "")),
    ("https://www.jobmatch50.biz/", ("", "")),
    ("", ("", "")),
    ("not a url", ("", "")),
    ("javascript:alert(1)", ("", "")),
])
def test_parse_referrer(ref, expected):
    assert visits.parse_referrer(ref, "jobmatch50.biz") == expected


def test_keyword_is_cut_at_100_characters():
    host, keyword = visits.parse_referrer("https://search.naver.com/search.naver?query=" + "가" * 300, "jobmatch50.biz")
    assert host == "search.naver.com" and len(keyword) == 100


@pytest.mark.parametrize("path, ok", [
    ("/", True), ("/guide/", True), ("/guide/my-post-1/", True), ("/privacy/", True), ("/about/", True), ("/contact/", True),
    ("/admin/", False), ("/x", False), ("/guide/My Post/", False), ("/guide/a/b/", False), ("/" + "a" * 300, False), (None, False), (5, False),
])
def test_clean_path(path, ok):
    assert (visits.clean_path(path) is not None) is ok


@pytest.mark.parametrize("ua, bot", [
    (UA, False), ("Mozilla/5.0 (compatible; Googlebot/2.1)", True), ("Yeti/1.1 (NaverCorp; crawler)", True),
    ("facebookexternalhit/1.1 link preview", True), ("HeadlessChrome/120", True), ("", True),
])
def test_is_bot(ua, bot):
    assert visits.is_bot(ua) is bot


def row(visitor, at, path="/", ref="", keyword="", seconds=0):
    return {"id": f"{visitor}-{at.isoformat()}", "day": at.astimezone(KST).date().isoformat(), "at": at.isoformat(),
            "visitor": visitor, "path": path, "ref_host": ref, "keyword": keyword, "seconds": seconds}


def test_summarize_fills_empty_days_and_counts_visitors():
    noon = datetime.combine(TODAY, datetime.min.time(), KST).replace(hour=12)
    rows = [
        row("aaa", noon, "/", "search.naver.com", "지게차", 30),
        row("aaa", noon + timedelta(minutes=1), "/guide/abc/", "", "", 0),
        row("bbb", noon + timedelta(hours=2), "/guide/abc/", "", "", 90),
        row("ccc", noon - timedelta(days=1), "/", "google.com", "", 10),
    ]
    s = visits.summarize(rows, TODAY, 7)
    assert len(s["days"]) == 7 and s["days"][-1] == {"day": TODAY.isoformat(), "visitors": 2, "views": 3}
    assert s["days"][0] == {"day": (TODAY - timedelta(days=6)).isoformat(), "visitors": 0, "views": 0}
    assert s["today"] == {"visitors": 2, "views": 3} and s["yesterday"] == {"visitors": 1, "views": 1}
    assert s["sources"] == [{"ref_host": "google.com", "visitors": 1}, {"ref_host": "search.naver.com", "visitors": 1},
                            {"ref_host": "직접 방문", "visitors": 1}]
    assert s["keywords"] == [{"keyword": "지게차", "visits": 1}]
    assert len(s["hours"]) == 24 and s["hours"][12] == 3 and s["hours"][14] == 1 and sum(s["hours"]) == 4
    pages = {p["path"]: p for p in s["pages"]}
    assert pages["/guide/abc/"] == {"path": "/guide/abc/", "views": 2, "avg_seconds": 90}     # 0초 줄은 평균에서 뺌
    assert pages["/"]["avg_seconds"] == 20


def test_summarize_recent_groups_a_visit_in_time_order():
    noon = datetime.combine(TODAY, datetime.min.time(), KST).replace(hour=12)
    rows = [
        row("aaa", noon + timedelta(minutes=1), "/guide/abc/", "", "", 40),
        row("aaa", noon, "/", "search.naver.com", "지게차", 30),
        row("bbb", noon + timedelta(hours=1), "/", "", "", 5),
    ]
    recent = visits.summarize(rows, TODAY, 7)["recent"]
    assert [v["ref_host"] for v in recent] == ["직접 방문", "search.naver.com"]          # 최신 방문이 위
    first = recent[1]
    assert first["keyword"] == "지게차" and first["total_seconds"] == 70
    assert first["pages"] == [{"path": "/", "seconds": 30}, {"path": "/guide/abc/", "seconds": 40}]
    assert first["at"] == noon.isoformat()


def test_summarize_recent_is_capped_at_50():
    noon = datetime.combine(TODAY, datetime.min.time(), KST).replace(hour=12)
    rows = [row(f"v{i:03d}", noon + timedelta(seconds=i)) for i in range(60)]
    assert len(visits.summarize(rows, TODAY, 7)["recent"]) == 50


# --- 방문 기록 받기

def test_two_people_are_two_visitors_and_one_person_twice_is_one(owner):
    hit(owner.client, ip="1.1.1.1")
    hit(owner.client, ip="2.2.2.2")
    hit(owner.client, ip="2.2.2.2")
    assert stats(owner)["today"] == {"visitors": 2, "views": 3}


def test_hit_returns_an_id_and_stores_no_ip_or_browser_info(admin):
    r = hit(admin.client, ref="https://search.naver.com/search.naver?query=%EC%A7%80%EA%B2%8C%EC%B0%A8", ip="9.8.7.6")
    assert r.status_code == 200 and r.json()["id"]
    assert "set-cookie" not in r.headers
    (stored,) = admin.store.visits.values()
    assert set(stored) == {"id", "day", "at", "visitor", "path", "ref_host", "keyword", "seconds"}
    assert stored["ref_host"] == "search.naver.com" and stored["keyword"] == "지게차" and stored["day"] == TODAY.isoformat()
    assert "9.8.7.6" not in json.dumps(stored) and "Chrome" not in json.dumps(stored)


@pytest.mark.parametrize("kwargs", [{"ua": "Googlebot/2.1"}, {"path": "/admin/"}, {"path": "/x"}, {"path": "/" + "a" * 300}])
def test_bots_and_unknown_paths_are_not_recorded(admin, kwargs):
    r = hit(admin.client, **kwargs)
    assert r.status_code == 200 and r.json() == {"id": None}
    assert admin.store.visits == {}


def test_hit_with_garbage_body_is_ignored_quietly(admin):
    for content in (b"", b"not json", b"[1,2]", b'{"ref": "x"}'):
        r = admin.client.post("/api/hit", content=content, headers={"user-agent": UA})
        assert r.status_code == 200 and r.json() == {"id": None}, content
    assert admin.store.visits == {}


def test_hit_never_shows_an_error_to_the_visitor(admin, monkeypatch):
    def boom(row):
        raise RuntimeError("db down")
    monkeypatch.setattr(admin.store, "add_visit", boom)
    r = hit(admin.client)
    assert r.status_code == 200 and r.json() == {"id": None}


def test_hit_works_even_when_admin_login_is_not_configured(admin):
    admin.use(ADMIN_PASSWORD="")
    assert hit(admin.client).json()["id"]


def test_leave_records_seconds_capped_at_30_minutes(admin):
    vid = hit(admin.client).json()["id"]
    r = admin.client.post("/api/hit/leave", content=json.dumps({"id": vid, "seconds": 42}), headers={"content-type": "text/plain"})
    assert r.status_code == 204
    assert admin.store.visits[vid]["seconds"] == 42
    admin.client.post("/api/hit/leave", json={"id": vid, "seconds": 99999})
    assert admin.store.visits[vid]["seconds"] == 1800


def test_leave_ignores_unknown_ids_and_garbage(admin):
    vid = hit(admin.client).json()["id"]
    for content in (b"", b"nope", json.dumps({"id": "unknown", "seconds": 5}).encode(),
                    json.dumps({"id": vid, "seconds": "many"}).encode(), json.dumps({"id": vid, "seconds": -5}).encode()):
        assert admin.client.post("/api/hit/leave", content=content).status_code == 204
    assert admin.store.visits[vid]["seconds"] == 0


# --- 통계 보기

def test_stats_needs_login_and_a_known_period(admin, owner):
    assert owner.client.get("/api/admin/stats?days=5").status_code == 422
    assert owner.client.get("/api/admin/stats").json()["days"].__len__() == 30
    assert len(stats(owner, 90)["days"]) == 90
    owner.client.post("/api/admin/logout")
    assert owner.client.get("/api/admin/stats?days=7").status_code == 401


def test_stats_drops_rows_older_than_180_days(owner):
    old = datetime.now(timezone.utc) - timedelta(days=181)
    owner.store.add_visit(row("old", old))
    owner.store.add_visit(row("new", datetime.now(timezone.utc)))
    stats(owner)
    assert [v["visitor"] for v in owner.store.visits.values()] == ["new"]
