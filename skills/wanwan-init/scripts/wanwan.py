"""Preview and transactionally update registered, repository-local skills.

Uses an explicitly supplied Git checkout; fetching and choosing a trusted revision
remain the caller's responsibility. Python standard library and Git only.
"""

import argparse
import ast
import base64
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from wanwan_manifest import (
    ENTRY_MARKER,
    JOURNAL,
    LEGACY_NAMES,
    MANIFEST,
    OLD_JOURNAL,
    OLD_MANIFEST,
    digest,
    file_bytes,
    git,
    json_bytes,
    safe_path,
    source_files,
    target_path,
    upstream_key,
    validate_manifest,
)
from wanwan_checks import add_layer, doctor, front_matter, layer_problems, run_checks


def remove_skills(project, names):
    manifest_path = safe_path(project, MANIFEST)
    before_manifest = file_bytes(manifest_path)
    if before_manifest is None:
        raise ValueError("No installation manifest")
    manifest = json.loads(before_manifest)
    validate_manifest(project, manifest)
    changes = []
    targets = []
    for name in names:
        entry = manifest["skills"].get(name)
        if entry is None:
            raise ValueError(f"Skill is not registered: {name}")
        if any(layer.get("target") == name for layer in manifest.get("layers", [])):
            raise ValueError(f"Unregister overlays that target {name} before removing it")
        modified = [
            path for path, expected in entry["files"].items()
            if digest(file_bytes(safe_path(project, entry["target"] + "/" + path))) != expected
        ]
        if modified:
            raise ValueError(
                f"{name} has local changes; move them to an overlay before removing: " + ", ".join(modified)
            )
        root = safe_path(project, entry["target"])
        registered = {Path(path).as_posix() for path in entry["files"]}
        parent_dirs = {
            parent.as_posix()
            for path in registered
            for parent in Path(path).parents
            if parent != Path(".")
        }
        unknown = []
        if root.exists():
            for child in root.rglob("*"):
                relative = child.relative_to(root).as_posix()
                if child.is_symlink() or (
                    child.is_file() and relative not in registered
                ) or (
                    child.is_dir() and relative not in parent_dirs
                    and registered and not any(
                        item.startswith(relative + "/") for item in registered
                    )
                ):
                    unknown.append(relative)
        if unknown:
            raise ValueError(
                f"{name} has unregistered files; move or remove them before removing the skill: "
                + ", ".join(sorted(unknown))
            )
        for path in entry["files"]:
            relative = entry["target"] + "/" + path
            changes.append({"path": relative, "before": pack(file_bytes(safe_path(project, relative))), "after": None})
        manifest["skills"].pop(name)
        manifest["checks"] = [
            check for check in manifest["checks"]
            if entry["target"] not in " ".join(check["argv"])
        ]
        targets.append(entry["target"])
    changes.append({"path": MANIFEST, "before": pack(before_manifest), "after": pack(json_bytes(manifest))})
    apply_changes(project, changes, [])
    for target in targets:
        prune_empty(safe_path(project, target))
    print(f"Removed {', '.join(names)}. Project documents and layers were left unchanged.")


def prune_empty(path):
    if not path.is_dir():
        return
    for child in sorted(path.rglob("*"), key=lambda item: len(item.parts), reverse=True):
        if child.is_dir() and not any(child.iterdir()):
            child.rmdir()
    if not any(path.iterdir()):
        path.rmdir()


def change_record(project, relative, data):
    before = file_bytes(safe_path(project, relative))
    return {"path": relative, "before": pack(before), "after": pack(data)} if before != data else None


def initial_guidance(source, revision, current):
    """Seed the project-owned section once, from the same Git commit as the skills."""
    if re.search(rb"(?im)^[ \t]*#{1,6}[ \t]+wanwan-design[ \t#]*\r?$", current.removeprefix(b"\xef\xbb\xbf")):
        return current
    path = "wanwan-design/AGENTS.md"
    entry = git(source, "ls-tree", revision, "--", path)
    if not entry:  # Older releases and independent skill repositories.
        return current
    if not entry.startswith(b"100644 blob "):
        raise ValueError(f"Expected a regular file at {path}")
    guide = git(source, "cat-file", "blob", f"{revision}:{path}").decode("utf-8-sig").strip()
    if guide.splitlines()[:1] != ["## wanwan-design"] or ENTRY_MARKER in guide:
        raise ValueError(f"Invalid project guidance at {path}")
    print(f"APPEND {path} to project AGENTS.md")
    gap = b"" if not current else (b"\n" if current.endswith(b"\n") else b"\n\n")
    return current + gap + guide.encode("utf-8") + b"\n"


def install(project, source, revision, manifest, before_manifest, args):
    changes = []
    for name in args.install:
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
            raise ValueError("Invalid skill name")
        target = args.target or f".{ 'agents' if args.tool == 'codex' else 'claude' }/skills/{name}"
        target_path(project, target, name)
        if name in manifest["skills"]:
            entry = manifest["skills"][name]
            if entry["target"] != target or entry["revision"] != revision:
                raise ValueError(f"{name} is already registered elsewhere or at another version; use update")
            print(f"ALREADY INSTALLED {name}; preserving local changes")
            continue
        files = source_files(source, revision, name)
        text = files["SKILL.md"].decode("utf-8-sig")
        if not re.search(r"(?m)^name:\s*" + re.escape(name) + r"\s*$", text):
            raise ValueError(f"Skill metadata name does not match: {name}")
        for path, data in files.items():
            if path.endswith(".py"):
                ast.parse(data, filename=path)
            relative = target + "/" + path
            local = file_bytes(safe_path(project, relative))
            if local is not None and local != data:
                raise ValueError(f"Existing file differs; nothing installed: {relative}")
            change = change_record(project, relative, data)
            if change:
                changes.append(change)
                print(f"INSTALL {relative}")
        manifest["skills"][name] = {"target": target, "revision": revision,
                                     "files": {path: digest(data) for path, data in files.items()}}
        # These are workflow smoke checks, never a claim of business acceptance.
        smoke = {"wanwan-design": "requirements.py", "wanwan-init": "maven_preflight.py"}.get(name)
        if smoke and f"scripts/{smoke}" in files:
            check = {"cwd": ".", "argv": ["{python}", "-B", target + "/scripts/" + smoke, "--help"], "timeout": 120}
            if check not in manifest["checks"]:
                manifest["checks"].append(check)
        if name == "wanwan-design":
            board = file_bytes(safe_path(project, "docs/design/README.md")) or b""
            if "由各需求的 `design.md` 和 `tasks.md` 生成。".encode() in board:
                manifest["checks"].append({"cwd": ".", "argv": ["{python}", "-B", target + "/scripts/requirements.py", "--check"], "timeout": 120})
    if args.checks_file:
        manifest["checks"] = json.loads(args.checks_file.read_text(encoding="utf-8-sig"))
    validate_manifest(project, manifest)
    if not manifest["checks"]:
        raise ValueError("This skill needs explicit validation commands via --checks-file")
    for relative in (["AGENTS.md", "CLAUDE.md"] if args.tool == "claude" or (args.target or "").startswith(".claude/") else ["AGENTS.md"]):
        current = file_bytes(safe_path(project, relative)) or b""
        if ENTRY_MARKER.encode() in current:
            continue
        if relative == "AGENTS.md" and set(args.install) & {"wanwan-init", "wanwan-design"}:
            current = initial_guidance(source, revision, current)
        body = ("\n" + ENTRY_MARKER + "\n## wanwan 维护\n\n"
                "安装位置、源版本与检查命令见 `.wanwan/manifest.json`。按任务需要读取其中登记的 Skill。\n"
                "收到“检查工作流”或“更新工作流”时，从登记上游的独立副本使用 wanwan.py，\n"
                "先运行 --doctor；更新先预览确定提交，确认无冲突后按已授权范围应用并验证。\n"
                "<!-- /wanwan -->\n") if relative == "AGENTS.md" else "\n" + ENTRY_MARKER + "\n@AGENTS.md\n<!-- /wanwan -->\n"
        changes.append(change_record(project, relative, current + body.encode("utf-8")))
    after_manifest = json_bytes(manifest)
    if not changes and after_manifest == before_manifest:
        print("Already installed. Use --doctor to inspect local state.")
        return
    changes.append({"path": MANIFEST, "before": pack(before_manifest), "after": pack(after_manifest)})
    if args.dry_run:
        print(f"Installation preview only. Revision: {revision}")
        return
    apply_changes(project, changes, manifest["checks"])
    print("Installation includes workflow smoke checks. Add project acceptance commands when applicable.")


def write_file(path, data):
    if data is None:
        if path.exists():
            path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    old_mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
    descriptor, temporary = tempfile.mkstemp(prefix=".workflow-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if old_mode is not None:
            os.chmod(temporary, old_mode)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def pack(data):
    return base64.b64encode(data).decode("ascii") if data is not None else None


def unpack(data):
    return base64.b64decode(data, validate=True) if data is not None else None


def rollback(project):
    journal_path = safe_path(project, JOURNAL)
    journal = json.loads(journal_path.read_text(encoding="utf-8"))
    changes = journal["changes"]
    # Check ALL files before restoring any. Edits after interruption must survive.
    for change in changes:
        relative = change["path"]
        if (relative not in (MANIFEST, OLD_MANIFEST, "AGENTS.md", "CLAUDE.md")
                and not re.fullmatch(r"\.(agents|claude)/skills/[a-z0-9-]+/.+", relative)
                and not re.fullmatch(r"\.(wanwan|ai-workflow)/(overlays|presets|extensions)/.+", relative)):
            raise ValueError("Unexpected recovery path")
        current = file_bytes(safe_path(project, relative))
        if current not in (unpack(change["before"]), unpack(change["after"])):
            raise ValueError(f"Recovery conflict, preserve journal and resolve manually: {relative}")
    for change in reversed(changes):
        write_file(safe_path(project, change["path"]), unpack(change["before"]))
    journal_path.unlink()
    print("Restored files and source versions from before this update.")


def apply_changes(project, changes, checks, migration=None):
    journal_path = safe_path(project, JOURNAL)
    journal_path.parent.mkdir(parents=True, exist_ok=True)
    with journal_path.open("xb") as stream:
        stream.write(json_bytes({"changes": changes}))
        stream.flush()
        os.fsync(stream.fileno())
    try:
        for change in changes:
            path = safe_path(project, change["path"])
            if file_bytes(path) != unpack(change["before"]):
                raise ValueError(f"File changed since preview: {change['path']}")
            if change["path"] != MANIFEST:
                write_file(path, unpack(change["after"]))
        if migration:
            for layer in migration.get("layers", []):
                problems = layer_problems(project, migration, layer)
                if problems:
                    raise ValueError("\n".join(problems))
        run_checks(project, checks)
        # Checks must be read-only with respect to managed files.
        for change in changes:
            expected = change["before"] if change["path"] == MANIFEST else change["after"]
            if file_bytes(safe_path(project, change["path"])) != unpack(expected):
                raise ValueError(f"Managed file changed during validation: {change['path']}")
        manifest_change = next(change for change in changes if change["path"] == MANIFEST)
        write_file(safe_path(project, MANIFEST), unpack(manifest_change["after"]))
    except BaseException:
        rollback(project)
        raise
    journal_path.unlink()
    print("Update and validation passed; source versions recorded.")


def renamed(text):
    text = text.replace(OLD_MANIFEST, MANIFEST).replace(OLD_JOURNAL, JOURNAL)
    text = text.replace(".ai-workflow/", ".wanwan/").replace("workflow_update.py", "wanwan.py")
    text = text.replace("<!-- ai-workflow -->", ENTRY_MARKER).replace("<!-- /ai-workflow -->", "<!-- /wanwan -->")
    text = re.sub(r"(?m)^## AI 工作流(?=\r?$)", "## wanwan 维护", text)
    for old, new in LEGACY_NAMES.items():
        text = re.sub(r"(?<![A-Za-z0-9_-])" + old + r"(?![A-Za-z0-9_-])", new, text)
    return text


def tree_files(project, root):
    """Never follow directory links, including Windows junctions."""
    path = safe_path(project, root)
    if path.is_dir():
        for child in path.iterdir():
            yield from tree_files(project, root + "/" + child.name)
    elif path.is_file():
        yield root
    else:
        raise ValueError(f"Missing or unsupported file: {root}")


def migrate(project, source, revision, manifest, original, apply):
    changes = []
    obsolete = []
    destinations = set()

    def create(relative, data):
        if relative.casefold() in destinations or safe_path(project, relative).exists():
            raise ValueError(f"Migration target already exists: {relative}")
        destinations.add(relative.casefold())
        changes.append({"path": relative, "before": None, "after": pack(data)})

    def retire(relative, data):
        changes.append({"path": relative, "before": pack(data), "after": None})

    skills = {}
    for old, entry in manifest["skills"].items():
        name = LEGACY_NAMES.get(old, old)
        if name in skills:
            raise ValueError(f"Duplicate skill after migration: {name}")
        if old == name:
            skills[name] = entry
            continue
        root = entry["target"]
        target = root.rsplit("/", 1)[0] + "/" + name
        if safe_path(project, target).exists() and list(tree_files(project, target)):
            raise ValueError(f"Migration target already exists: {target}")
        if set(tree_files(project, root)) != {root + "/" + f for f in entry["files"]}:
            raise ValueError(f"Missing or unregistered files in {root}")
        for path, expected in entry["files"].items():
            relative = root + "/" + path
            data = file_bytes(safe_path(project, relative))
            if digest(data) != expected:
                raise ValueError(f"Preserve local customization before migration: {relative}")
            retire(relative, data)
        files = source_files(source, revision, name)
        if front_matter(files["SKILL.md"].decode("utf-8-sig")).get("name") != name:
            raise ValueError(f"Invalid upstream skill: {name}")
        for path, data in files.items():
            if path.endswith(".py"):
                ast.parse(data, filename=path)
            create(target + "/" + path, data)
        skills[name] = {"target": target, "revision": revision,
                        "files": {path: digest(data) for path, data in files.items()}}
        obsolete.append(root)
    manifest["skills"] = skills
    for check in manifest["checks"]:
        check["cwd"] = renamed(check["cwd"])
        check["argv"] = [renamed(arg) for arg in check["argv"]]
    for layer in manifest.get("layers", []):
        old = layer["path"]
        new = layer["path"] = renamed(old)
        if layer["kind"] == "overlay":
            layer["target"] = LEGACY_NAMES.get(layer["target"], layer["target"])
        for path in tree_files(project, old):
            data = file_bytes(safe_path(project, path))
            retire(path, data)
            if layer["kind"] == "overlay":
                data = renamed(data.decode("utf-8")).encode("utf-8")
            create(new + path[len(old):], data)
    for path in ("AGENTS.md", "CLAUDE.md"):
        data = file_bytes(safe_path(project, path))
        if data:
            updated = renamed(data.decode("utf-8")).encode("utf-8")
            if data != updated:
                changes.append({"path": path, "before": pack(data), "after": pack(updated)})
    validate_manifest(project, manifest)
    if not skills or not manifest["checks"]:
        raise ValueError("Migration requires registered skills and read-only checks")
    retire(OLD_MANIFEST, original)
    create(MANIFEST, json_bytes(manifest))
    print(f"Migration to {revision}. Review project CI, docs and ignore rules separately.")
    for change in changes:
        print("DELETE" if change["after"] is None else "WRITE", change["path"])
    if apply:
        apply_changes(project, changes, manifest["checks"], migration=manifest)
        for root in obsolete:
            prune_empty(safe_path(project, root))
        # Leave unregistered project files untouched.
        for change in changes:
            if change["path"].startswith(".ai-workflow/"):
                parent = safe_path(project, change["path"]).parent
                while parent != project and parent.is_dir() and not any(parent.iterdir()):
                    parent.rmdir()
                    parent = parent.parent
    else:
        print("Preview only. Use --apply with this exact revision.")


def run(args):
    project = args.project.resolve()
    if not project.is_dir():
        raise ValueError("Project directory does not exist")
    if safe_path(project, OLD_JOURNAL).exists():
        raise ValueError("Unfinished legacy transaction. Run the old updater with --rollback first.")
    old = file_bytes(safe_path(project, OLD_MANIFEST))
    if old is not None and not args.rollback and not safe_path(project, JOURNAL).exists():
        if safe_path(project, MANIFEST).exists():
            raise ValueError("Both legacy and current manifests exist; resolve before updating")
        if args.install or args.register or args.remove or args.register_layer or args.unregister_layer or args.doctor:
            raise ValueError("Legacy installation. Preview migration with --source and --revision first.")
    if args.doctor:
        report = doctor(project)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["healthy"] else 1
    if args.rollback:
        rollback(project)
        return
    if safe_path(project, JOURNAL).exists():
        raise ValueError("Unfinished update detected. Run --rollback before another update.")
    if args.remove:
        remove_skills(project, args.remove)
        return
    if args.register_layer or args.unregister_layer:
        manifest_path = safe_path(project, MANIFEST)
        before_manifest = file_bytes(manifest_path)
        if before_manifest is None:
            raise ValueError("No installation manifest; install or register a skill first")
        manifest = json.loads(before_manifest)
        validate_manifest(project, manifest)
        if args.register_layer:
            kind, relative = args.register_layer
            entry = add_layer(project, manifest, kind, relative.replace("\\", "/"))
            print(f"Registered {kind}: {entry['path']}")
        else:
            relative = args.unregister_layer.replace("\\", "/")
            layers = manifest.get("layers", [])
            remaining = [layer for layer in layers if layer["path"] != relative]
            if len(remaining) == len(layers):
                raise ValueError(f"Layer is not registered: {relative}")
            manifest["layers"] = remaining
            print(f"Unregistered layer: {relative}")
        validate_manifest(project, manifest)
        write_file(manifest_path, json_bytes(manifest))
        return
    if args.source is None:
        raise ValueError("Supply --source pointing to the trusted upstream Git checkout")
    source = args.source.resolve()
    revision = git(source, "rev-parse", "--verify", "--end-of-options", args.revision + "^{commit}").decode().strip()
    origin = git(source, "config", "--get", "remote.origin.url").decode().strip()
    if re.search(r"https?://[^/]*@", origin, re.I) or "?" in origin or "#" in origin:
        raise ValueError("Use an upstream remote URL without embedded credentials or query parameters")
    manifest_path = safe_path(project, MANIFEST)
    before_manifest = file_bytes(manifest_path)
    manifest = json.loads(old) if old is not None else json.loads(before_manifest) if before_manifest else {
        "version": 1, "upstream": origin, "skills": {}, "checks": []}
    validate_manifest(project, manifest, legacy=old is not None)
    if upstream_key(manifest["upstream"]) != upstream_key(origin):
        raise ValueError("Source remote does not match the registered upstream")
    if old is not None:
        return migrate(project, source, revision, manifest, old, args.apply)
    if args.install:
        if len(set(args.install)) != len(args.install) or (args.target and len(args.install) != 1):
            raise ValueError("Use distinct skill names; --target requires exactly one skill")
        mapped = [LEGACY_NAMES.get(name, name) for name in args.install]
        if mapped != args.install:
            print("NOTE legacy skill name mapped to " + ", ".join(mapped))
        args.install = mapped
        if len(set(args.install)) != len(args.install):
            raise ValueError("Legacy and current names map to the same skill")
        install(project, source, revision, manifest, before_manifest, args)
        return
    if args.register:
        name = args.register
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or name in manifest["skills"]:
            raise ValueError("Invalid or already registered skill name")
        target = args.target or f".agents/skills/{name}"
        target_path(project, target, name)
        files = source_files(source, revision, name)
        for path, data in files.items():
            if file_bytes(safe_path(project, target + "/" + path)) != data:
                raise ValueError(f"Baseline does not match installed file: {target}/{path}")
        manifest["skills"][name] = {"target": target, "revision": revision,
                                     "files": {path: digest(data) for path, data in files.items()}}
        if args.checks_file:
            manifest["checks"] = json.loads(args.checks_file.read_text(encoding="utf-8-sig"))
        validate_manifest(project, manifest)
        write_file(manifest_path, json_bytes(manifest))
        print(f"Registered {name} at {revision}; installed files unchanged.")
        return
    if args.target or args.checks_file:
        raise ValueError("--target and --checks-file require --register")
    legacy = sorted(name for name in manifest["skills"] if name in LEGACY_NAMES)
    if legacy:
        raise ValueError(
            "Legacy skill names need migration: --install "
            + " ".join(sorted({LEGACY_NAMES[name] for name in legacy}))
            + ", migrate customizations and references, then run --remove " + " ".join(legacy)
        )
    if not manifest["skills"]:
        raise ValueError("No registered skills; register the exact installed baseline first")
    changes = []
    conflicts = []
    for name, entry in manifest["skills"].items():
        files = source_files(source, revision, name)
        paths = set(entry["files"]) | set(files)
        if len({path.casefold() for path in paths}) != len(paths):
            raise ValueError(f"Case-only renames need manual resolution: {name}")
        for path in sorted(paths):
            relative = entry["target"] + "/" + path
            local = file_bytes(safe_path(project, relative))
            base = entry["files"].get(path)
            upstream = files.get(path)
            if digest(local) == base:
                if local != upstream:
                    changes.append({"path": relative, "before": pack(local), "after": pack(upstream)})
                    print(f"{'DELETE' if upstream is None else 'UPDATE' if local is not None else 'ADD'} {relative}")
            elif digest(upstream) == base or local == upstream:
                print(f"KEEP LOCAL {relative}")
            else:
                conflicts.append(relative)
        entry["revision"] = revision
        entry["files"] = {path: digest(data) for path, data in files.items()}
    if conflicts:
        raise ValueError("Conflicts; nothing changed:\n" + "\n".join(conflicts))
    after_manifest = json_bytes(manifest)
    if not changes and after_manifest == before_manifest:
        print("Already up to date.")
        return
    changes.append({"path": MANIFEST, "before": pack(before_manifest), "after": pack(after_manifest)})
    print(f"Target revision: {revision}. Preview includes source version metadata.")
    if args.apply:
        if not manifest.get("checks"):
            raise ValueError("Register read-only validation commands in manifest checks before applying")
        apply_changes(project, changes, manifest["checks"])
    else:
        print("Preview only. Review upstream scripts and checks, then use --apply with this exact revision.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd())
    parser.add_argument("--source", type=Path)
    parser.add_argument("--revision", default="HEAD")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--register", metavar="SKILL")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--rollback", action="store_true")
    mode.add_argument("--install", nargs="+", metavar="SKILL")
    mode.add_argument("--remove", nargs="+", metavar="SKILL",
                      help="Remove registered skills whose files are unmodified")
    mode.add_argument("--register-layer", nargs=2, metavar=("KIND", "PATH"),
                      help="Register an overlay, preset or extension for --doctor checks")
    mode.add_argument("--unregister-layer", metavar="PATH", help="Remove a registered layer entry")
    mode.add_argument("--doctor", action="store_true", help="Inspect installation offline without executing checks")
    parser.add_argument("--tool", choices=("codex", "claude"), default="codex")
    parser.add_argument("--dry-run", action="store_true", help="Preview installation; updates preview by default")
    parser.add_argument("--target")
    parser.add_argument("--checks-file", type=Path)
    args = parser.parse_args()
    try:
        if args.dry_run and not args.install:
            raise ValueError("--dry-run requires --install; updates preview by default")
        return run(args) or 0
    except (ValueError, OSError, KeyError, TypeError, SyntaxError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
