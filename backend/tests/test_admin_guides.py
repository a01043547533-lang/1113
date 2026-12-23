from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.routers import admin as admin_router

G = "/api/admin/guides"
TODAY = datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()


def body(slug="my-guide", status="draft", **over):
    return {"slug": slug, "title": "제목", "description": "검색 결과에 보일 설명", "body_md": "본문입니다.", "status": status, **over}


@pytest.fixture
def deploys(monkeypatch):
    """배포 요청을 실제로 보내지 않고, 몇 번 불렸는지만 센다. calls["result"] 로 결과를 바꾼다."""
    calls = {"n": 0, "result": "requested"}

    async def fake(store, settings):
        calls["n"] += 1
        return calls["result"]

    monkeypatch.setattr(admin_router, "request_deploy", fake)
    return calls


def test_everything_needs_login(admin):
    c = admin.client
    for r in (c.get(G), c.get(f"{G}/x-y-z"), c.post(G, json=body()), c.put(f"{G}/x-y-z", json=body()),
              c.delete(f"{G}/x-y-z"), c.post("/api/admin/publish"), c.get("/api/admin/status")):
        assert r.status_code == 401, r.request.url


def test_draft_is_saved_without_deploy(owner, deploys):
    r = owner.client.post(G, json=body())
    assert r.status_code == 201
    d = r.json()
    assert d["deploy"] == "not_needed" and deploys["n"] == 0
    assert d["guide"]["status"] == "draft" and d["guide"]["published"] is None and d["guide"]["ever_published"] is False


def test_published_guide_gets_today_and_requests_deploy(owner, deploys):
    d = owner.client.post(G, json=body(status="published")).json()
    assert d["deploy"] == "requested" and deploys["n"] == 1
    assert d["guide"]["published"] == TODAY and d["guide"]["updated"] == TODAY and d["guide"]["ever_published"] is True


def test_existing_slug_is_not_overwritten(owner, deploys):
    owner.client.post(G, json=body())
    r = owner.client.post(G, json=body(title="다른 글"))
    assert r.status_code == 409 and "이미 쓰는 주소" in r.json()["detail"]
    assert owner.client.get(f"{G}/my-guide").json()["title"] == "제목"


@pytest.mark.parametrize("slug", ["한글", "Abc-def", "a b c", "-abc", "abc-", "ab", "a--b", "a" * 81, "a/b", "page"])
def test_bad_slug_is_422(owner, deploys, slug):
    assert owner.client.post(G, json=body(slug=slug)).status_code == 422


def test_publishing_needs_title_body_and_description(owner, deploys):
    for missing in ("title", "body_md", "description"):
        r = owner.client.post(G, json=body(status="published", **{missing: "  "}))
        assert r.status_code == 422, missing
    assert deploys["n"] == 0


def test_draft_needs_only_a_title(owner, deploys):
    assert owner.client.post(G, json=body(body_md="", description="")).status_code == 201
    assert owner.client.post(G, json=body(slug="no-title", title=" ")).status_code == 422


def test_too_long_description_and_unsafe_button_link_are_422(owner, deploys):
    assert owner.client.post(G, json=body(description="가" * 301)).status_code == 422
    assert owner.client.post(G, json=body(cta_url="javascript:alert(1)")).status_code == 422
    assert owner.client.post(G, json=body(slug="ok-link", cta_url="/#search")).status_code == 201
    assert owner.client.post(G, json=body(slug="ok-link-2", cta_url="https://www.work24.go.kr/")).status_code == 201


def test_slug_of_a_once_published_guide_is_locked(owner, deploys):
    owner.client.post(G, json=body(status="published"))
    owner.client.put(f"{G}/my-guide", json=body(status="draft"))            # 내려도 잠금은 그대로
    r = owner.client.put(f"{G}/my-guide", json=body(slug="new-address"))
    assert r.status_code == 409 and "주소" in r.json()["detail"]


def test_draft_slug_can_change(owner, deploys):
    owner.client.post(G, json=body())
    assert owner.client.put(f"{G}/my-guide", json=body(slug="better-name")).status_code == 200
    assert owner.client.get(f"{G}/my-guide").status_code == 404
    assert owner.client.get(f"{G}/better-name").status_code == 200


def test_editing_a_published_guide_keeps_first_date_and_redeploys(owner, deploys):
    owner.client.post(G, json=body(status="published"))
    owner.store.guides["my-guide"].update(published="2026-11-01", updated="2026-11-01")
    d = owner.client.put(f"{G}/my-guide", json=body(status="published", title="고친 제목")).json()
    assert d["guide"]["published"] == "2026-11-01" and d["guide"]["updated"] == TODAY
    assert d["guide"]["title"] == "고친 제목" and d["deploy"] == "requested" and deploys["n"] == 2


def test_unpublishing_redeploys_and_draft_edit_does_not(owner, deploys):
    owner.client.post(G, json=body(status="published"))
    assert owner.client.put(f"{G}/my-guide", json=body(status="draft")).json()["deploy"] == "requested"
    assert owner.client.put(f"{G}/my-guide", json=body(status="draft", title="또 고침")).json()["deploy"] == "not_needed"
    assert deploys["n"] == 2


def test_delete(owner, deploys):
    owner.client.post(G, json=body("pub-guide", status="published"))
    owner.client.post(G, json=body("draft-guide"))
    assert owner.client.delete(f"{G}/draft-guide").json()["deploy"] == "not_needed"
    assert owner.client.delete(f"{G}/pub-guide").json()["deploy"] == "requested"
    assert owner.client.delete(f"{G}/pub-guide").status_code == 404
    assert owner.client.get(G).json()["items"] == []


def test_save_survives_a_failed_deploy(owner, deploys):
    deploys["result"] = "failed"
    r = owner.client.post(G, json=body(status="published"))
    assert r.status_code == 201 and r.json()["deploy"] == "failed"
    assert owner.client.get(f"{G}/my-guide").json()["status"] == "published"


def test_list_is_newest_first_without_bodies(owner, deploys):
    owner.client.post(G, json=body("first-guide"))
    owner.client.post(G, json=body("second-guide"))
    owner.store.guides["first-guide"]["saved_at"] = "2026-01-01T00:00:00+00:00"
    items = owner.client.get(G).json()["items"]
    assert [i["slug"] for i in items] == ["second-guide", "first-guide"]
    assert "body_md" not in items[0]


def test_put_on_missing_guide_is_404(owner, deploys):
    assert owner.client.put(f"{G}/nope-nope", json=body("nope-nope")).status_code == 404


def test_write_from_another_site_is_refused(owner, deploys):
    r = owner.client.post(G, json=body(), headers={"origin": "https://evil.example"})
    assert r.status_code == 403
    assert owner.client.post(G, json=body(), headers={"origin": "https://testserver"}).status_code == 201


def test_status_reports_counts_and_whether_keys_exist(owner, deploys):
    # 나머지 두 키는 빈 값으로 고정한다(시험을 돌리는 컴퓨터의 환경 변수에 키가 있어도 결과가 같게).
    owner.use(WORK24_JOB_KEY="secret-key-value", DEPLOY_HOOK_URL="https://hook.example/x",
              WORK24_TRAINING_KEY="", DATA_GO_KR_KEY="")
    owner.client.post(G, json=body("pub-guide", status="published"))
    owner.client.post(G, json=body("draft-guide"))
    r = owner.client.get("/api/admin/status")
    d = r.json()
    assert d["guides"] == {"published": 1, "draft": 1, "review": 0}
    assert d["keys"] == {"WORK24_JOB_KEY": True, "WORK24_TRAINING_KEY": False, "DATA_GO_KR_KEY": False}
    assert d["deploy_hook"] is True and d["images"] is False
    assert "secret-key-value" not in r.text


def test_publish_button_calls_the_hook(owner, deploys):
    assert owner.client.post("/api/admin/publish").json() == {"deploy": "requested"}
    assert deploys["n"] == 1


# --- request_deploy 자체(바깥으로 나가는 요청만 가짜로)
class FakeHttp:
    def __init__(self, status=201, boom=False):
        self.status, self.boom, self.urls = status, boom, []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url):
        self.urls.append(url)
        if self.boom:
            raise admin_router.httpx.ConnectError("down")
        return type("R", (), {"status_code": self.status})()


def run_deploy(monkeypatch, hook, http):
    import asyncio

    from app.store import MemoryStore
    from tests.conftest import make_settings
    monkeypatch.setattr(admin_router.httpx, "AsyncClient", lambda **kw: http)
    store = MemoryStore()
    return asyncio.run(admin_router.request_deploy(store, make_settings(DEPLOY_HOOK_URL=hook))), store


def test_request_deploy_without_hook(monkeypatch):
    http = FakeHttp()
    result, store = run_deploy(monkeypatch, "", http)
    assert result == "no_hook" and http.urls == [] and store.get_setting("last_deploy_request") is None


def test_request_deploy_success_records_the_time(monkeypatch):
    http = FakeHttp()
    result, store = run_deploy(monkeypatch, "https://hook.example/x", http)
    assert result == "requested" and http.urls == ["https://hook.example/x"]
    assert store.get_setting("last_deploy_request").startswith("20")


def test_request_deploy_failure_is_reported_not_raised(monkeypatch):
    for http in (FakeHttp(status=500), FakeHttp(boom=True)):
        result, store = run_deploy(monkeypatch, "https://hook.example/x", http)
        assert result == "failed" and store.get_setting("last_deploy_request") is None


def test_write_through_a_proxy_that_forwards_the_public_host_is_accepted(owner, deploys):
    # 앞단(프록시·CDN)이 Host 를 바꿔도 원래 주소를 x-forwarded-host 로 넘겨주면 같은 사이트로 본다
    headers = {"origin": "https://jobmatch50.biz", "host": "internal:8000", "x-forwarded-host": "jobmatch50.biz"}
    assert owner.client.post(G, json=body(), headers=headers).status_code == 201
    headers["origin"] = "https://evil.example"
    assert owner.client.post(G, json=body("other-guide"), headers=headers).status_code == 403


# --- 자동으로 쓴 글: '검토 대기'(review)는 공개되지 않고, 출처 확인 표시가 남아 있으면 공개할 수 없다

def test_review_status_is_kept_and_not_published(owner, deploys):
    r = owner.client.post(G, json=body(slug="auto-post", status="review"))
    assert r.status_code == 201 and r.json()["guide"]["status"] == "review"
    assert r.json()["guide"]["published"] is None and deploys["n"] == 0


def test_cannot_publish_while_an_unverified_mark_remains(owner, deploys):
    from app.autowrite import UNVERIFIED_MARK
    owner.client.post(G, json=body(slug="auto-post", status="review", body_md=f"하루 6만 원입니다. {UNVERIFIED_MARK}"))
    r = owner.client.put(f"{G}/auto-post", json=body(slug="auto-post", status="published", body_md=f"하루 6만 원입니다. {UNVERIFIED_MARK}"))
    assert r.status_code == 422 and "출처" in r.text
    r = owner.client.put(f"{G}/auto-post", json=body(slug="auto-post", status="published", body_md="하루 6만 원입니다. [출처](https://www.work24.go.kr/)"))
    assert r.status_code == 200 and r.json()["guide"]["status"] == "published"
