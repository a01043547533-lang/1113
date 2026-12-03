"""Vercel Cron 주소(/api/cron/*) 시험: CRON_SECRET 없이는 아무도 실행할 수 없다."""
from app.routers import cron as cron_router

SECRET = "c" * 32


def test_cron_is_closed_when_no_secret_is_set(admin):
    admin.use(CRON_SECRET="")
    assert admin.client.get("/api/cron/keywords", headers={"Authorization": "Bearer "}).status_code == 503


def test_wrong_or_missing_secret_is_rejected(admin, monkeypatch):
    admin.use(CRON_SECRET=SECRET)
    called = []

    async def fake(store, settings):
        called.append(1)
        return {}

    monkeypatch.setattr(cron_router.keywords, "collect", fake)
    monkeypatch.setattr(cron_router.autowrite, "write_one", fake)
    for path in ("/api/cron/keywords", "/api/cron/write"):
        assert admin.client.get(path).status_code == 401
        assert admin.client.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert admin.client.get(path, headers={"Authorization": SECRET}).status_code == 401   # Bearer 없이
    assert called == []


def test_right_secret_runs_the_job_and_is_never_cached(admin, monkeypatch):
    admin.use(CRON_SECRET=SECRET)

    async def fake_collect(store, settings):
        return {"skipped": False, "new": 3}

    async def fake_write(store, settings):
        return {"written": True, "slug": "a-b"}

    monkeypatch.setattr(cron_router.keywords, "collect", fake_collect)
    monkeypatch.setattr(cron_router.autowrite, "write_one", fake_write)
    auth = {"Authorization": f"Bearer {SECRET}"}
    r = admin.client.get("/api/cron/keywords", headers=auth)
    assert r.status_code == 200 and r.json() == {"skipped": False, "new": 3}
    assert r.headers["cache-control"] == "no-store"
    assert admin.client.get("/api/cron/write", headers=auth).json() == {"written": True, "slug": "a-b"}


def test_setup_problems_come_back_as_a_clear_message(admin, monkeypatch):
    admin.use(CRON_SECRET=SECRET)

    async def not_configured(store, settings):
        raise cron_router.keywords.NotConfigured("GOOGLE_ADS_REFRESH_TOKEN")

    monkeypatch.setattr(cron_router.keywords, "collect", not_configured)
    r = admin.client.get("/api/cron/keywords", headers={"Authorization": f"Bearer {SECRET}"})
    assert r.status_code == 503 and "GOOGLE_ADS_REFRESH_TOKEN" in r.json()["detail"]


def test_queue_view_shows_seeds_counts_and_top_waiting(admin):
    admin.use(CRON_SECRET=SECRET)
    admin.store.add_seeds("jobmatch", ["실업급여", "중장년 일자리"])
    admin.store.upsert_keywords("jobmatch", [
        {"keyword": "실업급여 조건", "avg_monthly_searches": 900, "competition": "LOW", "bid_low": 1, "bid_high": 900, "score": 9.0, "seed": "실업급여"},
        {"keyword": "드문 말", "avg_monthly_searches": 10, "competition": "LOW", "bid_low": 1, "bid_high": 1, "score": 1.0, "seed": "실업급여"},
    ], min_searches=50)
    assert admin.client.get("/api/cron/queue").status_code == 401
    d = admin.client.get("/api/cron/queue", headers={"Authorization": f"Bearer {SECRET}"}).json()
    assert d["counts"] == {"대기": 1, "작성중": 0, "발행됨": 0, "제외": 1}
    assert [s["seed"] for s in d["seeds"]] == ["실업급여", "중장년 일자리"]
    assert d["waiting"][0]["keyword"] == "실업급여 조건"


def test_admin_sees_the_same_queue_view(owner):
    owner.store.add_seeds("jobmatch", ["실업급여"])
    d = owner.client.get("/api/admin/keywords").json()
    assert d["seeds"][0]["seed"] == "실업급여" and d["counts"]["대기"] == 0
