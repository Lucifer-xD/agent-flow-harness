"""What the phone app asks a computer for: uploads named in the address (the relay passes no
x-filename), the project file browser, @ search, and the picture of the screen."""

from __future__ import annotations

import os

import pytest

from afh import store
from tests.test_copy_key import client  # noqa: F401  (fixture)
from tests.test_engine_features import home  # noqa: F401  (fixture)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "shop"
    (root / "src").mkdir(parents=True)
    (root / "node_modules" / "x").mkdir(parents=True)
    (root / "src" / "cart.py").write_text("total = 1\n")
    (root / "README.md").write_text("# Shop\n")
    (root / "node_modules" / "x" / "cart.js").write_text("1")
    store.replace_setting("projects", [str(root)])
    return root


def test_an_upload_takes_its_name_from_the_address(client):  # noqa: F811
    r = client.post("/api/uploads?name=receipt%20march.jpg", content=b"\xff\xd8\xff", headers={"content-type": "image/jpeg"})
    assert r.status_code == 200 and r.json()["name"] == "receipt march.jpg" and r.json()["path"].endswith("receipt march.jpg")
    assert client.post("/api/uploads", content=b"x", headers={"x-filename": "a.txt"}).json()["name"] == "a.txt"


def test_browse_and_search_a_project(client, project):  # noqa: F811
    got = client.get("/api/files/list", params={"path": str(project)}).json()
    assert [(e["name"], e["dir"]) for e in got["entries"]] == [("node_modules", True), ("src", True), ("README.md", False)]
    assert client.get("/api/files/search", params={"directory": str(project), "q": "cart"}).json()["files"] == ["src/cart.py"]
    assert "README.md" in client.get("/api/files/search", params={"directory": str(project)}).json()["files"]
    read = client.get("/api/files/read", params={"path": str(project / "src" / "cart.py")}).json()
    assert read["content"].strip() == "total = 1" and read["binary"] is False


def test_nothing_outside_the_projects(client, project):  # noqa: F811
    outside = str(project.parent)
    for path in ("/api/files/list?path=", "/api/files/read?path=", "/api/files/search?directory="):
        assert client.get(path + outside).status_code == 400
    assert client.get("/api/files/list", params={"path": str(project / ".." )}).status_code == 400


@pytest.mark.skipif(os.name != "nt", reason="Windows only")
def test_a_picture_of_the_screen(client, monkeypatch):  # noqa: F811
    from PIL import Image

    from afh.engine.computer import win

    monkeypatch.setattr(win, "capture", lambda rect: Image.new("RGB", (2400, 1200), "navy"))
    r = client.get("/api/screen?edge=800")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content[:2] == b"\xff\xd8"


def test_what_is_at_work_in_every_project(client, tmp_path):  # noqa: F811
    """The sidebar's "Working now": the threads at work in any project, without its helpers and without the agent's own."""
    from afh.api import engine

    a = engine.create_session(str(tmp_path / "shop"), title="Checkout")
    b = engine.create_session(str(tmp_path / "notes"), title="Sync")
    quiet = engine.create_session(str(tmp_path / "notes"), title="Quiet")
    child = engine.store.create_session(str(tmp_path / "shop"), title="Helper", parent_id=a["id"])
    own = engine.create_session(str(tmp_path / "agent"), title="Rafiq", origin="agent")
    try:
        for s in (a, b, child, own):
            engine.runs[s["id"]] = object()
        got = client.get("/api/sessions/working").json()
        assert {s["id"] for s in got} == {a["id"], b["id"]} and quiet["id"] not in {s["id"] for s in got}
        assert all(s["running"] for s in got) and {s["project"] for s in got} == {str(tmp_path / "shop"), str(tmp_path / "notes")}
    finally:
        for s in (a, b, child, own):
            engine.runs.pop(s["id"], None)
    assert client.get("/api/sessions/working").json() == []


def test_a_project_from_its_name_alone(client, tmp_path):  # noqa: F811
    """From a phone nobody types a path: a name makes the folder in the projects folder, once."""
    store.replace_setting("projectsRoot", str(tmp_path / "Projects"))
    got = client.post("/api/projects", json={"name": "  my   shop "}).json()
    made = tmp_path / "Projects" / "my shop"
    assert made.is_dir() and got["lastProject"] == str(made.resolve()) and got["projects"][0] == str(made.resolve())
    # the same name again is the same project, not a second one
    again = client.post("/api/projects", json={"name": "my shop"}).json()
    assert again["projects"].count(str(made.resolve())) == 1
    # a name is a name: nothing that walks out of the folder or that Windows refuses
    for bad in ("../x", "a/b", "a\\b", "con:", ".hidden", "x" * 81, "what?"):
        assert client.post("/api/projects", json={"name": bad}).status_code >= 400, bad
    assert sorted(p.name for p in (tmp_path / "Projects").iterdir()) == ["my shop"]


def test_rafiqs_own_chat_is_never_a_thread_in_a_list(client, tmp_path):  # noqa: F811
    """His chat lives in his screen: the list of threads (the phone's home, a device's page) leaves it out, his older
    chats too; asking with rafiq=1 still counts it, for "is anything at work here" before an update."""
    from afh import api

    mine = api.engine.create_session(str(tmp_path), title="Fix the cart")
    his = api.engine.create_session(str(tmp_path), title="Rafiq", origin="agent")
    listed = [s["id"] for s in client.get("/api/sessions").json()]
    assert mine["id"] in listed and his["id"] not in listed
    assert his["id"] not in [s["id"] for s in client.get("/api/sessions", params={"directory": str(tmp_path)}).json()]
    assert his["id"] in [s["id"] for s in client.get("/api/sessions", params={"rafiq": 1}).json()]
