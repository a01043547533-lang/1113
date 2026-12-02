from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import EMAIL, PASSWORD

A = "/api/admin/admins"
HELPER = "helper@example.com"
HELPER_PW = "helper-pass-1234"


def fresh_client():
    return TestClient(app, base_url="https://testserver")


def login(client, email, password):
    return client.post("/api/admin/login", json={"email": email, "password": password})


def add_helper(owner):
    r = owner.client.post(A, json={"email": HELPER, "password": HELPER_PW})
    assert r.status_code == 201, r.text
    c = fresh_client()
    assert login(c, HELPER, HELPER_PW).status_code == 200
    return c


def test_owner_adds_an_admin_who_can_log_in_as_editor(owner):
    c = add_helper(owner)
    assert c.get("/api/admin/me").json() == {"email": HELPER, "role": "editor"}
    assert [a["email"] for a in owner.client.get(A).json()["items"]] == [HELPER]


def test_stored_password_is_hashed_and_never_returned(owner):
    add_helper(owner)
    stored = owner.store.admins[HELPER]["password_hash"]
    assert stored.startswith("scrypt$") and HELPER_PW not in stored
    assert "password" not in owner.client.get(A).text


def test_same_password_hashes_differently_each_time():
    from app.auth import hash_password, verify_password
    a, b = hash_password("same-password-1"), hash_password("same-password-1")
    assert a != b
    assert verify_password("same-password-1", a) and verify_password("same-password-1", b)
    assert not verify_password("same-password-2", a)
    assert not verify_password("same-password-1", "not-a-hash")


def test_editor_can_write_guides_but_not_manage_admins(owner):
    c = add_helper(owner)
    assert c.post("/api/admin/guides", json={"slug": "by-helper", "title": "도우미 글"}).status_code == 201
    assert c.get(A).status_code == 403
    assert c.post(A, json={"email": "x@example.com", "password": "another-pass-12"}).status_code == 403
    assert c.delete(f"{A}/{HELPER}").status_code == 403


def test_bad_new_admin_is_refused(owner):
    assert owner.client.post(A, json={"email": HELPER, "password": "short-pw9"}).status_code == 422
    assert owner.client.post(A, json={"email": "not-an-email", "password": HELPER_PW}).status_code == 422
    add_helper(owner)
    assert owner.client.post(A, json={"email": " HELPER@example.com", "password": HELPER_PW}).status_code == 409
    assert owner.client.post(A, json={"email": EMAIL, "password": HELPER_PW}).status_code == 409


def test_removed_admin_is_locked_out_at_once(owner):
    c = add_helper(owner)
    assert owner.client.delete(f"{A}/{HELPER}").status_code == 200
    assert c.get("/api/admin/me").status_code == 401
    assert login(fresh_client(), HELPER, HELPER_PW).status_code == 401
    assert owner.client.delete(f"{A}/{HELPER}").status_code == 404


def test_editor_changes_own_password(owner):
    c = add_helper(owner)
    assert c.post("/api/admin/password", json={"current": "wrong-current", "new": "brand-new-pass-1"}).status_code == 401
    assert c.post("/api/admin/password", json={"current": HELPER_PW, "new": "short"}).status_code == 422
    assert c.post("/api/admin/password", json={"current": HELPER_PW, "new": "brand-new-pass-1"}).status_code == 200
    assert login(fresh_client(), HELPER, HELPER_PW).status_code == 401
    assert login(fresh_client(), HELPER, "brand-new-pass-1").status_code == 200


def test_owner_password_is_changed_in_vercel_not_here(owner):
    r = owner.client.post("/api/admin/password", json={"current": PASSWORD, "new": "brand-new-pass-1"})
    assert r.status_code == 409 and "Vercel" in r.json()["detail"]


def test_editor_login_failures_hit_the_same_lock(owner):
    add_helper(owner)
    c = fresh_client()
    for _ in range(5):
        assert login(c, HELPER, "wrong-password").status_code == 401
    assert login(c, HELPER, HELPER_PW).status_code == 429


def test_admin_management_needs_login(admin):
    assert admin.client.get(A).status_code == 401
    assert admin.client.post("/api/admin/password", json={"current": "a", "new": "b" * 12}).status_code == 401
