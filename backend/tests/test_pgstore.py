"""PgStore 를 진짜 Postgres 에 대고 시험한다. PG_TEST_URL 이 없으면 건너뛴다.

내 PC 에서 돌리는 법(Postgres 설치 없이):
  1) cd frontend && npx pglite-server --port 54329        (다른 창에 띄워 둔다)
  2) cd backend  && PG_TEST_URL=postgresql://postgres:postgres@127.0.0.1:54329/postgres pytest tests/test_pgstore.py
"""
import os
from datetime import date, datetime, timedelta, timezone

import pytest

from app.store import AdminExists, NotFound, PgStore, SlugTaken

URL = os.environ.get("PG_TEST_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="PG_TEST_URL 이 없습니다")
NOW = datetime.now(timezone.utc).replace(microsecond=0)


@pytest.fixture
def store():
    s = PgStore(URL)
    s.list_guides()     # 표를 만든다
    for table in ("keyword_queue", "keyword_seeds", "guides", "settings", "login_attempts", "admins", "visits"):
        s._run(f"DELETE FROM {table}")
    return s


def guide(slug="my-guide", **over):
    return {"slug": slug, "title": "제목", "description": "설명", "body_md": "본문 **굵게**", "status": "draft", **over}


def test_guide_round_trip_with_defaults_and_dates(store):
    g = store.create_guide(guide())
    assert g["sort_order"] == 99 and g["cta_label"] == "" and g["ever_published"] is False and g["published"] is None
    assert isinstance(g["saved_at"], str) and "created_at" not in g
    g = store.update_guide("my-guide", {"status": "published", "published": "2026-12-01", "updated": "2026-12-02", "ever_published": True})
    assert g["published"] == "2026-12-01" and g["updated"] == "2026-12-02" and g["ever_published"] is True
    assert store.get_guide("my-guide")["body_md"] == "본문 **굵게**"


def test_guide_conflicts_and_missing(store):
    store.create_guide(guide("first-guide"))
    store.create_guide(guide("second-guide"))
    with pytest.raises(SlugTaken):
        store.create_guide(guide("first-guide", title="다른 글"))
    assert store.get_guide("first-guide")["title"] == "제목"
    with pytest.raises(SlugTaken):
        store.update_guide("first-guide", {"slug": "second-guide"})
    assert store.update_guide("first-guide", {"slug": "renamed-guide"})["slug"] == "renamed-guide"
    for call in (lambda: store.get_guide("first-guide"), lambda: store.update_guide("nope", {"title": "x"}), lambda: store.delete_guide("nope")):
        with pytest.raises(NotFound):
            call()
    store.delete_guide("renamed-guide")
    assert [g["slug"] for g in store.list_guides()] == ["second-guide"]


def test_list_is_newest_saved_first(store):
    store.create_guide(guide("older-guide"))
    store.create_guide(guide("newer-guide"))
    store._run("UPDATE guides SET saved_at = now() - interval '1 hour' WHERE slug = 'older-guide'")
    assert [g["slug"] for g in store.list_guides()] == ["newer-guide", "older-guide"]


def test_failures(store):
    store.add_failure("1.1.1.1", NOW - timedelta(minutes=20))
    store.add_failure("1.1.1.1", NOW - timedelta(minutes=5))
    store.add_failure("2.2.2.2", NOW)
    assert store.count_failures("1.1.1.1", NOW - timedelta(minutes=15)) == 1
    assert store.count_failures("3.3.3.3", NOW - timedelta(minutes=15)) == 0


def test_settings(store):
    assert store.get_setting("seeded") is None
    store.set_setting("seeded", "1")
    store.set_setting("seeded", "2")
    assert store.get_setting("seeded") == "2"


def test_admins(store):
    store.add_admin("b@example.com", "hash-b")
    store.add_admin("a@example.com", "hash-a")
    with pytest.raises(AdminExists):
        store.add_admin("a@example.com", "other")
    assert [a["email"] for a in store.list_admins()] == ["a@example.com", "b@example.com"]
    assert isinstance(store.list_admins()[0]["created_at"], str)
    store.set_admin_password("a@example.com", "new-hash")
    assert store.get_admin("a@example.com")["password_hash"] == "new-hash"
    assert store.get_admin("zzz@example.com") is None
    store.remove_admin("a@example.com")
    for call in (lambda: store.remove_admin("a@example.com"), lambda: store.set_admin_password("a@example.com", "x")):
        with pytest.raises(NotFound):
            call()


def visit(vid, day, **over):
    at = datetime(day.year, day.month, day.day, 3, 0, tzinfo=timezone.utc)
    return {"id": vid, "day": day.isoformat(), "at": at.isoformat(timespec="seconds"), "visitor": "abc", "path": "/",
            "ref_host": "", "keyword": "", "seconds": 0, **over}


def test_visits(store):
    today = date(2026, 12, 2)
    store.add_visit(visit("v-old", today - timedelta(days=200)))
    store.add_visit(visit("v-new", today, ref_host="search.naver.com", keyword="지게차"))
    store.set_visit_seconds("v-new", 42)
    store.set_visit_seconds("unknown", 5)
    rows = store.visits_since(today - timedelta(days=6))
    assert rows == [{"id": "v-new", "day": "2026-12-02", "at": "2026-12-02T03:00:00+00:00", "visitor": "abc", "path": "/",
                     "ref_host": "search.naver.com", "keyword": "지게차", "seconds": 42}]
    store.purge_visits(today - timedelta(days=180))
    assert [r["id"] for r in store.visits_since(today - timedelta(days=365))] == ["v-new"]


def test_visit_caps(store):
    today = date(2026, 12, 2)
    assert store.add_visit(visit("a-1", today, visitor="aaa"), max_per_visitor=2, max_per_day=3) is True
    assert store.add_visit(visit("a-2", today, visitor="aaa"), max_per_visitor=2, max_per_day=3) is True
    assert store.add_visit(visit("a-3", today, visitor="aaa"), max_per_visitor=2, max_per_day=3) is False
    assert store.add_visit(visit("b-1", today, visitor="bbb"), max_per_visitor=2, max_per_day=3) is True
    assert store.add_visit(visit("c-1", today, visitor="ccc"), max_per_visitor=2, max_per_day=3) is False
    assert store.add_visit(visit("c-2", today - timedelta(days=1), visitor="ccc"), max_per_visitor=2, max_per_day=3) is True
    assert sorted(r["id"] for r in store.visits_since(today - timedelta(days=1))) == ["a-1", "a-2", "b-1", "c-2"]


def test_summarize_accepts_rows_from_the_database(store):
    from app import visits
    today = date(2026, 12, 2)
    store.add_visit(visit("v-1", today, seconds=30))
    s = visits.summarize(store.visits_since(today - timedelta(days=6)), today, 7)
    assert s["today"] == {"visitors": 1, "views": 1} and s["hours"][12] == 1      # 03:00 UTC = 한국 12시


# --- 키워드 대기열과 시드
def kw(name, searches=100, score=1.0):
    return {"keyword": name, "avg_monthly_searches": searches, "competition": "LOW", "bid_low": 10, "bid_high": 20, "score": score, "seed": "s"}


def test_keywords_upsert_claim_link_and_release(store):
    assert store.upsert_keywords("jobmatch", [kw("가", 100, 2.0), kw("나", 10, 9.0), kw("다", 500, 5.0)], min_searches=50) == (3, 0)
    assert {k["keyword"]: k["status"] for k in store.list_keywords("jobmatch")} == {"가": "대기", "나": "제외", "다": "대기"}
    assert store.upsert_keywords("jobmatch", [kw("다", 900, 7.5)], min_searches=50) == (0, 1)
    assert store.count_keywords("jobmatch", "대기") == 2
    got = store.claim_keyword("jobmatch")
    assert got["keyword"] == "다" and got["status"] == "작성중" and got["avg_monthly_searches"] == 900
    store.create_guide(guide("auto-post"))
    store.set_keyword_status("jobmatch", "다", "발행됨", post_id="auto-post")
    store.update_guide("auto-post", {"slug": "auto-post-2"})                  # 글 주소를 바꾸면 따라 바뀐다
    assert store.list_keywords("jobmatch", "발행됨")[0]["post_id"] == "auto-post-2"
    store.delete_guide("auto-post-2")                                         # 글을 지우면 연결만 비워진다
    assert store.list_keywords("jobmatch", "발행됨")[0]["post_id"] is None
    store.claim_keyword("jobmatch")
    assert store.release_stale_claims("jobmatch", 0) == 1 and store.count_keywords("jobmatch", "대기") == 1
    store.set_keyword_status("jobmatch", "가", "대기", attempts=1)
    assert store.list_keywords("jobmatch", "대기")[0]["attempts"] == 1


def test_seeds_add_toggle_delete(store):
    store.add_seeds("jobmatch", ["실업급여", "중장년 일자리", "실업급여"])
    assert [s["seed"] for s in store.list_seeds("jobmatch")] == ["실업급여", "중장년 일자리"]
    store.set_seed_active("jobmatch", "실업급여", False)
    assert [s["seed"] for s in store.list_seeds("jobmatch", active_only=True)] == ["중장년 일자리"]
    store.delete_seed("jobmatch", "중장년 일자리")
    assert [s["seed"] for s in store.list_seeds("jobmatch")] == ["실업급여"]


def test_many_keywords_are_saved_in_batches(store):
    rows = [kw(f"키워드 {i}", 40 + i, float(i)) for i in range(1200)]
    assert store.upsert_keywords("jobmatch", rows, min_searches=50) == (1200, 0)
    assert store.count_keywords("jobmatch", "제외") == 10 and store.count_keywords("jobmatch", "대기") == 1190
    assert store.upsert_keywords("jobmatch", rows[:600], min_searches=50) == (0, 600)


def test_claim_avoids_recent_seeds_and_falls_back(store):
    store.upsert_keywords("jobmatch", [dict(kw("조리 기능사", 900, 9.0), seed="조리기능사"), dict(kw("실업급여 조건", 900, 5.0), seed="실업급여")])
    assert store.recent_written_seeds("jobmatch", 3) == []
    got = store.claim_keyword("jobmatch", avoid_seeds=["조리기능사"])
    assert got["keyword"] == "실업급여 조건"
    store.set_keyword_status("jobmatch", "실업급여 조건", "발행됨")
    assert store.recent_written_seeds("jobmatch", 3) == ["실업급여"]
    assert store.claim_keyword("jobmatch", avoid_seeds=["조리기능사"])["keyword"] == "조리 기능사"   # 다른 시드가 없으면 1위
    assert store.claim_keyword("jobmatch", avoid_seeds=[]) is None
