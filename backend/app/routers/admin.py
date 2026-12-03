"""관리자 API (/api/admin/*). 로그인(login)을 뺀 모든 주소는 로그인 표가 있어야 한다."""
import re
from datetime import datetime, timedelta
from typing import Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from app import auth, images, visits
from app.config import Settings
from app.autowrite import UNVERIFIED_MARK
from app.store import SLUG_RE, AdminExists, NotFound, SlugTaken, get_store

KST = ZoneInfo("Asia/Seoul")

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
    if auth.same(email, auth.norm_email(settings.ADMIN_EMAIL)):
        role, ok, stamp = "owner", auth.same(body.password, settings.ADMIN_PASSWORD), settings.ADMIN_PASSWORD
    else:
        # 없는 계정이어도 같은 계산을 해서, 걸린 시간으로 계정이 있는지 짐작하지 못하게 한다
        account = store.get_admin(email)
        role, ok = "editor", auth.verify_password(body.password, account["password_hash"] if account else auth.DUMMY_HASH)
        ok = ok and account is not None
        stamp = account["password_hash"] if account else ""
    if not ok:
        store.add_failure(ip, at)
        raise HTTPException(401, "이메일이나 비밀번호가 맞지 않습니다.")
    auth.set_session_cookie(response, email, settings, stamp)
    return {"email": email, "role": role}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE, path="/api/admin", httponly=True, secure=True, samesite="strict")
    return {"ok": True}


@router.get("/me")
def me(who: dict = Depends(auth.require_admin)):
    return who


# ---------------------------------------------------------------- 안내 글

class GuideIn(BaseModel):
    slug: str
    title: str = ""
    description: str = ""
    body_md: str = ""
    status: Literal["draft", "review", "published"] = "draft"   # review: 자동으로 쓴 글(검토 대기, 공개 안 됨)
    sort_order: int = 99
    cta_label: str = ""
    cta_url: str = ""


def today_kst() -> str:
    return datetime.now(KST).date().isoformat()


def check_origin(request: Request) -> None:
    """다른 사이트에서 몰래 보낸 쓰기 요청을 막는다(브라우저가 붙이는 Origin 이 우리 주소와 다르면 거절)."""
    origin = request.headers.get("origin")
    # 앞단(프록시·CDN)이 Host 를 바꾸는 경우 원래 주소는 x-forwarded-host 에 온다.
    # 다른 사이트의 페이지는 방문자 브라우저에서 이 헤더를 마음대로 붙일 수 없으므로 믿어도 된다.
    ours = {request.headers.get("host", ""), request.headers.get("x-forwarded-host", "")} - {""}
    if origin and urlparse(origin).netloc not in ours:
        raise HTTPException(403, "다른 사이트에서 온 요청은 받지 않습니다.")


def clean_guide(body: GuideIn) -> dict:
    """앞뒤 공백을 떼고, 저장해도 되는 글인지 본다. 안 되면 422 와 고칠 점을 알려 준다."""
    g = {k: (v.strip() if isinstance(v, str) else v) for k, v in body.model_dump().items()}
    g["body_md"] = body.body_md.strip("\n")
    problems = []
    if not (3 <= len(g["slug"]) <= 80 and SLUG_RE.match(g["slug"])):
        problems.append("주소는 영문 소문자·숫자·붙임표(-)로 3~80자여야 합니다. 예: forklift-license-guide")
    elif g["slug"] == "page":   # /guide/page/2/ 는 가이드 게시판 2쪽 주소라 글 주소로 쓰지 않는다
        problems.append("'page' 는 가이드 게시판 쪽 번호 주소라 쓸 수 없습니다. 다른 주소를 적어 주세요.")
    if not g["title"]:
        problems.append("제목을 적어 주세요.")
    if len(g["title"]) > 200:
        problems.append("제목은 200자까지입니다.")
    if len(g["description"]) > 300:
        problems.append("설명은 300자까지입니다.")
    # "//다른사이트" 는 / 로 시작하지만 바깥 주소라서 따로 막는다
    if g["cta_url"] and (g["cta_url"].startswith("//") or not g["cta_url"].startswith(("/", "https://"))):
        problems.append("끝 단추 주소는 / 또는 https:// 로 시작해야 합니다.")
    if g["status"] == "published":
        if not g["body_md"].strip():
            problems.append("공개하려면 본문이 있어야 합니다.")
        if not g["description"]:
            problems.append("공개하려면 설명(검색 결과에 보이는 글)이 있어야 합니다.")
        if UNVERIFIED_MARK in g["body_md"]:
            problems.append(f"본문에 '{UNVERIFIED_MARK}' 표시가 남아 있습니다. 공식 자료로 확인해 출처를 달거나 문장을 지운 뒤 공개하세요.")
    if problems:
        raise HTTPException(422, " ".join(problems))
    return g


async def request_deploy(store, settings: Settings) -> str:
    """Vercel 배포 훅을 불러 사이트를 다시 만들게 한다. 실패해도 예외를 내지 않고 결과만 알려 준다."""
    if not settings.DEPLOY_HOOK_URL:
        return "no_hook"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(settings.DEPLOY_HOOK_URL)
        if not 200 <= r.status_code < 300:
            return "failed"
    except Exception:       # 주소가 잘못 적힌 경우(httpx.InvalidURL)까지 포함. 글은 이미 저장됐으므로 오류로 만들지 않는다
        return "failed"
    try:
        store.set_setting("last_deploy_request", auth.now().isoformat(timespec="seconds"))
    except Exception:       # 시각을 적지 못해도 요청은 이미 갔다
        pass
    return "requested"


async def deploy_if(needed: bool, store, settings: Settings) -> str:
    return await request_deploy(store, settings) if needed else "not_needed"


@router.get("/guides")
def list_guides(_: dict = Depends(auth.require_admin), store=Depends(get_store)):
    return {"items": [{k: v for k, v in g.items() if k != "body_md"} for g in store.list_guides()]}


@router.get("/guides/{slug}")
def get_guide(slug: str, _: dict = Depends(auth.require_admin), store=Depends(get_store)):
    try:
        return store.get_guide(slug)
    except NotFound:
        raise HTTPException(404, "그 글이 없습니다.")


@router.post("/guides", status_code=201, dependencies=[Depends(check_origin)])
async def create_guide(body: GuideIn, _: dict = Depends(auth.require_admin), store=Depends(get_store),
                       settings: Settings = Depends(auth.require_configured)):
    g = clean_guide(body)
    if g["status"] == "published":
        g.update(published=today_kst(), updated=today_kst(), ever_published=True)
    try:
        saved = store.create_guide(g)
    except SlugTaken:
        raise HTTPException(409, "이미 쓰는 주소입니다. 다른 주소를 적어 주세요.")
    return {"guide": saved, "deploy": await deploy_if(saved["status"] == "published", store, settings)}


@router.put("/guides/{slug}", dependencies=[Depends(check_origin)])
async def update_guide(slug: str, body: GuideIn, _: dict = Depends(auth.require_admin), store=Depends(get_store),
                       settings: Settings = Depends(auth.require_configured)):
    g = clean_guide(body)
    try:
        before = store.get_guide(slug)
    except NotFound:
        raise HTTPException(404, "그 글이 없습니다.")
    if g["slug"] != slug and before["ever_published"]:
        raise HTTPException(409, "한 번 공개한 글은 주소를 바꿀 수 없습니다(검색에 잡힌 주소가 깨집니다).")
    if g["status"] == "published":
        g.update(published=before["published"] or today_kst(), updated=today_kst(), ever_published=True)
    try:
        saved = store.update_guide(slug, g)
    except SlugTaken:
        raise HTTPException(409, "이미 쓰는 주소입니다. 다른 주소를 적어 주세요.")
    except NotFound:
        raise HTTPException(404, "그 글이 없습니다.")
    live = before["status"] == "published" or saved["status"] == "published"
    return {"guide": saved, "deploy": await deploy_if(live, store, settings)}


@router.delete("/guides/{slug}", dependencies=[Depends(check_origin)])
async def delete_guide(slug: str, _: dict = Depends(auth.require_admin), store=Depends(get_store),
                       settings: Settings = Depends(auth.require_configured)):
    try:
        before = store.get_guide(slug)
        store.delete_guide(slug)
    except NotFound:
        raise HTTPException(404, "그 글이 없습니다.")
    return {"deploy": await deploy_if(before["status"] == "published", store, settings)}


@router.post("/publish", dependencies=[Depends(check_origin)])
async def publish(_: dict = Depends(auth.require_admin), store=Depends(get_store),
                  settings: Settings = Depends(auth.require_configured)):
    return {"deploy": await request_deploy(store, settings)}


@router.get("/keywords")
def keyword_queue(_: dict = Depends(auth.require_admin), store=Depends(get_store),
                  settings: Settings = Depends(auth.require_configured)):
    from app.keywords import queue_view
    return queue_view(store, settings.KEYWORD_SITE or "jobmatch")


@router.get("/status")
def status(_: dict = Depends(auth.require_admin), store=Depends(get_store),
           settings: Settings = Depends(auth.require_configured)):
    guides = store.list_guides()
    return {
        "guides": {"published": sum(g["status"] == "published" for g in guides),
                   "draft": sum(g["status"] == "draft" for g in guides),
                   "review": sum(g["status"] == "review" for g in guides)},
        "last_autowrite_error": store.get_setting("last_autowrite_error"),
        "autowrite": {k: bool(getattr(settings, k)) for k in ("CRON_SECRET", "ANTHROPIC_API_KEY", "GOOGLE_ADS_REFRESH_TOKEN")},
        "last_deploy_request": store.get_setting("last_deploy_request"),
        # 키 값은 내보내지 않고 있는지 없는지만 알려 준다
        "keys": {k: bool(getattr(settings, k)) for k in ("WORK24_JOB_KEY", "WORK24_TRAINING_KEY", "DATA_GO_KR_KEY")},
        "deploy_hook": bool(settings.DEPLOY_HOOK_URL),
        "images": bool(settings.BLOB_READ_WRITE_TOKEN),
    }


# ---------------------------------------------------------------- 관리자 여러 명

MIN_PASSWORD = 10
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AdminIn(BaseModel):
    email: str
    password: str


class PasswordIn(BaseModel):
    current: str
    new: str


def check_new_password(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise HTTPException(422, f"비밀번호는 {MIN_PASSWORD}자 이상이어야 합니다.")


@router.get("/admins")
def list_admins(_: dict = Depends(auth.require_owner), store=Depends(get_store)):
    return {"items": [{"email": a["email"], "created_at": a["created_at"]} for a in store.list_admins()]}


@router.post("/admins", status_code=201, dependencies=[Depends(check_origin)])
def add_admin(body: AdminIn, _: dict = Depends(auth.require_owner), store=Depends(get_store),
              settings: Settings = Depends(auth.require_configured)):
    email = auth.norm_email(body.email)
    if not EMAIL_RE.match(email) or len(email) > 200:
        raise HTTPException(422, "이메일 주소를 다시 확인해 주세요.")
    check_new_password(body.password)
    if email == auth.norm_email(settings.ADMIN_EMAIL):
        raise HTTPException(409, "대표 관리자의 이메일입니다.")
    try:
        store.add_admin(email, auth.hash_password(body.password))
    except AdminExists:
        raise HTTPException(409, "이미 있는 관리자입니다.")
    return {"email": email}


@router.delete("/admins/{email}", dependencies=[Depends(check_origin)])
def remove_admin(email: str, _: dict = Depends(auth.require_owner), store=Depends(get_store)):
    try:
        store.remove_admin(auth.norm_email(email))
    except NotFound:
        raise HTTPException(404, "그 관리자가 없습니다.")
    return {"ok": True}


@router.post("/password", dependencies=[Depends(check_origin)])
def change_password(body: PasswordIn, response: Response, who: dict = Depends(auth.require_admin), store=Depends(get_store),
                    settings: Settings = Depends(auth.require_configured)):
    if who["role"] == "owner":
        raise HTTPException(409, "대표 비밀번호는 Vercel 환경 변수(ADMIN_PASSWORD)에서 바꿉니다.")
    account = store.get_admin(who["email"])
    if not account or not auth.verify_password(body.current, account["password_hash"]):
        raise HTTPException(401, "지금 비밀번호가 맞지 않습니다.")
    check_new_password(body.new)
    new_hash = auth.hash_password(body.new)
    store.set_admin_password(who["email"], new_hash)
    # 비밀번호가 바뀌면 전에 받은 표는 모두 무효가 된다. 바꾼 본인은 새 표를 받아 계속 쓴다.
    auth.set_session_cookie(response, who["email"], settings, new_hash)
    return {"ok": True}


# ---------------------------------------------------------------- 방문 통계

@router.get("/stats")
def stats(days: int = 30, _: dict = Depends(auth.require_admin), store=Depends(get_store)):
    if days not in visits.PERIODS:
        raise HTTPException(422, "기간은 7일, 30일, 90일 가운데 하나여야 합니다.")
    today = datetime.now(KST).date()
    store.purge_visits(today - timedelta(days=visits.KEEP_DAYS))
    return visits.summarize(store.visits_since(today - timedelta(days=days - 1)), today, days)


# ---------------------------------------------------------------- 사진 올리기

@router.post("/images", status_code=201, dependencies=[Depends(check_origin)])
async def upload_image(request: Request, _: dict = Depends(auth.require_admin),
                       settings: Settings = Depends(auth.require_configured)):
    """요청 본문이 곧 사진 파일이다. 올리면 글에 넣을 공개 주소를 돌려준다."""
    if not settings.BLOB_READ_WRITE_TOKEN:
        raise HTTPException(503, "사진 저장소가 연결되지 않았습니다. Vercel 에서 Blob 저장소를 만들어 연결해 주세요.")
    too_big = HTTPException(413, "사진은 한 장에 4MB 까지 올릴 수 있습니다.")
    if int(request.headers.get("content-length") or 0) > images.MAX_BYTES:
        raise too_big
    data = await request.body()
    if len(data) > images.MAX_BYTES:
        raise too_big
    kind = images.sniff(data)
    if kind is None:
        raise HTTPException(415, "jpg, png, webp, gif 사진만 올릴 수 있습니다.")
    ext, content_type = kind
    try:
        url = await images.upload(data, images.new_pathname(ext), content_type)
    except Exception:
        raise HTTPException(502, "사진 저장소에 올리지 못했습니다. 잠시 뒤 다시 해 주세요.")
    return {"url": url}
