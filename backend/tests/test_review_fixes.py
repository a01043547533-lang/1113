"""마지막 전체 검토에서 나온 지적을 고치면서 쓴 시험."""
import json

import pytest
from fastapi.testclient import TestClient

from app import visits
from app.main import app
from app.routers import admin as admin_router
from tests.conftest import EMAIL, PASSWORD

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130.0 Safari/537.36"
A = "/api/admin/admins"
HELPER, HELPER_PW = "helper@example.com", "helper-pass-1234"


def fresh():
    return TestClient(app, base_url="https://testserver")


def login(client, email, password):
    return client.post("/api/admin/login", json={"email": email, "password": password})


def hit(client, path="/guide/abc/", ip="1.1.1.1", ref=""):
    return client.post("/api/hit", json={"path": path, "ref": ref}, headers={"x-forwarded-for": ip, "user-agent": UA})


# --- 로그인 표를 무효로 만들 수 있어야 한다

def test_old_cookie_dies_when_the_owner_password_is_rotated(owner):
    assert owner.client.get("/api/admin/me").status_code == 200
    owner.use(ADMIN_PASSWORD="a-brand-new-owner-password")
    assert owner.client.get("/api/admin/me").status_code == 401


def test_other_sessions_die_when_an_editor_changes_password_but_this_one_continues(owner):
    owner.client.post(A, json={"email": HELPER, "password": HELPER_PW})
    here, stolen = fresh(), fresh()
    login(here, HELPER, HELPER_PW)
    login(stolen, HELPER, HELPER_PW)
    assert here.post("/api/admin/password", json={"current": HELPER_PW, "new": "brand-new-pass-1"}).status_code == 200
    assert stolen.get("/api/admin/me").status_code == 401
    assert here.get("/api/admin/me").status_code == 200        # 바꾼 사람은 새 표를 받아 계속 쓴다


def test_cookie_of_a_removed_admin_is_not_revived_by_adding_them_again(owner):
    owner.client.post(A, json={"email": HELPER, "password": HELPER_PW})
    old = fresh()
    login(old, HELPER, HELPER_PW)
    owner.client.delete(f"{A}/{HELPER}")
    owner.client.post(A, json={"email": HELPER, "password": "a-different-pass-99"})
    assert old.get("/api/admin/me").status_code == 401


def test_garbage_cookie_is_401_not_a_crash(admin):
    for value in ("한글.123.abc", "a.b", "....", "YQ.99999999999.zz"):
        r = admin.client.get("/api/admin/me", headers={"cookie": f"jm_admin={value}".encode("utf-8")})
        assert r.status_code == 401, value


# --- 방문 기록이 끝없이 쌓이지 않아야 한다

def test_one_visitor_cannot_add_more_than_the_daily_cap(admin, monkeypatch):
    monkeypatch.setattr(visits, "MAX_PER_VISITOR", 3)
    ids = [hit(admin.client).json()["id"] for _ in range(5)]
    assert [bool(i) for i in ids] == [True, True, True, False, False]
    assert len(admin.store.visits) == 3
    assert hit(admin.client, ip="2.2.2.2").json()["id"]            # 다른 사람은 그대로 기록된다


def test_the_whole_site_has_a_daily_cap_too(admin, monkeypatch):
    monkeypatch.setattr(visits, "MAX_PER_DAY", 4)
    for n in range(6):
        hit(admin.client, ip=f"10.0.0.{n}")
    assert len(admin.store.visits) == 4


def test_oversized_hit_body_is_ignored(admin):
    r = admin.client.post("/api/hit", content=json.dumps({"path": "/", "ref": "https://a.example/?q=" + "x" * 5000}),
                          headers={"user-agent": UA})
    assert r.json() == {"id": None} and admin.store.visits == {}


def test_visits_are_not_recorded_without_a_secret_to_mix_in(admin):
    admin.use(SESSION_SECRET="")
    assert hit(admin.client).json() == {"id": None} and admin.store.visits == {}


@pytest.mark.parametrize("path, stored", [("/guide/my-post", "/guide/my-post/"), ("/guide", "/guide/"), ("/privacy", "/privacy/"),
                                          ("/about", "/about/"), ("/", "/"),
                                          ("/guide/page/2", "/guide/page/2/"), ("/guide/page/12/", "/guide/page/12/")])
def test_path_without_trailing_slash_is_counted_as_the_same_page(path, stored):
    assert visits.clean_path(path) == stored


# --- 저장한 뒤의 배포 요청이 오류로 보이면 안 된다

def test_broken_hook_address_or_settings_failure_never_turns_a_saved_guide_into_an_error(owner, monkeypatch):
    owner.use(DEPLOY_HOOK_URL="not a url at all")
    r = owner.client.post("/api/admin/guides", json={"slug": "my-guide", "title": "제목", "description": "설명", "body_md": "본문", "status": "published"})
    assert r.status_code == 201 and r.json()["deploy"] == "failed"

    class Ok:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url): return type("R", (), {"status_code": 201})()

    def boom(key, value):
        raise RuntimeError("db down")

    owner.use(DEPLOY_HOOK_URL="https://hook.example/x")
    monkeypatch.setattr(admin_router.httpx, "AsyncClient", lambda **kw: Ok())
    monkeypatch.setattr(owner.store, "set_setting", boom)
    assert owner.client.post("/api/admin/publish").json() == {"deploy": "requested"}


def test_button_link_cannot_point_to_another_site_by_double_slash(owner):
    r = owner.client.post("/api/admin/guides", json={"slug": "my-guide", "title": "제목", "cta_url": "//evil.example/x"})
    assert r.status_code == 422


# --- 새 관리자 주소를 만들 때 로그인 검사를 빼먹지 않게

def test_every_admin_route_requires_login_except_login_and_logout():
    from fastapi.routing import APIRoute

    from app import auth

    def depends_on_login(dependant):
        return dependant.call in (auth.require_admin, auth.require_owner) or any(depends_on_login(d) for d in dependant.dependencies)

    open_routes = [r.path for r in admin_router.router.routes if isinstance(r, APIRoute)
                   and not depends_on_login(r.dependant)]
    assert len(admin_router.router.routes) >= 15
    assert sorted(open_routes) == ["/api/admin/login", "/api/admin/logout"]
