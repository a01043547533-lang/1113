"""관리자 로그인 표(쿠키에 담는 서명한 글자열)와 로그인 확인.

표의 꼴: <이메일(base64)>.<만료 시각(초)>.<서명(HMAC-SHA256)>
서버에 로그인 상태를 저장하지 않으므로(Vercel 함수는 기억이 없다) 서명으로만 진짜인지 가린다.

서명 열쇠에는 SESSION_SECRET 과 함께 그 계정의 비밀번호(대표) 또는 비밀번호 값(일반 관리자)을 섞는다.
그래서 비밀번호를 바꾸면 전에 받은 표가 모두 무효가 된다(표를 도둑맞았을 때 비밀번호만 바꾸면 된다).
"""
import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request

from app.config import Settings, get_settings
from app.store import get_store

COOKIE = "jm_admin"
SESSION_HOURS = 12
REQUIRED = ("ADMIN_EMAIL", "ADMIN_PASSWORD", "SESSION_SECRET", "DATABASE_URL")


def now() -> datetime:
    return datetime.now(timezone.utc)


def norm_email(email: str) -> str:
    return (email or "").strip().lower()


def _sign(payload: str, exp: str, secret: str) -> str:
    return hmac.new(secret.encode(), f"{payload}.{exp}".encode(), hashlib.sha256).hexdigest()


def make_token(email: str, secret: str, now: datetime) -> str:
    payload = base64.urlsafe_b64encode(norm_email(email).encode()).decode().rstrip("=")
    exp = str(int((now + timedelta(hours=SESSION_HOURS)).timestamp()))
    return f"{payload}.{exp}.{_sign(payload, exp, secret)}"


def read_token(token: str, secret: str, now: datetime) -> str | None:
    """표가 진짜이고 만료 전이면 이메일을, 아니면 None 을 돌려준다."""
    try:
        payload, exp, sig = (token or "").split(".")
        if not secret or not hmac.compare_digest(sig.encode(), _sign(payload, exp, secret).encode()):
            return None
        if int(exp) < now.timestamp():
            return None
        return base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)).decode()
    except (ValueError, UnicodeError):
        return None


def peek_email(token: str) -> str | None:
    """서명을 확인하기 전에, 표가 누구 것이라고 적혀 있는지만 읽는다(그 계정의 열쇠로 서명을 확인하려고)."""
    try:
        payload = (token or "").split(".")[0]
        return base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)).decode() or None
    except (ValueError, UnicodeError):
        return None


def account_for(email: str, settings, store) -> tuple[str, str] | None:
    """그 이메일의 (역할, 서명에 섞을 값). 없는 계정이면 None."""
    if same(email, norm_email(settings.ADMIN_EMAIL)):
        return "owner", settings.ADMIN_PASSWORD
    account = store.get_admin(email)
    return ("editor", account["password_hash"]) if account else None


def signing_key(settings, stamp: str) -> str:
    return f"{settings.SESSION_SECRET}|{stamp}"


def set_session_cookie(response, email: str, settings, stamp: str) -> None:
    response.set_cookie(COOKIE, make_token(email, signing_key(settings, stamp), now()), max_age=SESSION_HOURS * 3600,
                        httponly=True, secure=True, samesite="strict", path="/api/admin")


def check_token(token: str, secret: str, now: datetime) -> bool:
    return read_token(token, secret, now) is not None


def same(a: str, b: str) -> bool:
    """글자열 비교(걸린 시간으로 내용을 짐작하지 못하게)."""
    return hmac.compare_digest(a.encode(), b.encode())


def hash_password(password: str) -> str:
    """비밀번호를 한 방향으로 바꾼 값(scrypt). 원문은 어디에도 저장하지 않는다. 꼴: scrypt$<소금>$<값>"""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        kind, salt, digest = stored.split("$")
        if kind != "scrypt":
            return False
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(got, bytes.fromhex(digest))
    except ValueError:
        return False


# 없는 계정으로 로그인해도 있는 계정과 같은 시간이 걸리게 견주는 값
DUMMY_HASH = hash_password(secrets.token_hex(8))


def require_configured(settings: Settings = Depends(get_settings)) -> Settings:
    """필요한 환경 변수가 하나라도 비면 관리자 기능 전체를 닫는다(기본 비밀번호 없음)."""
    if any(not getattr(settings, k) for k in REQUIRED):
        raise HTTPException(503, "관리자 기능이 설정되지 않았습니다.")
    return settings


def require_admin(request: Request, settings: Settings = Depends(require_configured), store=Depends(get_store)) -> dict:
    denied = HTTPException(401, "로그인이 필요합니다.")
    token = request.cookies.get(COOKIE, "")
    email = peek_email(token)
    if email is None:
        raise denied
    account = account_for(email, settings, store)       # 뺀 관리자는 표가 남아 있어도 바로 막힌다
    if account is None:
        raise denied
    role, stamp = account
    if read_token(token, signing_key(settings, stamp), now()) != email:
        raise denied
    return {"email": email, "role": role}


def require_owner(who: dict = Depends(require_admin)) -> dict:
    if who["role"] != "owner":
        raise HTTPException(403, "대표 관리자만 할 수 있습니다.")
    return who
