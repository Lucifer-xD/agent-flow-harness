"""Pictures and videos a reply points to are shown in the chat: /api/media serves a file the reply names by its path,
and keeps a copy of a linked one so it stays visible after the link stops working."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from afh import api as apimod
from afh import store

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "AFH_DIR", tmp_path / "home")
    monkeypatch.setitem(apimod.ACCESS, "token", None)
    monkeypatch.setitem(apimod.ACCESS, "hosts", set())
    return TestClient(apimod.app)


@pytest.fixture
def web(monkeypatch):
    """The outside world: one picture, one page that is not a picture, one link that has run out."""
    seen = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if request.url.path.endswith("/pic.png"):
            return httpx.Response(200, content=PNG, headers={"content-type": "image/png"})
        if request.url.path.endswith("/page.png"):
            return httpx.Response(200, content=b"<html>", headers={"content-type": "text/html"})
        return httpx.Response(403, content=b"<Error>AccessDenied</Error>", headers={"content-type": "application/xml"})

    real = httpx.AsyncClient

    class Client(real):
        def __init__(self, *a, **kw):
            super().__init__(*a, transport=httpx.MockTransport(answer), **kw)

    monkeypatch.setattr(httpx, "AsyncClient", Client)
    return seen


def test_a_file_in_the_threads_folder_and_a_full_path(client, tmp_path):
    (tmp_path / "proj" / "out").mkdir(parents=True)
    (tmp_path / "proj" / "out" / "a.png").write_bytes(PNG)
    (tmp_path / "proj" / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")

    r = client.get("/api/media", params={"path": "out/a.png", "dir": str(tmp_path / "proj")})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content == PNG
    r = client.get("/api/media", params={"path": str(tmp_path / "proj" / "clip.mp4")})
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4"


def test_only_pictures_and_videos_that_exist(client, tmp_path):
    (tmp_path / "secret.txt").write_text("no")
    assert client.get("/api/media", params={"path": str(tmp_path / "secret.txt")}).status_code == 404
    assert client.get("/api/media", params={"path": str(tmp_path / "gone.png")}).status_code == 404


def test_a_linked_picture_is_kept(client, web):
    url = "https://cdn.example.com/u/pic.png?sig=abc"
    r = client.get("/api/media", params={"url": url})
    assert r.status_code == 200 and r.content == PNG and r.headers["content-type"] == "image/png"
    r = client.get("/api/media", params={"url": url})
    assert r.status_code == 200 and r.content == PNG
    assert web == [url]  # the second time it came from the copy


def test_a_link_that_is_not_a_picture_or_has_run_out(client, web):
    assert client.get("/api/media", params={"url": "https://cdn.example.com/page.png"}).status_code == 404
    assert client.get("/api/media", params={"url": "https://cdn.example.com/expired.png"}).status_code == 404
    assert not list((store.AFH_DIR / "media-cache").glob("*"))  # nothing half-written is left


def test_only_https_links_to_outside_addresses(client, web):
    for url in ("http://cdn.example.com/pic.png", "https://127.0.0.1/pic.png", "https://192.168.1.4/pic.png",
                "https://localhost/pic.png", "https://cdn.example.com/pic.svg"):
        assert client.get("/api/media", params={"url": url}).status_code == 404, url
    assert web == []
