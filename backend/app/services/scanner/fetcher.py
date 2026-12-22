"""Reads a bounded snapshot of a repository through the GitHub API."""
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from ..github_client import GithubClient
from .rules import COMPOSE_FILES, IGNORED_DIRS

# Resource limits for one scan. MAX_SECONDS plus one GitHub timeout (15 s) stays under nginx's 60 s.
MAX_TREE_FILES = 50_000
MAX_FILES_READ = 60
MAX_FILE_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 3 * 1024 * 1024
MAX_SECONDS = 40.0

MANIFESTS = {
    "package.json", "pyproject.toml", "Pipfile", "pom.xml", "build.gradle", "build.gradle.kts", "composer.json",
    "Gemfile", "go.mod", "Cargo.toml", "pubspec.yaml",
}
_REQUIREMENTS = re.compile(r"requirements[\w.-]{0,60}\.txt$")
_WORKFLOW = re.compile(r"\.github/workflows/[^/]+\.ya?ml$")


@dataclass(frozen=True)
class TreeFile:
    path: str
    size: int
    sha: str

    @property
    def name(self) -> str:
        return PurePosixPath(self.path).name


@dataclass(frozen=True)
class SkippedFile:
    path: str
    reason: str  # too_large | file_limit | total_limit | time_limit | unavailable | binary | parse_error


@dataclass
class Snapshot:
    commit_sha: str
    branch: str
    files: list[TreeFile]
    contents: dict[str, str] = field(default_factory=dict)
    skipped: list[SkippedFile] = field(default_factory=list)
    truncated: bool = False
    symlinks: int = 0
    submodules: int = 0


def is_ignored(path: str) -> bool:
    return any(part in IGNORED_DIRS for part in PurePosixPath(path).parts[:-1])


def is_dockerfile(name: str) -> bool:
    return name == "Dockerfile" or name.startswith("Dockerfile.") or name.endswith(".Dockerfile")


def is_requirements(path: str) -> bool:
    p = PurePosixPath(path)
    return bool(_REQUIREMENTS.fullmatch(p.name)) or (p.parent.name == "requirements" and p.suffix == ".txt")


def is_workflow(path: str) -> bool:
    return bool(_WORKFLOW.fullmatch(path))


def should_read(path: str) -> bool:
    """Only manifests and build configuration. Files that may hold secrets (.env, keys) are never requested."""
    name = PurePosixPath(path).name
    return (name in MANIFESTS or name in COMPOSE_FILES or name.endswith(".csproj") or is_dockerfile(name)
            or is_requirements(path) or is_workflow(path))


def fetch_snapshot(gh: GithubClient, full_name: str, branch: str,
                   clock: Callable[[], float] = time.monotonic) -> Snapshot | None:
    """Return None when the repository has no commits."""
    deadline = clock() + MAX_SECONDS
    head = gh.get_head(full_name, branch)
    if head is None:
        return None
    commit_sha, tree_sha = head
    entries, truncated = gh.get_tree(full_name, tree_sha)

    snap = Snapshot(commit_sha=commit_sha, branch=branch, files=[], truncated=truncated)
    for e in entries:
        if e.get("type") == "commit":
            snap.submodules += 1
        elif e.get("type") == "blob" and e.get("mode") == "120000":
            snap.symlinks += 1  # never followed
        elif e.get("type") == "blob" and not is_ignored(e["path"]):
            if len(snap.files) >= MAX_TREE_FILES:
                snap.truncated = True
                break
            snap.files.append(TreeFile(e["path"], e.get("size") or 0, e["sha"]))

    # Files closest to the root describe the project best, so they are read first.
    wanted = sorted((f for f in snap.files if should_read(f.path)), key=lambda f: (f.path.count("/"), f.path))
    total = 0
    for f in wanted:
        reason = None
        if f.size > MAX_FILE_BYTES:
            reason = "too_large"
        elif len(snap.contents) >= MAX_FILES_READ:
            reason = "file_limit"
        elif total + f.size > MAX_TOTAL_BYTES:
            reason = "total_limit"
        elif clock() >= deadline:
            reason = "time_limit"
        if reason:
            snap.skipped.append(SkippedFile(f.path, reason))
            continue
        raw = gh.get_blob(full_name, f.sha)
        if raw is None:
            snap.skipped.append(SkippedFile(f.path, "unavailable"))
        elif b"\0" in raw:
            snap.skipped.append(SkippedFile(f.path, "binary"))
        else:
            total += len(raw)
            snap.contents[f.path] = raw.decode("utf-8-sig", errors="replace")
    return snap
