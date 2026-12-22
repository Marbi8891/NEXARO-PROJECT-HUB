"""Turns a snapshot into a technical report.

Findings carry a code, not prose: the interface translates them. `kind` separates what the files prove
("verified") from recommendations ("suggestion").
"""
import re
from collections import Counter, defaultdict
from pathlib import PurePosixPath

from . import parsers
from .fetcher import SkippedFile, Snapshot, is_dockerfile, is_requirements, is_workflow
from .rules import (
    COMPOSE_FILES, FRAMEWORKS, LANGUAGES, NODE_LOCKFILES, PACKAGE_MANAGERS, TEST_CONFIG_FILES, TEST_FRAMEWORKS,
)

SCHEMA_VERSION = 1
MAX_DEPENDENCIES = 500
MAX_LISTED = 50
MAX_TEXT = 300

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_ENV_TEMPLATE = {"example", "sample", "template", "dist", "defaults", "test"}
_KEY_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore"}
_KEY_NAMES = {"id_rsa", "id_dsa", "id_ecdsa", "id_ed25519"}
_TEST_FILE = re.compile(r"(test_.+|.+_test|.+[.-](test|spec)|.+Tests?)\.\w+")
_DOC_TYPES = {
    "readme": "readme", "license": "license", "licence": "license", "copying": "license", "changelog": "changelog",
    "contributing": "contributing", "architecture": "architecture", "security": "security",
    "code_of_conduct": "code_of_conduct", "claude": "claude", "agents": "agents",
}
_CI_FILES = {
    ".gitlab-ci.yml": "GitLab CI", "Jenkinsfile": "Jenkins", ".travis.yml": "Travis CI",
    "azure-pipelines.yml": "Azure Pipelines", "bitbucket-pipelines.yml": "Bitbucket Pipelines",
    ".circleci/config.yml": "CircleCI",
}
_SECURITY_CONFIG = {
    ".github/dependabot.yml": "dependabot", ".github/dependabot.yaml": "dependabot", "renovate.json": "renovate",
    ".github/renovate.json": "renovate", ".gitleaks.toml": "gitleaks", ".pre-commit-config.yaml": "pre_commit",
    ".github/CODEOWNERS": "codeowners", "CODEOWNERS": "codeowners", ".snyk": "snyk", ".trivyignore": "trivy",
    ".bandit": "bandit", ".gitleaksignore": "gitleaks",
}
_SECURITY_ACTIONS = {
    "github/codeql-action": "codeql", "aquasecurity/trivy-action": "trivy", "gitleaks/gitleaks-action": "gitleaks",
    "actions/dependency-review-action": "dependency_review",
}


def _clean(value):
    """Repository text ends up in JSON and HTML: drop control characters and lone surrogates, cap the length."""
    if isinstance(value, str):
        return _CONTROL.sub("", value.encode("utf-8", "replace").decode())[:MAX_TEXT]
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    return value


def _parser_for(path: str):
    name = PurePosixPath(path).name
    if is_requirements(path):
        scope = "dev" if re.search(r"dev|test|lint|docs|audit", PurePosixPath(path).stem) else "runtime"
        return lambda text: parsers.parse_requirements(text, scope)
    if name.endswith(".csproj"):
        return parsers.parse_csproj
    return {
        "package.json": parsers.parse_package_json, "pyproject.toml": parsers.parse_pyproject,
        "Pipfile": parsers.parse_pipfile, "pom.xml": parsers.parse_pom, "build.gradle": parsers.parse_gradle,
        "build.gradle.kts": parsers.parse_gradle, "composer.json": parsers.parse_composer,
        "Gemfile": parsers.parse_gemfile, "go.mod": parsers.parse_go_mod, "Cargo.toml": parsers.parse_cargo,
        "pubspec.yaml": parsers.parse_pubspec,
    }.get(name)


def _evidence(found: dict[str, set[str]]) -> list[dict]:
    return [{"name": n, "evidence": sorted(paths)[:5]} for n, paths in sorted(found.items())]


def _is_env_file(name: str) -> bool:
    return name == ".env" or (name.startswith(".env.") and not _ENV_TEMPLATE & set(name.split(".")[2:]))


def _is_test_path(path: str) -> bool:
    p = PurePosixPath(path)
    return p.suffix in LANGUAGES and (
        bool(_TEST_FILE.fullmatch(p.name)) or bool({"tests", "test", "__tests__", "e2e"} & set(p.parts[:-1])))


def _floating_tag(image: str) -> bool:
    if image == "scratch" or "$" in image or "@" in image:
        return False
    _, sep, tag = image.rsplit("/", 1)[-1].partition(":")
    return not sep or tag == "latest"


def analyze(snap: Snapshot) -> dict:
    paths = [f.path for f in snap.files]
    path_set = set(paths)
    skipped = list(snap.skipped)

    # ---------- languages and structure ----------
    lang_files, lang_bytes = Counter(), Counter()
    top_files, top_level_files = Counter(), []
    for f in snap.files:
        lang = LANGUAGES.get(PurePosixPath(f.path).suffix.lower())
        if lang:
            lang_files[lang] += 1
            lang_bytes[lang] += f.size
        head, sep, _ = f.path.partition("/")
        if sep:
            top_files[head] += 1
        else:
            top_level_files.append(f.path)
    code_bytes = sum(lang_bytes.values())
    languages = [{"name": n, "files": lang_files[n], "bytes": b,
                  "percent": round(100 * b / code_bytes, 1) if code_bytes else 0.0}
                 for n, b in lang_bytes.most_common()]

    # ---------- manifests ----------
    dependencies: list[tuple[parsers.Dependency, str]] = []
    dockerfiles, compose, ci = [], [], []
    managers: dict[str, set[str]] = defaultdict(set)
    frameworks: dict[str, set[str]] = defaultdict(set)
    kinds: dict[str, str] = {}
    test_frameworks: dict[str, set[str]] = defaultdict(set)
    security: dict[str, set[str]] = defaultdict(set)

    def add_framework(name: str, kind: str, path: str) -> None:
        frameworks[name].add(path)
        kinds[name] = kind

    for path, text in snap.contents.items():
        name = PurePosixPath(path).name
        try:
            if is_dockerfile(name):
                d = parsers.parse_dockerfile(text)
                dockerfiles.append({"path": path, "base_images": d.base_images, "user": d.final_user,
                                    "healthcheck": d.healthcheck, "ports": d.ports})
            elif name in COMPOSE_FILES:
                compose.append({"path": path, "services": parsers.parse_compose_services(text)})
            elif is_workflow(path):
                wf_name, actions = parsers.parse_workflow(text)
                ci.append({"provider": "GitHub Actions", "path": path, "name": wf_name, "actions": actions})
                for action in actions:
                    tool = _SECURITY_ACTIONS.get("/".join(action.split("@")[0].split("/")[:2]))
                    if tool:
                        security[tool].add(path)
            elif parser := _parser_for(path):
                dependencies += [(d, path) for d in parser(text)]
                if name.startswith("build.gradle") and "com.android.application" in text:
                    add_framework("Android", "mobile", path)
                if name.endswith(".csproj") and "Microsoft.NET.Sdk.Web" in text:
                    add_framework("ASP.NET Core", "backend", path)
        except parsers.ParseError:
            skipped.append(SkippedFile(path, "parse_error"))

    for dep, path in dependencies:
        if hit := FRAMEWORKS.get(dep.ecosystem, {}).get(dep.name):
            add_framework(*hit, path)
        if dep.ecosystem == "maven" and dep.name.startswith("org.springframework.boot:"):
            add_framework("Spring Boot", "backend", path)
        if dep.ecosystem == "maven" and dep.name.split(":")[0] in {"junit", "org.junit.jupiter"}:
            test_frameworks["JUnit"].add(path)
        if hit := TEST_FRAMEWORKS.get(dep.ecosystem, {}).get(dep.name):
            test_frameworks[hit].add(path)

    # ---------- evidence from file names ----------
    docs, env_files, key_files, test_files = [], [], [], []
    for path in paths:
        p = PurePosixPath(path)
        if manager := PACKAGE_MANAGERS.get(p.name):
            managers[manager].add(path)
        if is_requirements(path):
            managers["pip"].add(path)
        if tool := TEST_CONFIG_FILES.get(p.name):
            test_frameworks[tool].add(path)
        if tool := _SECURITY_CONFIG.get(path):
            security[tool].add(path)
        if provider := _CI_FILES.get(path):
            ci.append({"provider": provider, "path": path, "name": None, "actions": []})
        if _is_env_file(p.name):
            env_files.append(path)
        if p.suffix.lower() in _KEY_SUFFIXES or p.name in _KEY_NAMES:
            key_files.append(path)
        if _is_test_path(path):
            test_files.append(path)
        doc_type = _DOC_TYPES.get(p.stem.lower()) if p.suffix.lower() in {"", ".md", ".rst", ".txt"} else None
        if doc_type is None and p.suffix.lower() in {".md", ".rst", ".mdx"}:
            doc_type = "document"
        if doc_type and not is_requirements(path):
            docs.append({"path": path, "type": doc_type})
    docs.sort(key=lambda d: (d["type"] == "document", d["path"].count("/"), d["path"]))
    if any(d["type"] == "security" for d in docs):
        security["security_policy"].update(d["path"] for d in docs if d["type"] == "security")

    # ---------- findings ----------
    findings = []

    def finding(code: str, severity: str, kind: str, evidence: list[str] | None = None, count: int | None = None):
        findings.append({"code": code, "severity": severity, "kind": kind,
                         "evidence": (evidence or [])[:10], "count": count})

    if env_files:
        finding("env_file_committed", "high", "verified", env_files, len(env_files))
    if key_files:
        finding("key_file_committed", "high", "verified", key_files, len(key_files))
    no_user = [d["path"] for d in dockerfiles if (d["user"] or "root").split(":")[0] in {"root", "0"}]
    if no_user:
        finding("docker_root_user", "medium", "verified", no_user, len(no_user))
    floating = [f"{d['path']}: {i}" for d in dockerfiles for i in d["base_images"] if _floating_tag(i)]
    if floating:
        finding("docker_floating_tag", "low", "verified", floating, len(floating))
    unpinned = [(d, p) for d, p in dependencies if is_requirements(p) and not (d.version or "").startswith("==")]
    if unpinned:
        finding("python_unpinned", "low", "verified", [f"{p}: {d.name}" for d, p in unpinned], len(unpinned))

    # The absence of a file can only be stated when the whole file listing was received.
    if not snap.truncated and paths:
        doc_types = {d["type"] for d in docs}
        manifests = [p for p in paths if PurePosixPath(p).name == "package.json"]
        # A lockfile in any parent directory covers workspaces.
        without_lock = [m for m in manifests if not any(
            str(parent / lock) in path_set for parent in PurePosixPath(m).parents for lock in NODE_LOCKFILES)]
        if without_lock:
            finding("node_lockfile_missing", "medium", "verified", without_lock, len(without_lock))
        if ".gitignore" not in path_set:
            finding("gitignore_missing", "medium", "verified")
        if "readme" not in doc_types:
            finding("readme_missing", "medium", "suggestion")
        if code_bytes and not test_files and not test_frameworks:
            finding("tests_missing", "medium", "suggestion")
        if code_bytes and not ci:
            finding("ci_missing", "medium", "suggestion")
        if "license" not in doc_types:
            finding("license_missing", "low", "suggestion")
        if "security" not in doc_types:
            finding("security_policy_missing", "low", "suggestion")
        if dependencies and not {"dependabot", "renovate"} & security.keys():
            finding("dependency_updates_missing", "low", "suggestion")

    order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda f: order[f["severity"]])

    limitations = ["static_only", "no_vulnerability_database", "no_secret_content_scan"]
    if snap.truncated:
        limitations.append("tree_truncated")
    if skipped:
        limitations.append("files_skipped")
    if snap.submodules:
        limitations.append("submodules_not_scanned")

    return _clean({
        "schema_version": SCHEMA_VERSION,
        "stats": {
            "files": len(paths), "total_bytes": sum(f.size for f in snap.files), "files_read": len(snap.contents),
            "symlinks": snap.symlinks, "submodules": snap.submodules, "tree_truncated": snap.truncated,
        },
        "languages": languages,
        "frameworks": [{**f, "kind": kinds[f["name"]]} for f in _evidence(frameworks)],
        "package_managers": _evidence(managers),
        "dependencies": {
            "total": len(dependencies),
            "items": [{"name": d.name, "version": d.version, "ecosystem": d.ecosystem, "scope": d.scope, "file": p}
                      for d, p in dependencies[:MAX_DEPENDENCIES]],
        },
        "structure": {
            "directories": [{"name": n, "files": c} for n, c in top_files.most_common(MAX_LISTED)],
            "root_files": sorted(top_level_files)[:MAX_LISTED],
        },
        "docker": {"dockerfiles": dockerfiles, "compose": compose,
                   "dockerignore": any(PurePosixPath(p).name == ".dockerignore" for p in paths)},
        "ci": ci[:MAX_LISTED],
        "testing": {"frameworks": _evidence(test_frameworks), "test_files": len(test_files)},
        "documentation": {"total": len(docs), "items": docs[:MAX_LISTED]},
        "security": {"tools": _evidence(security)},
        "findings": findings,
        "skipped": [{"path": s.path, "reason": s.reason} for s in skipped[:MAX_LISTED]],
        "limitations": limitations,
    })
