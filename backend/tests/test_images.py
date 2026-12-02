import re

import pytest

from app import images

URL = "/api/admin/images"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
GIF = b"GIF89a" + b"\x00" * 32
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 32


@pytest.fixture
def uploads(monkeypatch, owner):
    """사진 저장소로 실제로 보내지 않고, 무엇을 보내려 했는지만 모은다."""
    sent = []

    async def fake(data, pathname, content_type):
        sent.append({"size": len(data), "pathname": pathname, "content_type": content_type})
        return f"https://store.example/{pathname}"

    monkeypatch.setattr(images, "upload", fake)
    owner.use(BLOB_READ_WRITE_TOKEN="token")
    return sent


@pytest.mark.parametrize("data, ext, mime", [(PNG, "png", "image/png"), (JPG, "jpg", "image/jpeg"),
                                             (GIF, "gif", "image/gif"), (WEBP, "webp", "image/webp")])
def test_real_images_are_stored_under_a_random_name(owner, uploads, data, ext, mime):
    r = owner.client.post(URL, content=data, headers={"content-type": "application/octet-stream", "x-file-name": "../../evil.exe"})
    assert r.status_code == 201, r.text
    (sent,) = uploads
    assert re.fullmatch(rf"guides/\d{{6}}/[A-Za-z0-9_-]{{16}}\.{ext}", sent["pathname"])
    assert sent["content_type"] == mime and sent["size"] == len(data)
    assert r.json() == {"url": f"https://store.example/{sent['pathname']}"}


@pytest.mark.parametrize("data", [b"<html><script>alert(1)</script></html>", b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"", b"RIFF\x24\x00\x00\x00WAVEfmt "])
def test_content_that_is_not_an_image_is_refused_whatever_it_claims(owner, uploads, data):
    r = owner.client.post(URL, content=data, headers={"content-type": "image/png"})
    assert r.status_code == 415
    assert uploads == []


def test_over_4mb_is_refused(owner, uploads):
    r = owner.client.post(URL, content=PNG + b"\x00" * (4 * 1024 * 1024))
    assert r.status_code == 413 and "4MB" in r.json()["detail"]
    assert uploads == []


def test_without_a_connected_store_upload_is_off(owner, uploads):
    owner.use(BLOB_READ_WRITE_TOKEN="")
    r = owner.client.post(URL, content=PNG)
    assert r.status_code == 503 and "사진 저장소" in r.json()["detail"]


def test_store_failure_is_reported_as_502(owner, uploads, monkeypatch):
    async def boom(data, pathname, content_type):
        raise RuntimeError("store down")
    monkeypatch.setattr(images, "upload", boom)
    assert owner.client.post(URL, content=PNG).status_code == 502


def test_upload_needs_login_and_same_origin(admin, owner, uploads):
    assert owner.client.post(URL, content=PNG, headers={"origin": "https://evil.example"}).status_code == 403
    owner.client.post("/api/admin/logout")
    assert owner.client.post(URL, content=PNG).status_code == 401


def test_sniff():
    assert images.sniff(PNG) == ("png", "image/png")
    assert images.sniff(JPG) == ("jpg", "image/jpeg")
    assert images.sniff(b"GIF87a...") == ("gif", "image/gif")
    assert images.sniff(WEBP) == ("webp", "image/webp")
    assert images.sniff(b"\x89PN") is None
    assert images.sniff(b"") is None
