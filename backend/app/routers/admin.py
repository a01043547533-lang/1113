"""관리자 API (/api/admin/*). 로그인(login)을 뺀 모든 주소는 로그인 표가 있어야 한다."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from app import auth
from app.config import Settings
from app.store import get_store

router = APIRouter(prefix="/api/admin", tags=["admin"])

MAX_FAILURES = 5
LOCK_MINUTES = 15


def client_ip(request: Request) -> str:
    """Vercel 은 실제 접속 주소를 x-forwarded-for 의 첫 값으로 넘겨준다."""
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() or (request.client.host if request.client else "unknown")


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response,
          settings: Settings = Depends(auth.require_configured), store=Depends(get_store)):
    ip, at = client_ip(request), auth.now()
    if store.count_failures(ip, at - timedelta(minutes=LOCK_MINUTES)) >= MAX_FAILURES:
        raise HTTPException(429, f"여러 번 틀려서 잠겼습니다. {LOCK_MINUTES}분 뒤에 다시 해 주세요.")
    email = auth.norm_email(body.email)
    # 이메일이 틀려도 비밀번호 비교까지 해서, 걸린 시간으로 이메일이 맞았는지 짐작하지 못하게 한다
    ok = auth.same(email, auth.norm_email(settings.ADMIN_EMAIL)) & auth.same(body.password, settings.ADMIN_PASSWORD)
    if not ok:
        store.add_failure(ip, at)
        raise HTTPException(401, "이메일이나 비밀번호가 맞지 않습니다.")
    response.set_cookie(auth.COOKIE, auth.make_token(email, settings.SESSION_SECRET, at), max_age=auth.SESSION_HOURS * 3600,
                        httponly=True, secure=True, samesite="strict", path="/api/admin")
    return {"email": email, "role": "owner"}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE, path="/api/admin", httponly=True, secure=True, samesite="strict")
    return {"ok": True}


@router.get("/me")
def me(who: dict = Depends(auth.require_admin)):
    return who
