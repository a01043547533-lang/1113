"""글에 넣는 사진을 Vercel Blob(사진 저장소)에 올린다.

올리는 방법은 Vercel 공식 파이썬 SDK(vercel-blob 패키지의 `vercel.blob.put_blob`)를 쓴다.
  출처: https://vercel.com/docs/vercel-blob/python-sdk-reference (2026-12-02 확인)
  - put_blob(pathname, body, access="public", content_type=...) → PutResult.url 이 공개 주소
  - 인증은 환경 변수 BLOB_READ_WRITE_TOKEN 을 SDK 가 직접 읽는다(Vercel 에서 Blob 저장소를 연결하면 자동으로 들어옴)
  - 저장소를 만들 때 접근 방식을 Public 으로 골라야 한다(글에 실린 사진은 누구나 볼 수 있어야 하므로)
"""
import secrets
from datetime import datetime, timezone

MAX_BYTES = 4 * 1024 * 1024      # Vercel 함수가 받을 수 있는 요청 크기(4.5MB)보다 조금 작게
YEAR = 365 * 24 * 3600


def sniff(data: bytes) -> tuple[str, str] | None:
    """파일 내용의 첫 바이트로 사진 종류를 알아낸다(이름·Content-Type 은 믿지 않는다). → (확장자, 종류) 또는 None"""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg", "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif", "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "image/webp"
    return None


def new_pathname(ext: str) -> str:
    """올린 사람이 붙인 파일 이름은 쓰지 않고 무작위 이름을 붙인다. 예: guides/202612/Ab3_xY9kLmN0pQrS.png"""
    month = datetime.now(timezone.utc).strftime("%Y%m")
    return f"guides/{month}/{secrets.token_urlsafe(12)}.{ext}"


async def upload(data: bytes, pathname: str, content_type: str) -> str:
    from vercel import blob
    result = await blob.put_blob(pathname, data, access="public", content_type=content_type, cache_control_max_age=YEAR)
    return result.url
