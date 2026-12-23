from fastapi.testclient import TestClient

from app import freshness
from app.main import app
from tests.conftest import make_settings


def test_status_lists_sources_and_marks():
    freshness.reset()
    freshness.mark("training")
    freshness.set_note("senior_jobs", "가장 최근 공고 11월 5일 등록")
    d = TestClient(app).get("/api/status").json()   # with 없이: 서버 시작 시 미리 받기를 돌리지 않음
    items = {i["key"]: i for i in d["items"]}
    assert items["qnet_stats"]["updated_at"] and "접수" in items["qnet_stats"]["note"]
    assert items["training"]["updated_at"] is not None
    assert items["training"]["cycle"] == "30분마다"
    assert {"qnet_schedule", "qnet_venues", "events", "senior_jobs", "agencies"} <= set(items)
    assert "qnet_list" not in items


def _items(client):
    return {i["key"]: i for i in client.get("/api/status").json()["items"]}


def test_status_shares_marks_between_server_instances(admin, monkeypatch):
    """서버가 여러 대로 나뉘어 돌아도(Vercel) 다른 서버가 받아 온 시각이 보인다."""
    # /api/status 는 공공데이터포털 인증키가 없으면 설명을 '인증키가 없어 받지 않습니다'로 바꾼다.
    # 시험을 돌리는 컴퓨터에 키가 있든 없든 결과가 같도록, 키가 있는 서버로 고정한다.
    monkeypatch.setattr("app.routers.hub.get_settings", lambda: make_settings(DATA_GO_KR_KEY="test-key"))
    freshness.reset()
    freshness.mark("qnet_schedule")
    freshness.set_note("senior_jobs", "가장 최근 공고 12월 1일 등록")
    first = _items(admin.client)
    assert first["qnet_schedule"]["updated_at"]

    freshness.reset()   # 다른 서버(새로 켜진 서버)는 자기가 받은 기록이 없다
    second = _items(admin.client)
    assert second["qnet_schedule"]["updated_at"] == first["qnet_schedule"]["updated_at"]
    assert second["senior_jobs"]["note"] == "가장 최근 공고 12월 1일 등록"
    assert second["training"]["updated_at"] is None


def test_status_keeps_the_newest_mark(admin):
    freshness.reset()
    admin.store.set_setting("freshness", '{"last": {"training": "2020-01-01T00:00:00+00:00", "events": "2999-01-01T00:00:00+00:00"}, "note": {}}')
    freshness.mark("training")
    freshness.mark("events")
    items = _items(admin.client)
    assert items["training"]["updated_at"] > "2026"          # 이 서버가 방금 받은 것이 더 새롭다
    assert items["events"]["updated_at"].startswith("2999")  # 저장된 것이 더 새로우면 그대로 둔다


def test_status_works_when_store_fails(admin):
    freshness.reset()
    freshness.mark("training")

    def boom(*a, **k):
        raise RuntimeError("db down")

    admin.store.get_setting = boom
    assert _items(admin.client)["training"]["updated_at"]
