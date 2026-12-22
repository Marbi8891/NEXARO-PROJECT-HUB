"""Manifest parsers. Input is untrusted: it is only parsed as data, line by line where possible.

Every parser raises ParseError on malformed input. Versions that are URLs are replaced by "url", because
they can embed access tokens.
"""
import json
import re
import tomllib
from dataclasses import dataclass, field

MAX_LINE = 1000  # longer lines are dropped; keeps every regular expression cheap


class ParseError(ValueError):
    pass


@dataclass(frozen=True)
class Dependency:
    name: str
    version: str | None
    ecosystem: str
    scope: str  # runtime | dev


@dataclass
class DockerfileInfo:
    base_images: list[str] = field(default_factory=list)
    final_user: str | None = None
    healthcheck: bool = False
    ports: list[str] = field(default_factory=list)


def _lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if len(line) <= MAX_LINE]


def _version(value: object) -> str | None:
    if isinstance(value, dict):
        if any(k in value for k in ("git", "url", "path")):
            return "url"
        value = value.get("version")
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    if "/" in value or "@" in value:
        return "url"
    return value[:60]


def _table(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _strings(value: object) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def _json(text: str) -> dict:
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ParseError("invalid JSON") from exc
    if not isinstance(data, dict):
        raise ParseError("expected a JSON object")
    return data


def _toml(text: str) -> dict:
    try:
        return tomllib.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ParseError("invalid TOML") from exc


# ---------- Python ----------
_PEP508 = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(.*)", re.DOTALL)


def normalize_python(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _requirement(spec: str, scope: str) -> Dependency | None:
    m = _PEP508.fullmatch(spec.strip()) if len(spec) <= MAX_LINE else None
    if not m:
        return None
    rest = m[2].split(";")[0].split(" --")[0].strip().strip("()")
    if rest and rest[0] not in "=<>!~@":
        return None
    return Dependency(normalize_python(m[1]), _version(rest), "python", scope)


def parse_requirements(text: str, scope: str = "runtime") -> list[Dependency]:
    out = []
    for line in _lines(text):
        line = re.split(r"(?:^|\s)#", line, maxsplit=1)[0].strip().rstrip("\\").strip()
        if line and not line.startswith("-"):
            dep = _requirement(line, scope)
            if dep:
                out.append(dep)
    return out


def parse_pyproject(text: str) -> list[Dependency]:
    data = _toml(text)
    project = _table(data.get("project"))
    specs = [(s, "runtime") for s in _strings(project.get("dependencies"))]
    for group in _table(project.get("optional-dependencies")).values():
        specs += [(s, "dev") for s in _strings(group)]
    for group in _table(data.get("dependency-groups")).values():
        specs += [(s, "dev") for s in _strings(group)]
    out = [d for s, scope in specs if (d := _requirement(s, scope))]

    poetry = _table(_table(data.get("tool")).get("poetry"))
    groups = [(poetry.get("dependencies"), "runtime"), (poetry.get("dev-dependencies"), "dev")]
    groups += [(_table(g).get("dependencies"), "dev") for g in _table(poetry.get("group")).values()]
    for deps, scope in groups:
        out += [Dependency(normalize_python(n), _version(v), "python", scope)
                for n, v in _table(deps).items() if n.lower() != "python"]
    return out


def parse_pipfile(text: str) -> list[Dependency]:
    data = _toml(text)
    return [Dependency(normalize_python(n), _version(v), "python", scope)
            for key, scope in (("packages", "runtime"), ("dev-packages", "dev"))
            for n, v in _table(data.get(key)).items()]


# ---------- other ecosystems ----------
def parse_package_json(text: str) -> list[Dependency]:
    data = _json(text)
    return [Dependency(n, _version(v), "npm", scope)
            for key, scope in (("dependencies", "runtime"), ("devDependencies", "dev"))
            for n, v in _table(data.get(key)).items()]


def parse_composer(text: str) -> list[Dependency]:
    data = _json(text)
    return [Dependency(n, _version(v), "composer", scope)
            for key, scope in (("require", "runtime"), ("require-dev", "dev"))
            for n, v in _table(data.get(key)).items() if "/" in n]


def parse_cargo(text: str) -> list[Dependency]:
    data = _toml(text)
    return [Dependency(n, _version(v), "cargo", scope)
            for key, scope in (("dependencies", "runtime"), ("dev-dependencies", "dev"))
            for n, v in _table(data.get(key)).items()]


def parse_go_mod(text: str) -> list[Dependency]:
    out, block = [], None
    for line in _lines(text):
        line = line.strip()
        if line.endswith("("):
            block = line.split("(")[0].strip()
        elif line == ")":
            block = None
        elif block == "require" or line.startswith("require "):
            parts = line.removeprefix("require ").split()
            if len(parts) >= 2 and "/" in parts[0] and parts[1].startswith("v") and "indirect" not in parts[2:]:
                out.append(Dependency(parts[0], parts[1], "go", "runtime"))
    return out


_GEM = re.compile(r"""gem\s+['"]([\w.-]+)['"](?:\s*,\s*['"]([^'"]+)['"])?.*""")


def parse_gemfile(text: str) -> list[Dependency]:
    return [Dependency(m[1], _version(m[2]), "rubygems", "runtime")
            for line in _lines(text) if (m := _GEM.fullmatch(line.strip()))]


def parse_pom(text: str) -> list[Dependency]:
    # Read with string searches instead of an XML parser: no entity expansion and no external entities.
    out = []
    for block in text.split("<dependency>")[1:]:
        block = block.split("</dependency>")[0]

        def tag(name: str, block: str = block) -> str | None:
            start = block.find(f"<{name}>")
            end = block.find(f"</{name}>", start)
            return block[start + len(name) + 2:end].strip() if start >= 0 and end >= 0 else None

        group, artifact = tag("groupId"), tag("artifactId")
        if group and artifact:
            out.append(Dependency(f"{group}:{artifact}", _version(tag("version")), "maven",
                                  "dev" if tag("scope") == "test" else "runtime"))
    return out


_GRADLE = re.compile(
    r"""(implementation|api|compileOnly|runtimeOnly|kapt|ksp|testImplementation|androidTestImplementation)"""
    r"""[\s(]+['"]([\w.-]+:[\w.-]+)(?::([^'"]+))?['"].*""")


def parse_gradle(text: str) -> list[Dependency]:
    return [Dependency(m[2], _version(m[3]), "maven", "dev" if "test" in m[1].lower() else "runtime")
            for line in _lines(text) if (m := _GRADLE.fullmatch(line.strip()))]


_PACKAGE_REF = re.compile(r'<PackageReference\s+Include="([\w.-]+)"(?:\s+Version="([^"]+)")?')


def parse_csproj(text: str) -> list[Dependency]:
    return [Dependency(m[1], _version(m[2]), "nuget", "runtime")
            for line in _lines(text) if (m := _PACKAGE_REF.search(line))]


def _yaml_children(text: str, key: str) -> list[tuple[str, str]]:
    """Direct children (name, inline value) of a top-level YAML mapping, without a YAML parser."""
    out, inside, indent = [], False, None
    for line in _lines(text):
        body = line.strip()
        if not body or body.startswith("#"):
            continue
        depth = len(line) - len(line.lstrip(" "))
        if depth == 0:
            inside = body.split("#")[0].strip() == f"{key}:"
            indent = None
        elif inside:
            indent = depth if indent is None else indent
            name, sep, value = body.partition(":")
            if depth == indent and sep and not name.startswith("-"):
                out.append((name.strip().strip("'\""), value.split(" #")[0].strip()))
    return out


def parse_pubspec(text: str) -> list[Dependency]:
    return [Dependency(n, _version(v.strip("'\"")), "pub", scope)
            for key, scope in (("dependencies", "runtime"), ("dev_dependencies", "dev"))
            for n, v in _yaml_children(text, key)]


# ---------- Docker and CI ----------
def parse_dockerfile(text: str) -> DockerfileInfo:
    info = DockerfileInfo()
    stage_users: dict[str, str | None] = {}
    alias = None
    user: str | None = None
    for line in _lines(text):
        parts = line.split()
        if len(parts) < 2 or parts[0].startswith("#"):
            continue
        instruction = parts[0].upper()
        if instruction == "FROM":
            args = [p for p in parts[1:] if not p.startswith("--")]
            if not args:
                continue
            image = args[0]
            user = stage_users.get(image.lower())
            if image.lower() not in stage_users and image not in info.base_images:
                info.base_images.append(image)
            alias = args[2].lower() if len(args) >= 3 and args[1].upper() == "AS" else None
            if alias:
                stage_users[alias] = user
            info.healthcheck = False
        elif instruction == "USER":
            user = parts[1]
            if alias:
                stage_users[alias] = user
        elif instruction == "HEALTHCHECK":
            info.healthcheck = parts[1].upper() != "NONE"
        elif instruction == "EXPOSE":
            info.ports += [p for p in parts[1:] if p not in info.ports]
    if not info.base_images:
        raise ParseError("no FROM instruction")
    info.final_user = user
    return info


def parse_compose_services(text: str) -> list[str]:
    return [name for name, _ in _yaml_children(text, "services")]


def parse_workflow(text: str) -> tuple[str | None, list[str]]:
    """Workflow name and the actions it uses."""
    name, actions = None, []
    for line in _lines(text):
        if name is None and line.startswith("name:"):
            name = line[5:].split(" #")[0].strip().strip("'\"") or None
        body = line.strip().removeprefix("- ").strip()
        if body.startswith("uses:"):
            action = body[5:].split("#")[0].strip().strip("'\"")
            if action and action not in actions:
                actions.append(action)
    return name, actions
