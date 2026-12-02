from datetime import datetime, timedelta, timezone

from tests.conftest import EMAIL, PASSWORD

NOW = datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc)
LOGIN = "/api/admin/login"


def login(client, email=EMAIL, password=PASSWORD, **headers):
    return client.post(LOGIN, json={"email": email, "password": password}, headers=headers)


def test_login_is_closed_when_any_setting_is_missing(admin):
    for missing in ("ADMIN_EMAIL", "ADMIN_PASSWORD", "SESSION_SECRET", "DATABASE_URL"):
        admin.use(**{missing: ""})
        assert login(admin.client).status_code == 503, missing


def test_correct_login_sets_a_locked_down_cookie(admin):
    r = login(admin.client)
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert cookie.startswith("jm_admin=")
    for part in ("httponly", "secure", "samesite=strict", "path=/api/admin", "max-age=43200"):
        assert part in cookie, part
    me = admin.client.get("/api/admin/me")
    assert me.status_code == 200
    assert me.json() == {"email": EMAIL, "role": "owner"}


def test_email_ignores_case_and_spaces_but_password_is_exact(admin):
    assert login(admin.client, email="  BOSS@Example.com ").status_code == 200
    assert login(admin.client, password=PASSWORD.upper()).status_code == 401
    assert login(admin.client, password=PASSWORD + " ").status_code == 401


def test_wrong_email_is_rejected(admin):
    assert login(admin.client, email="other@example.com").status_code == 401


def test_sixth_try_is_blocked_even_with_the_right_password(admin):
    for _ in range(5):
        assert login(admin.client, password="wrong").status_code == 401
    r = login(admin.client)
    assert r.status_code == 429
    assert "15분" in r.json()["detail"]


def test_failures_are_counted_per_first_forwarded_ip(admin):
    for _ in range(5):
        login(admin.client, password="wrong", **{"x-forwarded-for": "1.1.1.1, 2.2.2.2"})
    assert login(admin.client, **{"x-forwarded-for": "1.1.1.1, 9.9.9.9"}).status_code == 429
    assert login(admin.client, **{"x-forwarded-for": "3.3.3.3, 2.2.2.2"}).status_code == 200


def test_me_without_cookie_is_401(admin):
    assert admin.client.get("/api/admin/me").status_code == 401


def test_logout_clears_the_session(owner):
    assert owner.client.post("/api/admin/logout").status_code == 200
    assert owner.client.get("/api/admin/me").status_code == 401


def test_token_expires_after_12_hours_and_rejects_tampering():
    from app.auth import check_token, make_token
    token = make_token(EMAIL, "secret", NOW)
    assert check_token(token, "secret", NOW + timedelta(hours=12, seconds=-1))
    assert not check_token(token, "secret", NOW + timedelta(hours=12, seconds=1))
    assert not check_token(token, "other-secret", NOW)
    flipped = token[:-1] + ("0" if token[-1] != "0" else "1")
    assert not check_token(flipped, "secret", NOW)
    assert not check_token("", "secret", NOW)
    assert not check_token("a.b.c", "secret", NOW)


def test_token_cannot_be_reissued_for_another_email():
    from app.auth import make_token, read_token
    token = make_token(EMAIL, "secret", NOW)
    payload, exp, sig = token.split(".")
    forged = make_token("evil@example.com", "secret", NOW).split(".")[0] + "." + exp + "." + sig
    assert read_token(forged, "secret", NOW) is None
    assert read_token(token, "secret", NOW) == EMAIL


def test_admin_responses_are_never_cached(admin):
    assert login(admin.client).headers["cache-control"] == "no-store"
    assert admin.client.get("/api/admin/me").headers["cache-control"] == "no-store"
