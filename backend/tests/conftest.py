"""관리자 API 시험에 쓰는 공통 준비물: 가짜 저장소(MemoryStore)와 시험용 설정을 끼운 TestClient."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

EMAIL = "boss@example.com"
PASSWORD = "correct-horse-battery"


def make_settings(**over):
    from app.config import Settings
    base = dict(ADMIN_EMAIL=EMAIL, ADMIN_PASSWORD=PASSWORD, SESSION_SECRET="s" * 40,
                DATABASE_URL="postgresql://u:p@localhost/db", DEPLOY_HOOK_URL="", BLOB_READ_WRITE_TOKEN="")
    base.update(over)
    return Settings(_env_file=None, **base)


@pytest.fixture
def admin():
    """로그인 전 상태. admin.client 로 요청, admin.store 로 저장소 들여다보기, admin.use(**설정) 으로 설정 바꾸기."""
    from app.config import get_settings
    from app.main import app
    from app.store import MemoryStore, get_store

    store = MemoryStore()
    app.dependency_overrides[get_store] = lambda: store

    def use(**over):
        s = make_settings(**over)
        app.dependency_overrides[get_settings] = lambda: s
        return s

    use()
    # https 로 불러야 Secure 쿠키가 다음 요청에 실린다. with 없이: 서버 시작 시 미리 받기를 돌리지 않음
    client = TestClient(app, base_url="https://testserver")
    yield SimpleNamespace(client=client, store=store, use=use)
    app.dependency_overrides.clear()


@pytest.fixture
def owner(admin):
    """대표 관리자로 로그인한 상태."""
    r = admin.client.post("/api/admin/login", json={"email": EMAIL, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return admin
