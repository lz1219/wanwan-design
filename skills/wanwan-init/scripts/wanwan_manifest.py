"""Validate project paths, registered skills and upstream file sets."""

import hashlib
import json
import re
import subprocess




MANIFEST = ".wanwan/manifest.json"
JOURNAL = ".wanwan/transaction.json"
ENTRY_MARKER = "<!-- wanwan -->"
OLD_MANIFEST = ".ai-workflow.json"
OLD_JOURNAL = ".ai-workflow-transaction.json"
LEGACY_NAMES = {
    "wanwan-onboard": "wanwan-init", "wanwan-change": "wanwan-design",
    "project-onboard": "wanwan-init", "change-design": "wanwan-design",
    "relay-onboard": "wanwan-init", "relay-change": "wanwan-design",
}
LAYER_PREFIX = {
    "overlay": ".wanwan/overlays/",
    "preset": ".wanwan/presets/",
    "extension": ".wanwan/extensions/",
}


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def path_parts(relative):
    """Validate portable path syntax without consulting a working tree."""
    if not isinstance(relative, str) or not relative or "\\" in relative:
        raise ValueError(f"Invalid relative path: {relative!r}")
    parts = relative.split("/")
    for part in parts:
        if (part in ("", ".", "..") or part.endswith((".", " "))
                or re.search(r'[<>:"|?*\x00-\x1f]', part)
                or part.casefold() == ".git"
                or re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part)):
            raise ValueError(f"Unsafe path: {relative!r}")
    return parts


def safe_path(root, relative):
    """Reject traversal, Windows aliases, and symlinks/junctions before any I/O."""
    parts = path_parts(relative)
    path = root
    for index, part in enumerate(parts):
        path = path / part
        if path.is_symlink() or (path.exists() and getattr(path.lstat(), "st_file_attributes", 0) & 0x400):
            raise ValueError(f"Linked path is not supported: {relative}")
        if index < len(parts) - 1 and path.exists() and not path.is_dir():
            raise ValueError(f"Parent path is not a directory: {relative}")
    path.resolve().relative_to(root)
    return path


def target_path(project, target, name):
    if target not in (f".agents/skills/{name}", f".claude/skills/{name}"):
        raise ValueError(f"Unsupported skill target: {target}")
    return safe_path(project, target)


def file_bytes(path):
    if path.exists() and not path.is_file():
        raise ValueError(f"Expected a regular file: {path}")
    return path.read_bytes() if path.exists() else None


def git(source, *args):
    result = subprocess.run(["git", "-C", str(source), *args], capture_output=True)
    if result.returncode:
        # Do not echo remote URLs or credential-bearing Git diagnostics.
        raise ValueError("Git source could not be read; check the checkout and revision.")
    return result.stdout


def upstream_key(url):
    """Allow the optional clone suffix on ordinary GitHub HTTPS repository URLs."""
    if re.fullmatch(r"https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+", url):
        return url.removesuffix(".git")
    return url


def source_files(source, revision, name):
    prefix = f"skills/{name}/"
    files = {}
    folded = set()
    for entry in git(source, "ls-tree", "-rz", revision, "--", prefix).split(b"\0"):
        if not entry:
            continue
        attributes, raw_path = entry.split(b"\t", 1)
        mode, kind, blob = attributes.decode().split()
        if mode != "100644" or kind != "blob":
            raise ValueError("Only regular Git 100644 files are supported; links and executable modes need manual handling.")
        path = raw_path.decode("utf-8")
        if not path.startswith(prefix):
            raise ValueError("Unexpected upstream path")
        relative = path[len(prefix):]
        path_parts(relative)
        if relative.casefold() in folded:
            raise ValueError(f"Case-colliding upstream file: {relative}")
        folded.add(relative.casefold())
        files[relative] = git(source, "cat-file", "blob", blob)
    if "SKILL.md" not in files:
        raise ValueError(f"No SKILL.md in upstream skills/{name}")
    return files


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def validate_manifest(project, manifest, legacy=False):
    if (not isinstance(manifest, dict) or manifest.get("version") != 1
            or not isinstance(manifest.get("skills"), dict)
            or not isinstance(manifest.get("upstream"), str)
            or not isinstance(manifest.get("checks"), list)):
        raise ValueError("Unsupported workflow manifest")
    for name, entry in manifest["skills"].items():
        if not isinstance(entry, dict):
            raise ValueError("Invalid skill entry")
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
            raise ValueError("Invalid skill name")
        target_path(project, entry["target"], name)
        if not re.fullmatch(r"[0-9a-f]{40,64}", entry["revision"]):
            raise ValueError("Invalid source revision")
        if not isinstance(entry["files"], dict):
            raise ValueError("Invalid source file manifest")
        for path, sha in entry["files"].items():
            safe_path(project, entry["target"] + "/" + path)
            if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
                raise ValueError("Invalid source file digest")
    for check in manifest.get("checks", []):
        if not isinstance(check, dict):
            raise ValueError("Invalid validation command")
        if check["cwd"] != ".":
            safe_path(project, check["cwd"])
        if not isinstance(check["argv"], list) or not check["argv"] or any(
                not isinstance(arg, str) or not arg for arg in check["argv"]):
            raise ValueError("Checks require a nonempty argv array")
        if not isinstance(check.get("timeout", 120), int) or check.get("timeout", 120) <= 0:
            raise ValueError("Check timeout must be a positive number of seconds")
    layers = manifest.get("layers", [])
    if not isinstance(layers, list):
        raise ValueError("Invalid layer list")
    seen = set()
    for layer in layers:
        if not isinstance(layer, dict):
            raise ValueError("Invalid layer entry")
        kind = layer.get("kind")
        if kind not in LAYER_PREFIX:
            raise ValueError("Layer kind must be overlay, preset or extension")
        path = layer.get("path")
        prefix = LAYER_PREFIX[kind].replace(".wanwan/", ".ai-workflow/") if legacy else LAYER_PREFIX[kind]
        if not isinstance(path, str) or "\\" in path or not path.startswith(prefix):
            raise ValueError(f"Layer path must live under {LAYER_PREFIX[kind]}")
        if path in seen:
            raise ValueError(f"Duplicate layer path: {path}")
        seen.add(path)
        safe_path(project, path)
        if kind == "overlay":
            target = layer.get("target")
            if not isinstance(target, str) or target not in manifest["skills"]:
                raise ValueError("Overlay target must name an installed skill")
            covers = layer.get("covers", [])
            if not isinstance(covers, list) or any(not isinstance(item, str) or not item for item in covers):
                raise ValueError("Overlay covers must be a list of references")
        else:
            if "target" in layer or "covers" in layer:
                raise ValueError(f"{kind} layers do not take target or covers")
