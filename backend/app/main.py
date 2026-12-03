import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers import admin, cron, hit, hub



async def _warm():
    """첫 사용자가 오래 기다리지 않게 자주 쓰는 목록을 미리 받아 둔다(실패해도 무시)."""
    from app.routers.hub import _senior_jobs
    from app.clients.qnet import fetch_jm_list
    from app.clients.senuri import fetch_agencies
    from datetime import date
    from app.routers.hub import highlights
    for make in (fetch_jm_list, lambda: _senior_jobs("서울", [], date.today(), detail_n=0), fetch_agencies, highlights):
        try:
            await make()
        except Exception:
            pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    task = asyncio.create_task(_warm())
    yield
    task.cancel()


app = FastAPI(title="50+ 재취업 길잡이 API", version="0.3.0", lifespan=lifespan)

s = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in s.CORS_ORIGINS.split(",")],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(hub.router)
app.include_router(admin.router)
app.include_router(hit.router)
app.include_router(cron.router)


@app.middleware("http")
async def no_store_for_admin(request, call_next):
    """관리자·cron 응답은 어디에도 저장(캐시)되지 않게 한다. 오류 응답도 포함."""
    response = await call_next(request)
    if request.url.path.startswith(("/api/admin", "/api/cron")):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/health")
def health():
    return {"ok": True}
