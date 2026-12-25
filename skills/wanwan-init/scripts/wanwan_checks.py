"""Check project layers, health and configured verification commands."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from wanwan_manifest import (
    JOURNAL,
    LAYER_PREFIX,
    LEGACY_NAMES,
    MANIFEST,
    digest,
    file_bytes,
    safe_path,
    validate_manifest,
)


def check_executable(cwd, executable):
    if executable == "{python}":
        return sys.executable
    if os.path.dirname(executable) or Path(executable).is_absolute():
        path = (cwd / executable).resolve()
        return str(path) if path.is_file() and os.access(path, os.X_OK) else None
    return shutil.which(executable)


def run_checks(project, checks):
    for check in checks:
        cwd = project if check["cwd"] == "." else safe_path(project, check["cwd"])
        argv = [sys.executable if arg == "{python}" else arg for arg in check["argv"]]
        argv[0] = check_executable(cwd, check["argv"][0])
        if argv[0] is None:
            raise ValueError("Validation executable is unavailable in its working directory")
        result = subprocess.run(argv, cwd=cwd, timeout=check.get("timeout", 120),
                                env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        if result.returncode:
            raise ValueError(f"Validation failed with exit code {result.returncode}")


def front_matter(text):
    """Read the small YAML subset used by SKILL.md and overlay files."""
    lines = text.replace("\r\n", "\n").splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("Missing front matter")
    try:
        end = lines.index("---", 1)
    except ValueError:
        raise ValueError("Unclosed front matter") from None
    metadata = {}
    current = None
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0] in " \t" and line.strip().startswith("- "):
            if current is None:
                raise ValueError("List item without a key in front matter")
            metadata.setdefault(current, [])
            if not isinstance(metadata[current], list):
                metadata[current] = []
            metadata[current].append(line.strip()[2:].strip().strip("\"'"))
            continue
        key, separator, value = line.partition(":")
        if not separator:
            raise ValueError(f"Invalid front matter line: {line}")
        current = key.strip()
        value = value.strip()
        if value.startswith("[") and value.endswith("]"):
            metadata[current] = [item.strip().strip("\"'") for item in value[1:-1].split(",") if item.strip()]
        else:
            metadata[current] = value.strip("\"'") if value else []
    return metadata


def headline_set(path):
    text = path.read_text(encoding="utf-8-sig")
    return {
        re.sub(r"\s+#+\s*$", "", match.group(1)).strip()
        for match in re.finditer(r"(?m)^#{1,6}\s+(.+?)\s*$", text)
    }


def layer_problems(project, manifest, layer):
    """Validate one registered layer against the current project."""
    problems = []
    kind = layer["kind"]
    path = safe_path(project, layer["path"])
    if not path.exists():
        return [f"{layer['path']}: layer path is missing"]
    if kind == "overlay":
        if not path.is_file():
            return [f"{layer['path']}: overlay must be a file"]
        entry = manifest["skills"].get(layer.get("target"))
        if entry is None:
            return [f"{layer['path']}: overlay target is not installed: {layer.get('target')}"]
        for cover in layer.get("covers", []):
            file, _, heading = cover.partition("#")
            if not file:
                problems.append(f"{layer['path']}: invalid cover reference: {cover}")
                continue
            try:
                document = safe_path(project, entry["target"] + "/" + file)
            except ValueError as error:
                problems.append(f"{layer['path']}: {error}")
                continue
            if not document.is_file():
                problems.append(f"{layer['path']}: covered file is missing: {cover}")
            elif heading and heading not in headline_set(document):
                problems.append(
                    f"{layer['path']}: covered section no longer exists in the upstream skill: {cover}"
                )
    elif kind == "preset":
        if not path.is_file():
            return [f"{layer['path']}: preset must be a file"]
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError:
            return [f"{layer['path']}: preset is not valid JSON"]
        problems.extend(preset_problems(data, layer["path"]))
    else:
        if not path.is_dir():
            return [f"{layer['path']}: extension must be a directory"]
        skill = path / "SKILL.md"
        if not skill.is_file():
            return [f"{layer['path']}: extension is missing SKILL.md"]
        try:
            metadata = front_matter(skill.read_text(encoding="utf-8-sig"))
        except ValueError as error:
            return [f"{layer['path']}: {error}"]
        if metadata.get("name") != path.name:
            problems.append(f"{layer['path']}: extension name must match its directory: {path.name}")
        if not str(metadata.get("description", "")).strip():
            problems.append(f"{layer['path']}: extension description is empty")
    return problems


def preset_problems(data, label):
    problems = []
    if not isinstance(data, dict):
        return [f"{label}: preset must be a JSON object"]
    for key in ("name", "stack", "runtime", "build", "conventions"):
        if key not in data:
            problems.append(f"{label}: preset is missing {key}")
    build = data.get("build")
    if not isinstance(build, dict) or not isinstance(build.get("commands"), dict) or not build["commands"]:
        problems.append(f"{label}: preset build.commands must be a nonempty object")
    return problems


def add_layer(project, manifest, kind, relative):
    if kind not in LAYER_PREFIX:
        raise ValueError("Layer kind must be overlay, preset or extension")
    relative = relative.replace("\\", "/")
    if not relative.startswith(LAYER_PREFIX[kind]):
        raise ValueError(f"{kind} must live under {LAYER_PREFIX[kind]}")
    path = safe_path(project, relative)
    if not path.exists():
        raise ValueError(f"Layer path does not exist: {relative}")
    entry = {"kind": kind, "path": relative}
    if kind == "overlay":
        if not path.is_file():
            raise ValueError("Overlay must be a file")
        metadata = front_matter(path.read_text(encoding="utf-8-sig"))
        target = metadata.get("target")
        if not isinstance(target, str) or target not in manifest["skills"]:
            raise ValueError("Overlay front matter target must name an installed skill")
        covers = metadata.get("covers", [])
        if isinstance(covers, str):
            covers = [covers]
        if not isinstance(covers, list) or any(not isinstance(item, str) or not item for item in covers):
            raise ValueError("Overlay covers must be a list of file or file#section references")
        entry.update(target=target, covers=covers)
    problems = layer_problems(project, manifest, entry)
    if problems:
        raise ValueError("Layer is not valid:\n" + "\n".join(problems))
    layers = manifest.setdefault("layers", [])
    manifest["layers"] = [item for item in layers if item.get("path") != relative] + [entry]
    return entry


def doctor(project):
    """Inspect the installation offline, without executing registered commands."""
    report = {"healthy": True, "skills": {}, "errors": [], "warnings": []}
    try:
        if safe_path(project, JOURNAL).exists():
            report["errors"].append("Unfinished transaction: run --rollback before installing or updating")
        data = file_bytes(safe_path(project, MANIFEST))
        if data is None:
            raise ValueError("No installation manifest. Use --install for a new installation or --register for a known baseline.")
        manifest = json.loads(data)
        validate_manifest(project, manifest)
        if not manifest["skills"]:
            report["errors"].append("No registered skills")
        for name, entry in manifest["skills"].items():
            missing, modified = [], []
            for path, expected in entry["files"].items():
                data = file_bytes(safe_path(project, entry["target"] + "/" + path))
                if data is None:
                    missing.append(path)
                elif digest(data) != expected:
                    modified.append(path)
            report["skills"][name] = {"revision": entry["revision"], "target": entry["target"],
                                      "missing": missing, "modified": modified}
            if missing:
                report["errors"].append(f"{name}: missing installed files")
            if modified:
                report["warnings"].append(f"{name}: local customization detected; review during update")
            if name in LEGACY_NAMES:
                report["warnings"].append(
                    f"{name}: legacy name; install {LEGACY_NAMES[name]} and run --remove {name} to migrate"
                )
        report["layers"] = {}
        for layer in manifest.get("layers", []):
            problems = layer_problems(project, manifest, layer)
            report["layers"][layer["path"]] = {"kind": layer["kind"], "problems": problems}
            report["errors"].extend(problems)
        if not manifest["checks"]:
            report["errors"].append("No validation commands configured")
        for check in manifest["checks"]:
            cwd = project if check["cwd"] == "." else safe_path(project, check["cwd"])
            if not cwd.is_dir():
                report["errors"].append(f"Validation working directory is missing: {check['cwd']}")
            executable = check["argv"][0]
            if not check_executable(cwd, executable):
                report["errors"].append("Validation executable is unavailable; inspect checks in the manifest")
        agents = file_bytes(safe_path(project, "AGENTS.md")) or b""
        if MANIFEST.encode() not in agents:
            report["warnings"].append("AGENTS.md does not link the installation manifest")
        report["checks"] = len(manifest["checks"])
        report["checks_executed"] = False
    except (ValueError, OSError, KeyError, TypeError) as error:
        report["errors"].append(str(error))
    report["healthy"] = not report["errors"]
    return report
