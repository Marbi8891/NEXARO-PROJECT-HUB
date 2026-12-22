"""Scanner unit tests: parsers and analysis over in-memory snapshots, without database or network."""
import time

import pytest

from app.services.scanner import Snapshot, TreeFile, analyze, fetch_snapshot, fetcher, parsers
from app.services.scanner.parsers import ParseError


def snapshot(files: dict[str, str], **kwargs) -> Snapshot:
    return Snapshot(commit_sha="c" * 40, branch="main",
                    files=[TreeFile(p, len(c), p) for p, c in files.items()],
                    contents={p: c for p, c in files.items() if fetcher.should_read(p)}, **kwargs)


def codes(report: dict) -> set[str]:
    return {f["code"] for f in report["findings"]}


def deps(items) -> dict:
    return {d.name: (d.version, d.scope) for d in items}


# ---------- parsers ----------
def test_requirements():
    found = deps(parsers.parse_requirements(
        "# comment\nFastAPI==0.115.0  # web\nuvicorn[standard]>=0.30 ; python_version > '3.8'\n-r other.txt\n"
        "--index-url https://u:p@host/simple\nplain\nhttps://host/x.whl\n"
        "pkg_a @ git+https://user:s3cret@host/repo.git\n"))
    assert found == {"fastapi": ("==0.115.0", "runtime"), "uvicorn": (">=0.30", "runtime"),
                     "plain": (None, "runtime"), "pkg-a": ("url", "runtime")}


def test_pyproject_pep621_and_poetry():
    pep621 = deps(parsers.parse_pyproject(
        '[project]\ndependencies = ["django>=5"]\n[project.optional-dependencies]\ndev = ["pytest"]\n'
        '[dependency-groups]\nlint = ["ruff==0.6", {include-group = "x"}]\n'))
    assert pep621 == {"django": (">=5", "runtime"), "pytest": (None, "dev"), "ruff": ("==0.6", "dev")}
    poetry = deps(parsers.parse_pyproject(
        '[tool.poetry.dependencies]\npython = "^3.12"\nflask = "^3"\nmine = {git = "https://t@h/x"}\n'
        '[tool.poetry.group.dev.dependencies]\npytest = {version = "^8"}\n'))
    assert poetry == {"flask": ("^3", "runtime"), "mine": ("url", "runtime"), "pytest": ("^8", "dev")}


def test_other_ecosystems():
    assert deps(parsers.parse_package_json(
        '{"dependencies": {"react": "^19", "p": "git+https://tok@h/r"}, "devDependencies": {"vitest": "2"}}')) == {
        "react": ("^19", "runtime"), "p": ("url", "runtime"), "vitest": ("2", "dev")}
    assert deps(parsers.parse_go_mod(
        "module x\nrequire (\n\tgithub.com/gin-gonic/gin v1.10.0\n\tgolang.org/x/net v0.1.0 // indirect\n)\n"
        "require github.com/a/b v1.0.0\nreplace github.com/a/b v1.0.0 => ../b\n")) == {
        "github.com/gin-gonic/gin": ("v1.10.0", "runtime"), "github.com/a/b": ("v1.0.0", "runtime")}
    assert deps(parsers.parse_pom(
        "<dependency><groupId>junit</groupId><artifactId>junit</artifactId><version>4</version>"
        "<scope>test</scope></dependency><dependency><groupId>broken</groupId>")) == {"junit:junit": ("4", "dev")}
    assert deps(parsers.parse_gradle(
        "implementation 'com.a:b:1.0'\ntestImplementation(\"org.junit.jupiter:junit-jupiter:5\")\n")) == {
        "com.a:b": ("1.0", "runtime"), "org.junit.jupiter:junit-jupiter": ("5", "dev")}
    assert deps(parsers.parse_gemfile("gem 'rails', '~> 8.0'\n")) == {"rails": ("~> 8.0", "runtime")}
    assert deps(parsers.parse_csproj('<PackageReference Include="Dapper" Version="2.1" />')) == {
        "Dapper": ("2.1", "runtime")}
    assert deps(parsers.parse_pubspec("name: x\ndependencies:\n  flutter:\n    sdk: flutter\n  http: ^1.2.0\n")) == {
        "flutter": (None, "runtime"), "http": ("^1.2.0", "runtime")}
    assert deps(parsers.parse_cargo('[dependencies]\naxum = "0.7"\n')) == {"axum": ("0.7", "runtime")}
    assert deps(parsers.parse_composer('{"require": {"php": ">=8", "laravel/framework": "^11"}}')) == {
        "laravel/framework": ("^11", "runtime")}


def test_dockerfile_uses_the_final_stage():
    d = parsers.parse_dockerfile(
        "FROM --platform=linux/amd64 node:22 AS build\nUSER node\nFROM python:3.12-slim\nEXPOSE 80 443\n")
    assert d.base_images == ["node:22", "python:3.12-slim"] and d.final_user is None and d.ports == ["80", "443"]
    inherited = parsers.parse_dockerfile("FROM alpine:3 AS base\nUSER app\nFROM base\nHEALTHCHECK CMD true\n")
    assert inherited.final_user == "app" and inherited.base_images == ["alpine:3"] and inherited.healthcheck


def test_compose_and_workflow():
    assert parsers.parse_compose_services(
        "name: x\nservices:\n  # note\n  db:\n    image: a\n    environment:\n      K: v\n  web:\n    build: .\n"
        "volumes:\n  data:\n") == ["db", "web"]
    assert parsers.parse_workflow("name: CI\njobs:\n  a:\n    steps:\n      - uses: actions/checkout@v4\n") == (
        "CI", ["actions/checkout@v4"])


@pytest.mark.parametrize("parser,text", [
    (parsers.parse_package_json, "{not json"), (parsers.parse_package_json, "[1]"),
    (parsers.parse_package_json, "[" * 200_000), (parsers.parse_pyproject, "= broken"),
    (parsers.parse_pyproject, "a = " + "[" * 200_000), (parsers.parse_dockerfile, "RUN x"),
])
def test_malformed_input_raises_only_parse_error(parser, text):
    with pytest.raises(ParseError):
        parser(text)


@pytest.mark.parametrize("parser,text", [
    (parsers.parse_package_json, '{"dependencies": [1], "devDependencies": {"a": 5}}'),
    (parsers.parse_pyproject, 'project = 3\n[tool]\npoetry = "x"\n'),
    (parsers.parse_pyproject, "[project]\ndependencies = {a = 1}\n"),
])
def test_unexpected_types_are_tolerated(parser, text):
    parser(text)


@pytest.mark.parametrize("parser,line", [
    (parsers.parse_requirements, "a" + " " * 990 + "\t!"), (parsers.parse_go_mod, "require " + "a." * 490),
    (parsers.parse_gemfile, "gem " + " " * 900 + "'"), (parsers.parse_gradle, "implementation" + "(" * 900),
    (parsers.parse_csproj, "<PackageReference" + " " * 900), (parsers.parse_pom, "<dependency>" * 80),
])
def test_hostile_input_is_parsed_quickly(parser, line):
    text = "\n".join([line] * (fetcher.MAX_FILE_BYTES // len(line)))
    started = time.monotonic()
    parser(text)
    assert time.monotonic() - started < 3


# ---------- analysis ----------
def test_full_report():
    report = analyze(snapshot({
        "README.md": "# x", "LICENSE": "MIT", ".gitignore": "x", "docs/guide.md": "g",
        "backend/requirements.txt": "fastapi==1\nsqlalchemy>=2\n", "backend/requirements-dev.txt": "pytest==8\n",
        "backend/app/main.py": "x" * 300, "backend/tests/test_main.py": "x" * 100,
        "web/package.json": '{"dependencies": {"react": "19"}}', "web/package-lock.json": "{}",
        "web/src/app.ts": "x" * 100,
        "Dockerfile": "FROM python:3.12\nUSER app\n", "docker-compose.yml": "services:\n  api:\n    build: .\n",
        ".github/workflows/ci.yml": "name: CI\n  - uses: github/codeql-action/init@v3\n",
        ".github/dependabot.yml": "version: 2",
    }))
    assert [(x["name"], x["percent"]) for x in report["languages"]][0] == ("Python", 80.0)
    assert {f["name"] for f in report["frameworks"]} == {"FastAPI", "SQLAlchemy", "React"}
    assert {m["name"] for m in report["package_managers"]} == {"pip", "npm"}
    assert {(d["name"], d["scope"]) for d in report["dependencies"]["items"]} == {
        ("fastapi", "runtime"), ("sqlalchemy", "runtime"), ("pytest", "dev"), ("react", "runtime")}
    assert report["docker"]["compose"] == [{"path": "docker-compose.yml", "services": ["api"]}]
    assert report["ci"][0]["name"] == "CI"
    assert report["testing"]["frameworks"][0]["name"] == "pytest" and report["testing"]["test_files"] == 1
    assert {t["name"] for t in report["security"]["tools"]} == {"codeql", "dependabot"}
    assert codes(report) == {"python_unpinned", "security_policy_missing"}


def test_risky_files_are_reported_by_name_only():
    files = {".env": "TOKEN=s3cret", "a/.env.production": "x", ".env.example": "x", "certs/server.key": "k"}
    snap = snapshot(files)
    assert snap.contents == {}
    report = analyze(snap)
    by_code = {f["code"]: f for f in report["findings"]}
    assert by_code["env_file_committed"]["evidence"] == [".env", "a/.env.production"]
    assert by_code["env_file_committed"]["kind"] == "verified"
    assert by_code["key_file_committed"]["evidence"] == ["certs/server.key"]
    assert "s3cret" not in str(report)


def test_docker_findings():
    report = analyze(snapshot({"Dockerfile": "FROM node\n", "b/Dockerfile": "FROM a/b@sha256:1\nUSER 0:0\n",
                               "c/Dockerfile": "ARG V\nFROM host:5000/img:$V\nUSER app\n"}))
    by_code = {f["code"]: f for f in report["findings"]}
    assert by_code["docker_root_user"]["evidence"] == ["Dockerfile", "b/Dockerfile"]
    assert by_code["docker_floating_tag"]["evidence"] == ["Dockerfile: node"]


def test_missing_files_are_not_claimed_when_the_listing_is_incomplete():
    files = {"package.json": "{}", "a.js": "x"}
    assert {"node_lockfile_missing", "tests_missing", "ci_missing", "readme_missing"} <= codes(analyze(snapshot(files)))
    partial = analyze(snapshot(files, truncated=True))
    assert partial["findings"] == [] and "tree_truncated" in partial["limitations"]


def test_workspace_lockfile_covers_nested_packages():
    assert "node_lockfile_missing" not in codes(analyze(snapshot({"pnpm-lock.yaml": "", "apps/a/package.json": "{}"})))


def test_broken_manifest_does_not_abort_the_scan():
    report = analyze(snapshot({"package.json": "{", "requirements.txt": "flask==3\n"}))
    assert report["skipped"] == [{"path": "package.json", "reason": "parse_error"}]
    assert report["frameworks"][0]["name"] == "Flask"


def test_text_is_sanitised():
    report = analyze(snapshot({"package.json": '{"dependencies": {"a\\u0000\\ud800' + "b" * 500 + '": "1"}}'}))
    name = report["dependencies"]["items"][0]["name"]
    name.encode("utf-8")
    assert "\0" not in name and len(name) == 300


# ---------- limits ----------
class StubGithub:
    def __init__(self, entries, content=b"x==1"):
        self.entries, self.content, self.read = entries, content, []

    def get_head(self, *_):
        return "c" * 40, "t" * 40

    def get_tree(self, *_):
        return self.entries, False

    def get_blob(self, _, sha):
        self.read.append(sha)
        return self.content


def entry(path, size=10, **kw):
    return {"path": path, "type": "blob", "mode": "100644", "size": size, "sha": path, **kw}


def test_reads_only_manifests_and_never_follows_links():
    gh = StubGithub([entry("a/requirements.txt"), entry(".env"), entry("main.py"), entry("id_rsa"),
                     entry("requirements.txt", mode="120000"), entry("node_modules/x/package.json"),
                     {"path": "lib", "type": "commit", "mode": "160000", "sha": "s"}])
    snap = fetch_snapshot(gh, "o/r", "main")
    assert gh.read == ["a/requirements.txt"]
    assert snap.symlinks == 1 and snap.submodules == 1


def test_file_and_size_limits():
    many = [entry(f"d{i:03}/package.json") for i in range(fetcher.MAX_FILES_READ + 5)]
    gh = StubGithub([entry("package.json", size=fetcher.MAX_FILE_BYTES + 1), *many])
    snap = fetch_snapshot(gh, "o/r", "main")
    assert len(gh.read) == fetcher.MAX_FILES_READ
    reasons = [s.reason for s in snap.skipped]
    assert reasons.count("too_large") == 1 and reasons.count("file_limit") == 5


def test_total_size_limit():
    size = fetcher.MAX_FILE_BYTES
    gh = StubGithub([entry(f"d{i:02}/package.json", size=size) for i in range(14)], content=b"x" * size)
    snap = fetch_snapshot(gh, "o/r", "main")
    assert len(gh.read) == fetcher.MAX_TOTAL_BYTES // size
    assert {s.reason for s in snap.skipped} == {"total_limit"}


def test_time_limit():
    ticks = iter([0.0, 1.0, fetcher.MAX_SECONDS + 1, fetcher.MAX_SECONDS + 2])
    gh = StubGithub([entry(f"d{i}/package.json") for i in range(3)])
    snap = fetch_snapshot(gh, "o/r", "main", clock=lambda: next(ticks))
    assert len(gh.read) == 1 and [s.reason for s in snap.skipped] == ["time_limit"] * 2


def test_binary_manifest_is_skipped():
    snap = fetch_snapshot(StubGithub([entry("package.json")], content=b"\0\1"), "o/r", "main")
    assert snap.contents == {} and snap.skipped[0].reason == "binary"
