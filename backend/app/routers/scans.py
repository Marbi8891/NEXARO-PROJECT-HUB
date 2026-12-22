"""Repository scanner: run a static scan, read its reports and copy results to the project profile."""
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, defer

from ..config import get_settings
from ..db import get_db
from ..models import ScanReport, User
from ..schemas import ScanApplied, ScanBrief, ScanOut
from ..security import audit, current_user, rate_limiter, require_owner
from ..services.scanner import analyze, fetch_snapshot
from .github import _client, _repo_or_404, get_github_transport

router = APIRouter(prefix="/api/repositories/{repo_id}/scans", tags=["scanner"])

KEEP_REPORTS = 10  # per repository
MAX_PROFILE_ITEMS = 100  # same limit as the project form


def _scan_or_404(db: Session, repo_id: int, scan_id: int) -> ScanReport:
    scan = db.get(ScanReport, scan_id)
    if not scan or scan.repository_id != repo_id:
        raise HTTPException(404, "Scan report not found")
    return scan


@router.post("", response_model=ScanOut, status_code=201)
def run_scan(repo_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_owner),
             transport=Depends(get_github_transport)):
    """Scan the default branch. Files are read through the GitHub API and parsed as data, never executed."""
    repo = _repo_or_404(db, repo_id)
    if not rate_limiter.hit(f"scan:{user.id}", get_settings().scan_rate_limit):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many scans, try again in a minute")
    started = time.monotonic()
    with _client(db, user, transport) as gh:
        branch = repo.default_branch or gh.get_repo(repo.full_name)["default_branch"]
        snapshot = fetch_snapshot(gh, repo.full_name, branch)
    if snapshot is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "The repository has no commits on its default branch")
    scan = ScanReport(repository_id=repo.id, commit_sha=snapshot.commit_sha, branch=branch,
                      report=analyze(snapshot), duration_ms=round((time.monotonic() - started) * 1000))
    db.add(scan)
    db.flush()
    old = db.scalars(select(ScanReport).where(ScanReport.repository_id == repo.id).options(defer(ScanReport.report))
                     .order_by(ScanReport.id.desc()).offset(KEEP_REPORTS)).all()
    for report in old:
        db.delete(report)
    audit(db, request, user, "repository.scan", "repository", repo.id, f"Scanned {repo.full_name}")
    db.commit()
    return scan


@router.get("", response_model=list[ScanBrief])
def list_scans(repo_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    """Newest first, without the report body."""
    _repo_or_404(db, repo_id)
    return db.scalars(select(ScanReport).where(ScanReport.repository_id == repo_id)
                      .options(defer(ScanReport.report)).order_by(ScanReport.id.desc())).all()


@router.get("/{scan_id}", response_model=ScanOut)
def get_scan(repo_id: int, scan_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    return _scan_or_404(db, repo_id, scan_id)


def _merge(current: list | None, detected: list[str]) -> tuple[list[str], list[str]]:
    """Keep what the owner wrote and append only what is missing (case-insensitive)."""
    merged = list(current or [])
    known = {str(x).lower() for x in merged}
    added = []
    for name in detected:
        name = name[:80]
        if name.lower() not in known and len(merged) < MAX_PROFILE_ITEMS:
            known.add(name.lower())
            merged.append(name)
            added.append(name)
    return merged, added


@router.post("/{scan_id}/apply", response_model=ScanApplied)
def apply_scan(repo_id: int, scan_id: int, request: Request, db: Session = Depends(get_db),
               user: User = Depends(require_owner)):
    """Add the detected stack to the linked project. A separate step because public projects show their stack."""
    scan = _scan_or_404(db, repo_id, scan_id)
    project = scan.repository.project
    if not project:
        raise HTTPException(status.HTTP_409_CONFLICT, "Link the repository to a project first")
    report = scan.report
    project.languages, languages = _merge(project.languages, [x["name"] for x in report["languages"]])
    project.frameworks, frameworks = _merge(project.frameworks, [x["name"] for x in report["frameworks"]])
    project.dependencies, dependencies = _merge(
        project.dependencies, [d["name"] for d in report["dependencies"]["items"] if d["scope"] == "runtime"])
    audit(db, request, user, "project.apply_scan", "project", project.id,
          f"Added detected stack of {scan.repository.full_name} to {project.name}")
    db.commit()
    return ScanApplied(project_id=project.id, languages=languages, frameworks=frameworks, dependencies=dependencies)
