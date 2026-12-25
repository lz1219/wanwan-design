import importlib.util
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "skills/wanwan-init/scripts/wanwan.py"
spec = importlib.util.spec_from_file_location("wanwan", SCRIPT)
updater = importlib.util.module_from_spec(spec)
with patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
    spec.loader.exec_module(updater)


class WorkflowUpdateTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "upstream"
        self.project = self.root / "project"
        self.source.mkdir()
        self.project.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "core.autocrlf", "false")
        self.git("remote", "add", "origin", "https://example.invalid/workflow.git")
        self.upstream = self.source / "skills/example"
        (self.upstream / "assets").mkdir(parents=True)
        (self.upstream / "assets" / "template.md").write_bytes(b"template\n")
        self.installed = self.project / ".agents/skills/example"
        self.installed.mkdir(parents=True)
        for name, data in {"SKILL.md": b"---\nname: example\n---\nv1\n", "old.md": b"old\n",
                           "custom.md": b"base\n", "assets/template.md": b"template\n"}.items():
            source_path = self.upstream / name
            installed_path = self.installed / name
            source_path.parent.mkdir(parents=True, exist_ok=True)
            installed_path.parent.mkdir(parents=True, exist_ok=True)
            source_path.write_bytes(data)
            installed_path.write_bytes(data)
        self.old = self.commit()
        checks = self.root / "checks.json"
        checks.write_text(json.dumps([{"cwd": ".", "argv": ["{python}", "-c", "pass"]}]), encoding="utf-8")
        registered = self.run_update("--register", "example", "--checks-file", str(checks))
        self.assertEqual(registered.returncode, 0, registered.stderr)

    def git(self, *args):
        result = subprocess.run(["git", "-C", str(self.source), *args], capture_output=True, check=True)
        return result.stdout.decode().strip()

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def upgrade(self):
        (self.upstream / "SKILL.md").write_bytes(b"---\nname: example\n---\nv2\n")
        (self.upstream / "new.md").write_bytes(b"new\n")
        (self.upstream / "old.md").unlink()
        return self.commit()

    def run_update(self, *args):
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--project", str(self.project), "--source", str(self.source), *args],
            capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    def snapshot(self):
        return {str(path.relative_to(self.project)): path.read_bytes()
                for path in self.project.rglob("*") if path.is_file()}

    def manifest(self):
        return json.loads((self.project / updater.MANIFEST).read_text(encoding="utf-8"))

    def legacy_project(self):
        old = "wanwan-change"
        self.installed.rename(self.installed.with_name(old))
        manifest = self.manifest()
        entry = manifest["skills"].pop("example")
        entry["target"] = ".agents/skills/" + old
        manifest["skills"][old] = entry
        layer = ".ai-workflow/overlays/wanwan-change.md"
        overlay = self.project / layer
        overlay.parent.mkdir(parents=True)
        overlay.write_bytes(b"---\ntarget: wanwan-change\n---\nTeam rules\n")
        manifest["layers"] = [{"kind": "overlay", "target": old, "path": layer}]
        manifest["checks"][0]["argv"].append(entry["target"])
        (self.project / updater.MANIFEST).unlink()
        (self.project / updater.OLD_MANIFEST).write_bytes(updater.json_bytes(manifest))
        (self.project / "AGENTS.md").write_bytes(b"Team\r\nwanwan-change .ai-workflow.json\r\n")
        new = self.source / "skills/wanwan-design"
        new.mkdir()
        (new / "SKILL.md").write_bytes(b"---\nname: wanwan-design\n---\n")
        self.commit()

    def test_migration_preview_apply_and_repeat(self):
        self.legacy_project()
        before = self.snapshot()
        preview = self.run_update()
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(before, self.snapshot())
        result = self.run_update("--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.project / updater.OLD_MANIFEST).exists())
        self.assertFalse(self.installed.with_name("wanwan-change").exists())
        self.assertEqual((self.project / "AGENTS.md").read_bytes(), b"Team\r\nwanwan-design .wanwan/manifest.json\r\n")
        self.assertEqual(self.manifest()["checks"][0]["argv"][-1], ".agents/skills/wanwan-design")
        self.assertEqual((self.project / ".wanwan/overlays/wanwan-design.md").read_bytes(),
                         b"---\ntarget: wanwan-design\n---\nTeam rules\n")
        after = self.snapshot()
        self.assertIn("Already up to date", self.run_update("--apply").stdout)
        self.assertEqual(after, self.snapshot())

    def test_failed_migration_restores_old_layout(self):
        self.legacy_project()
        old = self.project / updater.OLD_MANIFEST
        old.write_bytes(old.read_bytes().replace(b'"pass"', b'"raise SystemExit(23)"'))
        before = self.snapshot()
        result = self.run_update("--apply")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Restored files", result.stdout)
        self.assertEqual(before, self.snapshot())

    def test_migration_refuses_collision_and_customization(self):
        self.legacy_project()
        for path in (updater.MANIFEST, ".wanwan/overlays/wanwan-design.md",
                     ".agents/skills/wanwan-change/custom.md"):
            target = self.project / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"local")
            before = self.snapshot()
            self.assertNotEqual(self.run_update("--apply").returncode, 0)
            self.assertEqual(before, self.snapshot())
            target.unlink()

    def test_preview_then_update_preserves_customizations_and_project_docs(self):
        local = self.project / ".wanwan/local/.env"
        local.parent.mkdir()
        local.write_bytes(b"TEST_PASSWORD=synthetic-only")
        new = self.upgrade()
        (self.installed / "custom.md").write_bytes(b"project customization\n")
        (self.installed / "local.md").write_bytes(b"local addition\n")
        (self.project / "AGENTS.md").write_bytes(b"project instructions\n")
        before = self.snapshot()
        preview = self.run_update()
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(self.snapshot(), before)
        result = self.run_update("--apply", "--revision", new)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.installed / "old.md").exists())
        self.assertEqual((self.installed / "new.md").read_bytes(), b"new\n")
        self.assertEqual((self.installed / "custom.md").read_bytes(), b"project customization\n")
        self.assertEqual((self.installed / "local.md").read_bytes(), b"local addition\n")
        self.assertEqual((self.project / "AGENTS.md").read_bytes(), b"project instructions\n")
        self.assertEqual(self.manifest()["skills"]["example"]["revision"], new)
        self.assertEqual(local.read_bytes(), b"TEST_PASSWORD=synthetic-only")
        self.assertNotIn("synthetic-only", result.stdout + result.stderr + json.dumps(self.manifest()))
        after = self.snapshot()
        repeat = self.run_update("--apply")
        self.assertEqual(repeat.returncode, 0, repeat.stderr)
        self.assertEqual(self.snapshot(), after)
        # An upstream edit after keeping a customization must still conflict.
        (self.upstream / "custom.md").write_bytes(b"new upstream customization\n")
        self.commit()
        conflict = self.run_update("--apply")
        self.assertEqual(conflict.returncode, 1)
        self.assertEqual(self.snapshot(), after)

    def test_conflict_and_modified_upstream_deletion_leave_everything_unchanged(self):
        self.upgrade()
        for name in ("SKILL.md", "old.md"):
            with self.subTest(name=name):
                path = self.installed / name
                original = path.read_bytes()
                path.write_bytes(b"local edit\n")
                before = self.snapshot()
                result = self.run_update("--apply")
                self.assertEqual(result.returncode, 1)
                self.assertIn("Conflicts", result.stderr)
                self.assertEqual(self.snapshot(), before)
                path.write_bytes(original)

    def test_failed_validation_restores_files_deletions_and_manifest(self):
        self.upgrade()
        manifest = self.manifest()
        manifest["checks"][0]["argv"] = ["{python}", "-c", "raise SystemExit(7)"]
        (self.project / updater.MANIFEST).write_bytes(updater.json_bytes(manifest))
        before = self.snapshot()
        result = self.run_update("--apply")
        self.assertEqual(result.returncode, 1)
        self.assertIn("exit code 7", result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_write_failure_rolls_back_previous_writes(self):
        self.upgrade()
        real_write = updater.write_file

        def fail_new(path, data):
            if path.name == "new.md" and data is not None:
                raise OSError("simulated disk failure")
            return real_write(path, data)

        before = self.snapshot()
        argv = [str(SCRIPT), "--project", str(self.project), "--source", str(self.source), "--apply"]
        with patch.object(sys, "argv", argv), patch.object(updater, "write_file", side_effect=fail_new):
            self.assertEqual(updater.main(), 1)
        self.assertEqual(self.snapshot(), before)

    def test_interrupted_update_can_be_recovered_and_later_edits_are_protected(self):
        local = self.project / ".wanwan/local/environment.md"
        local.parent.mkdir()
        local.write_bytes(b"TEST_ACCOUNT_ALIAS")
        path = self.installed / "SKILL.md"
        before = path.read_bytes()
        after = b"partial update\n"
        journal = {"changes": [{"path": ".agents/skills/example/SKILL.md",
                                "before": updater.pack(before), "after": updater.pack(after)}]}
        (self.project / updater.JOURNAL).write_bytes(updater.json_bytes(journal))
        path.write_bytes(after)
        blocked = self.run_update("--apply")
        self.assertEqual(blocked.returncode, 1)
        path.write_bytes(b"edit after interruption\n")
        guarded = self.run_update("--rollback")
        self.assertEqual(guarded.returncode, 1)
        self.assertEqual(path.read_bytes(), b"edit after interruption\n")
        path.write_bytes(after)
        restored = self.run_update("--rollback")
        self.assertEqual(restored.returncode, 0, restored.stderr)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(local.read_bytes(), b"TEST_ACCOUNT_ALIAS")
        self.assertFalse((self.project / updater.JOURNAL).exists())

    def test_path_escape_and_missing_validation_are_rejected(self):
        self.upgrade()
        original = self.manifest()
        for target in ("../outside", ".agents/skills/example/../other", "docs/design"):
            manifest = json.loads(json.dumps(original))
            manifest["skills"]["example"]["target"] = target
            (self.project / updater.MANIFEST).write_bytes(updater.json_bytes(manifest))
            before = self.snapshot()
            result = self.run_update("--apply")
            self.assertEqual(result.returncode, 1)
            self.assertEqual(self.snapshot(), before)
        original["checks"] = []
        (self.project / updater.MANIFEST).write_bytes(updater.json_bytes(original))
        before = self.snapshot()
        result = self.run_update("--apply")
        self.assertEqual(result.returncode, 1)
        self.assertIn("validation commands", result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_github_https_clone_suffix_preserves_registered_identity(self):
        self.upgrade()
        repo_url = "https://github.com/example/workflow"
        for registered, remote in [(repo_url, repo_url + ".git"), (repo_url + ".git", repo_url)]:
            with self.subTest(registered=registered):
                manifest = self.manifest()
                manifest["upstream"] = registered
                (self.project / updater.MANIFEST).write_bytes(updater.json_bytes(manifest))
                self.git("remote", "set-url", "origin", remote)
                before = self.snapshot()
                preview = self.run_update()
                self.assertEqual(preview.returncode, 0, preview.stderr)
                self.assertEqual(self.snapshot(), before)
        for other in ("https://github.com/another/workflow.git", repo_url + "-fork.git"):
            self.git("remote", "set-url", "origin", other)
            refused = self.run_update("--apply")
            self.assertEqual(refused.returncode, 1)
            self.assertIn("does not match", refused.stderr)
            self.assertEqual(self.snapshot(), before)

    def test_wrong_source_and_local_addition_collision_are_rejected(self):
        self.upgrade()
        self.git("remote", "set-url", "origin", "https://example.invalid/other.git")
        before = self.snapshot()
        result = self.run_update("--apply")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.snapshot(), before)
        self.git("remote", "set-url", "origin", "https://example.invalid/workflow.git")
        (self.installed / "new.md").write_bytes(b"local new file\n")
        before = self.snapshot()
        result = self.run_update("--apply")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Conflicts", result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_multiple_skills_are_updated_or_restored_together(self):
        other_source = self.source / "skills/second"
        other_source.mkdir()
        other_target = self.project / ".claude/skills/second"
        other_target.mkdir(parents=True)
        for directory in (other_source, other_target):
            (directory / "SKILL.md").write_bytes(b"second v1\n")
        self.commit()
        registered = self.run_update("--register", "second", "--target", ".claude/skills/second")
        self.assertEqual(registered.returncode, 0, registered.stderr)
        self.upgrade()
        (other_source / "SKILL.md").write_bytes(b"second v2\n")
        self.commit()
        (other_target / "SKILL.md").write_bytes(b"second customized\n")
        before = self.snapshot()
        conflict = self.run_update("--apply")
        self.assertEqual(conflict.returncode, 1)
        self.assertEqual(self.snapshot(), before)
        (other_target / "SKILL.md").write_bytes(b"second v1\n")
        manifest = self.manifest()
        manifest["checks"][0]["argv"] = ["{python}", "-c", "raise SystemExit(3)"]
        (self.project / updater.MANIFEST).write_bytes(updater.json_bytes(manifest))
        before = self.snapshot()
        failed = self.run_update("--apply")
        self.assertEqual(failed.returncode, 1)
        self.assertEqual(self.snapshot(), before)
        manifest["checks"][0]["argv"] = ["{python}", "-c", "pass"]
        (self.project / updater.MANIFEST).write_bytes(updater.json_bytes(manifest))
        success = self.run_update("--apply")
        self.assertEqual(success.returncode, 0, success.stderr)
        self.assertEqual((other_target / "SKILL.md").read_bytes(), b"second v2\n")
        self.assertEqual((self.installed / "new.md").read_bytes(), b"new\n")

    def test_validation_timeout_restores_the_old_version(self):
        self.upgrade()
        manifest = self.manifest()
        manifest["checks"][0].update(argv=["{python}", "-c", "import time; time.sleep(5)"], timeout=1)
        (self.project / updater.MANIFEST).write_bytes(updater.json_bytes(manifest))
        before = self.snapshot()
        result = self.run_update("--apply")
        self.assertEqual(result.returncode, 1)
        self.assertIn("timed out", result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_directory_collision_is_rejected_before_writes(self):
        self.upgrade()
        (self.installed / "new.md").mkdir()
        (self.installed / "new.md" / "local.txt").write_bytes(b"keep\n")
        before = self.snapshot()
        result = self.run_update("--apply")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.snapshot(), before)

    def test_registration_checks_exact_baseline_without_overwriting_custom_files(self):
        (self.project / updater.MANIFEST).unlink()
        (self.installed / "SKILL.md").write_bytes(b"customized\n")
        before = self.snapshot()
        result = self.run_update("--register", "example")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Baseline does not match", result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_untracked_source_root_files_do_not_affect_git_object_reads(self):
        (self.upstream / "references").mkdir()
        (self.upstream / "references/a.md").write_bytes(b"reference\n")
        revision = self.commit()
        (self.source / "references").write_bytes(b"unrelated untracked file\n")
        result = self.run_update("--apply", "--revision", revision)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.installed / "references/a.md").read_bytes(), b"reference\n")

    def test_executable_source_is_rejected_instead_of_losing_permissions(self):
        (self.upstream / "tool.sh").write_bytes(b"#!/bin/sh\nexit 0\n")
        self.git("add", ".")
        self.git("update-index", "--chmod=+x", "skills/example/tool.sh")
        self.git("commit", "-qm", "executable fixture")
        before = self.snapshot()
        result = self.run_update("--apply")
        self.assertEqual(result.returncode, 1)
        self.assertIn("executable modes", result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_install_preview_and_apply_register_exact_git_bytes_and_keep_project_rules(self):
        (self.project / updater.MANIFEST).unlink()
        for path in self.installed.iterdir():
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        (self.project / "AGENTS.md").write_bytes(b"Existing team rules.\n")
        before = self.snapshot()
        checks = self.root / "checks.json"
        preview = self.run_update("--install", "example", "--checks-file", str(checks), "--dry-run")
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(self.snapshot(), before)
        installed = self.run_update("--install", "example", "--checks-file", str(checks))
        self.assertEqual(installed.returncode, 0, installed.stderr)
        self.assertEqual(self.manifest()["skills"]["example"]["revision"], self.old)
        self.assertTrue((self.project / "AGENTS.md").read_bytes().startswith(b"Existing team rules.\n"))
        self.assertEqual((self.installed / "SKILL.md").read_bytes(), (self.upstream / "SKILL.md").read_bytes())
        after = self.snapshot()
        repeated = self.run_update("--install", "example")
        self.assertEqual(repeated.returncode, 0, repeated.stderr)
        self.assertEqual(self.snapshot(), after)
        inspected = self.run_update("--doctor")
        self.assertEqual(inspected.returncode, 0, inspected.stderr)
        self.assertFalse(json.loads(inspected.stdout)["checks_executed"])

    def test_install_failure_restores_project_instructions_and_missing_manifest(self):
        (self.project / updater.MANIFEST).unlink()
        for path in self.installed.iterdir():
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        (self.project / "AGENTS.md").write_bytes(b"keep these rules\n")
        checks = self.root / "bad-checks.json"
        checks.write_text(json.dumps([{"cwd": ".", "argv": ["{python}", "-c", "raise SystemExit(9)"]}]), encoding="utf-8")
        before = self.snapshot()
        result = self.run_update("--install", "example", "--checks-file", str(checks))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.snapshot(), before)

    def test_install_does_not_adopt_unknown_customized_files(self):
        (self.project / updater.MANIFEST).unlink()
        (self.installed / "SKILL.md").write_bytes(b"keep customization\n")
        before = self.snapshot()
        result = self.run_update("--install", "example", "--checks-file", str(self.root / "checks.json"))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.snapshot(), before)

    def test_overlay_registration_tracks_upstream_sections(self):
        (self.upstream / "SKILL.md").write_text(
            "---\nname: example\n---\n\n## 使用\n\nv2\n", encoding="utf-8"
        )
        revision = self.commit()
        updated = self.run_update("--apply", "--revision", revision)
        self.assertEqual(updated.returncode, 0, updated.stderr)

        overlay = self.project / ".wanwan/overlays/example.md"
        overlay.parent.mkdir(parents=True)
        overlay.write_text(
            "---\ntarget: example\ncovers:\n  - SKILL.md#使用\n---\n\n# 团队覆盖\n",
            encoding="utf-8",
        )
        registered = self.run_update("--register-layer", "overlay", ".wanwan/overlays/example.md")
        self.assertEqual(registered.returncode, 0, registered.stderr)
        self.assertEqual(self.manifest()["layers"][0]["covers"], ["SKILL.md#使用"])
        self.assertEqual(self.run_update("--doctor").returncode, 0)

        (self.upstream / "SKILL.md").write_text(
            "---\nname: example\n---\n\n## 用法\n\nv3\n", encoding="utf-8"
        )
        revision = self.commit()
        updated = self.run_update("--apply", "--revision", revision)
        self.assertEqual(updated.returncode, 0, updated.stderr)
        self.assertIn("# 团队覆盖", overlay.read_text(encoding="utf-8"))
        drifted = self.run_update("--doctor")
        self.assertEqual(drifted.returncode, 1, drifted.stdout)
        self.assertIn("covered section no longer exists", drifted.stdout)

        removed = self.run_update("--unregister-layer", ".wanwan/overlays/example.md")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertEqual(self.run_update("--doctor").returncode, 0)

    def test_preset_and_extension_layers_are_validated(self):
        preset = self.project / ".wanwan/presets/team.json"
        preset.parent.mkdir(parents=True)
        preset.write_text(json.dumps({
            "name": "team", "stack": "python", "runtime": {"python": "3.9"},
            "build": {"commands": {"test": "python -m unittest"}}, "conventions": {},
        }), encoding="utf-8")
        extension = self.project / ".wanwan/extensions/db/SKILL.md"
        extension.parent.mkdir(parents=True)
        extension.write_text("---\nname: db\ndescription: Database helper\n---\n", encoding="utf-8")

        for kind, path in (
            ("preset", ".wanwan/presets/team.json"),
            ("extension", ".wanwan/extensions/db"),
        ):
            result = self.run_update("--register-layer", kind, path)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.run_update("--doctor").returncode, 0)

        preset.write_text("[]", encoding="utf-8")
        broken = self.run_update("--doctor")
        self.assertEqual(broken.returncode, 1, broken.stdout)
        self.assertIn("preset", broken.stdout)

    def test_remove_deletes_untouched_skill_and_keeps_project_docs(self):
        docs = self.project / "AGENTS.md"
        docs.write_bytes(b"team rules\n")
        result = self.run_update("--remove", "example")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.project / ".agents/skills/example").exists())
        self.assertEqual(self.manifest()["skills"], {})
        self.assertEqual(docs.read_bytes(), b"team rules\n")

    def test_remove_refuses_unknown_files_in_skill_directory(self):
        (self.installed / "local.md").write_bytes(b"unregistered local file\n")
        before = self.snapshot()
        result = self.run_update("--remove", "example")
        self.assertEqual(result.returncode, 1)
        self.assertIn("unregistered", result.stderr)
        self.assertEqual(self.snapshot(), before)
    def test_remove_refuses_unknown_directories_in_skill_directory(self):
        (self.installed / "notes").mkdir()
        (self.installed / "notes" / "keep.txt").write_bytes(b"keep me\n")
        before = self.snapshot()
        result = self.run_update("--remove", "example")
        self.assertEqual(result.returncode, 1)
        self.assertIn("unregistered", result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_remove_refuses_local_customization(self):
        (self.installed / "custom.md").write_bytes(b"team edit\n")
        before = self.snapshot()
        result = self.run_update("--remove", "example")
        self.assertEqual(result.returncode, 1)
        self.assertIn("local changes", result.stderr)
        self.assertEqual(self.snapshot(), before)

    def design_fixture(self):
        skill = self.source / "skills/wanwan-design"
        skill.mkdir()
        (skill / "SKILL.md").write_bytes(b"---\nname: wanwan-design\n---\n")
        guide = self.source / "wanwan-design/AGENTS.md"
        guide.parent.mkdir()
        guide.write_bytes(b"## wanwan-design\n\nReview the failure path.\n")
        revision = self.commit()
        guide.write_bytes(b"uncommitted instructions")
        return revision

    def test_install_adds_pinned_design_guide_once(self):
        revision = self.design_fixture()
        entry = self.project / "AGENTS.md"
        entry.write_bytes(b"# Team rules")
        args = ("--revision", revision, "--install", "wanwan-design")
        before = self.snapshot()
        preview = self.run_update(*args, "--dry-run")
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(self.snapshot(), before)
        result = self.run_update(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(entry.read_bytes().startswith(b"# Team rules\n\n## wanwan-design\n\nReview the failure path.\n"))
        after = self.snapshot()
        self.assertEqual(self.run_update(*args).returncode, 0)
        self.assertEqual(self.snapshot(), after)

    def test_install_keeps_team_design_section(self):
        revision = self.design_fixture()
        entry = self.project / "AGENTS.md"
        original = b"# Team\r\n## wanwan-design\r\nLocal guidance.\r\n"
        entry.write_bytes(original)
        result = self.run_update("--revision", revision, "--install", "wanwan-design")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(entry.read_bytes().startswith(original))
        self.assertEqual(entry.read_bytes().count(b"## wanwan-design"), 1)
        self.assertNotIn(b"Review the failure path", entry.read_bytes())
        self.assertIn(updater.ENTRY_MARKER.encode(), entry.read_bytes())

    def test_install_maps_legacy_name_to_current_skill(self):
        legacy = self.source / "skills/wanwan-init"
        legacy.mkdir()
        (legacy / "SKILL.md").write_text("---\nname: wanwan-init\n---\nv1\n", encoding="utf-8")
        self.commit()
        result = self.run_update("--install", "project-onboard")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.project / ".agents/skills/wanwan-init/SKILL.md").is_file())
        self.assertIn("wanwan-init", self.manifest()["skills"])
        self.assertNotIn("project-onboard", self.manifest()["skills"])

    def test_relay_aliases_install_wanwan_skills_and_reject_duplicates(self):
        for name in ("wanwan-init", "wanwan-design"):
            folder = self.source / "skills" / name
            folder.mkdir()
            (folder / "SKILL.md").write_text(f"---\nname: {name}\n---\nv1\n", encoding="utf-8")
        self.commit()
        before = self.snapshot()
        duplicate = self.run_update("--install", "relay-change", "wanwan-design")
        self.assertIn("map to the same skill", duplicate.stderr)
        self.assertEqual(before, self.snapshot())
        result = self.run_update("--install", "relay-onboard", "relay-change")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(set(self.manifest()["skills"]), {"example", "wanwan-init", "wanwan-design"})

    def test_update_refuses_legacy_manifest_until_migrated(self):
        moved = self.project / ".agents/skills/project-onboard"
        self.installed.rename(moved)
        manifest = self.manifest()
        entry = manifest["skills"].pop("example")
        entry["target"] = ".agents/skills/project-onboard"
        manifest["skills"]["project-onboard"] = entry
        (self.project / updater.MANIFEST).write_bytes(updater.json_bytes(manifest))
        before = self.snapshot()
        result = self.run_update("--apply")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Legacy skill names", result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_doctor_distinguishes_customizations_missing_files_and_interruption(self):
        (self.installed / "custom.md").write_bytes(b"customized\n")
        before = self.snapshot()
        inspected = self.run_update("--doctor")
        self.assertEqual(inspected.returncode, 0)
        report = json.loads(inspected.stdout)
        self.assertEqual(report["skills"]["example"]["modified"], ["custom.md"])
        self.assertEqual(self.snapshot(), before)
        (self.installed / "old.md").unlink()
        (self.project / updater.JOURNAL).write_bytes(b"{}")
        before = self.snapshot()
        inspected = self.run_update("--doctor")
        self.assertEqual(inspected.returncode, 1)
        report = json.loads(inspected.stdout)
        self.assertEqual(report["skills"]["example"]["missing"], ["old.md"])
        self.assertTrue(any("Unfinished" in error for error in report["errors"]))
        self.assertEqual(self.snapshot(), before)

    def test_claude_install_creates_discoverable_entry_without_overwriting_rules(self):
        (self.project / updater.MANIFEST).unlink()
        (self.project / "CLAUDE.md").write_bytes(b"Existing Claude rules.\n")
        result = self.run_update("--install", "example", "--tool", "claude", "--checks-file", str(self.root / "checks.json"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.manifest()["skills"]["example"]["target"], ".claude/skills/example")
        self.assertTrue((self.project / "CLAUDE.md").read_bytes().startswith(b"Existing Claude rules.\n"))
        self.assertIn(b"@AGENTS.md", (self.project / "CLAUDE.md").read_bytes())

    def test_doctor_resolves_relative_commands_in_the_check_working_directory(self):
        module = self.project / "module"
        module.mkdir()
        command = module / ("check.cmd" if os.name == "nt" else "check.sh")
        command.write_text("@exit /b 0\n" if os.name == "nt" else "#!/bin/sh\nexit 0\n", encoding="utf-8")
        command.chmod(0o755)
        manifest = self.manifest()
        manifest["checks"] = [{"cwd": "module", "argv": ["./" + command.name]}]
        (self.project / updater.MANIFEST).write_bytes(updater.json_bytes(manifest))
        inspected = self.run_update("--doctor")
        self.assertEqual(inspected.returncode, 0, inspected.stderr + inspected.stdout)
        updater.run_checks(self.project, manifest["checks"])


if __name__ == "__main__":
    unittest.main()
