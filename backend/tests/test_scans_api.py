import pytest

from app.db import SessionLocal
from app.main import app
from app.models import Role, ScanReport, User
from app.routers.github import get_github_transport
from app.routers.scans import KEEP_REPORTS

from .fake_github import TOKEN, FakeGithub

FILES = {
    "README.md": b"# Hub", "requirements.txt": b"fastapi==0.115.0\nprivate-lib==1\n",
    "requirements-dev.txt": b"pytest==8\n", "app/main.py": b"import os\nos.abort()\n", ".env": b"TOKEN=s3cret",
}


@pytest.fixture
def gh(auth_client):
    fake = FakeGithub()
    fake.files = dict(FILES)
    app.dependency_overrides[get_github_transport] = lambda: fake.transport
    assert auth_client.post("/api/github/connect", json={"token": TOKEN}).status_code == 200
    return fake


@pytest.fixture
def repo(auth_client, gh):
    return auth_client.post("/api/github/import", json={"full_name": "octo/hub"}).json()


def test_scan_creates_a_stored_report(auth_client, gh, repo):
    url = f"/api/repositories/{repo['id']}/scans"
    assert auth_client.get(url).json() == []
    r = auth_client.post(url)
    assert r.status_code == 201, r.text
    scan = r.json()
    assert scan["commit_sha"] == "c" * 40 and scan["branch"] == "main"
    assert scan["report"]["frameworks"][0]["name"] == "FastAPI"
    assert "env_file_committed" in {f["code"] for f in scan["report"]["findings"]}
    assert "s3cret" not in r.text and TOKEN not in r.text

    listed = auth_client.get(url).json()
    assert [s["id"] for s in listed] == [scan["id"]] and "report" not in listed[0]
    assert auth_client.get(f"{url}/{scan['id']}").json() == scan
    assert {req.method for req in gh.requests} == {"GET"}
    activity = auth_client.get("/api/dashboard").json()["recent_activity"]
    assert activity[0]["action"] == "repository.scan"


def test_only_the_latest_reports_are_kept(auth_client, gh, repo):
    url = f"/api/repositories/{repo['id']}/scans"
    ids = []
    for _ in range(KEEP_REPORTS):
        ids.append(auth_client.post(url).json()["id"])
    assert auth_client.post(url).status_code == 429  # default limit: 10 per minute
    from app.security import rate_limiter
    rate_limiter.reset()
    ids.append(auth_client.post(url).json()["id"])
    assert [s["id"] for s in auth_client.get(url).json()] == ids[:0:-1]


def test_apply_merges_without_removing_and_stays_out_of_dev_dependencies(auth_client, gh, repo):
    pid = repo["project_id"]
    auth_client.patch(f"/api/projects/{pid}", json={"frameworks": ["Mine", "fastapi"], "is_public": True})
    url = f"/api/repositories/{repo['id']}/scans"
    scan = auth_client.post(url).json()
    assert auth_client.get(f"/api/projects/{pid}").json()["frameworks"] == ["Mine", "fastapi"]  # scan changes nothing

    applied = auth_client.post(f"{url}/{scan['id']}/apply").json()
    assert applied == {"project_id": pid, "languages": [], "frameworks": [],
                       "dependencies": ["fastapi", "private-lib"]}
    project = auth_client.get(f"/api/projects/{pid}").json()
    assert project["frameworks"] == ["Mine", "fastapi"] and project["dependencies"] == ["fastapi", "private-lib"]
    assert auth_client.post(f"{url}/{scan['id']}/apply").json()["dependencies"] == []

    public = auth_client.get("/api/public/projects").text
    assert "private-lib" not in public and "findings" not in public


def test_errors(auth_client, gh, repo):
    url = f"/api/repositories/{repo['id']}/scans"
    assert auth_client.post("/api/repositories/999/scans").status_code == 404
    assert auth_client.get(f"{url}/999").status_code == 404
    scan = auth_client.post(url).json()
    other = auth_client.post("/api/github/import", json={"full_name": "octo/secret"}).json()
    assert auth_client.get(f"/api/repositories/{other['id']}/scans/{scan['id']}").status_code == 404
    auth_client.put(f"/api/repositories/{repo['id']}/project", json={"project_id": None})
    assert auth_client.post(f"{url}/{scan['id']}/apply").status_code == 409
    gh.files = {}
    assert auth_client.post(url).status_code == 409  # empty repository


def test_removing_the_repository_removes_its_reports(auth_client, gh, repo):
    auth_client.post(f"/api/repositories/{repo['id']}/scans")
    assert auth_client.delete(f"/api/repositories/{repo['id']}").status_code == 204
    with SessionLocal() as db:
        assert db.query(ScanReport).count() == 0


def test_permissions(auth_client, gh, repo):
    url = f"/api/repositories/{repo['id']}/scans"
    scan = auth_client.post(url).json()
    csrf = auth_client.headers.pop("X-CSRF-Token")
    assert auth_client.post(url).status_code == 403
    auth_client.headers["X-CSRF-Token"] = csrf
    with SessionLocal() as db:
        db.query(User).update({"role": Role.VIEWER})
        db.commit()
    assert auth_client.get(f"{url}/{scan['id']}").status_code == 200
    assert auth_client.post(url).status_code == 403
    assert auth_client.post(f"{url}/{scan['id']}/apply").status_code == 403
    auth_client.cookies.clear()
    assert auth_client.get(url).status_code == 401
