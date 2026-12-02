"""관리자 화면을 내 PC 에서 눌러 볼 때 쓰는 서버(DB 없이 메모리에 저장, 끄면 사라진다).

  cd backend && python -m tests.run_admin_dev                      → http://127.0.0.1:8010
  cd frontend && API_URL=http://127.0.0.1:8010 npm run dev          → http://localhost:5173/admin/
  로그인: dev@example.com / dev-password-1234

배포 훅은 없고(자동 반영 안 됨 안내가 뜬다), 사진은 올리지 않고 가짜 주소를 돌려준다.
"""
import uvicorn

from app import images
from app.config import Settings, get_settings
from app.main import app
from app.store import MemoryStore, get_store

EMAIL, PASSWORD = "dev@example.com", "dev-password-1234"

store = MemoryStore()
settings = Settings(_env_file=None, ADMIN_EMAIL=EMAIL, ADMIN_PASSWORD=PASSWORD, SESSION_SECRET="dev-only-secret-" * 3,
                    DATABASE_URL="memory", BLOB_READ_WRITE_TOKEN="dev")
app.dependency_overrides[get_settings] = lambda: settings
app.dependency_overrides[get_store] = lambda: store


async def fake_upload(data: bytes, pathname: str, content_type: str) -> str:
    return f"https://placehold.co/800x450/png?text={pathname.rsplit('/', 1)[-1]}"


images.upload = fake_upload

if __name__ == "__main__":
    print(f"관리자 시험 서버: {EMAIL} / {PASSWORD}")
    uvicorn.run(app, host="127.0.0.1", port=8010, lifespan="off")
