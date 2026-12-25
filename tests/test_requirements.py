from pathlib import Path
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "skills/wanwan-design/scripts/requirements.py"


class RequirementsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.project = Path(temporary.name)
        self.design_root = self.project / "docs/design"
        self.board = self.design_root / "README.md"

    def run_board(self, project, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--project", str(project), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )

    def ok(self, *args):
        result = self.run_board(self.project, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_retry_investigation_updates_task_without_changing_design(self):
        self.ok("--create", "预约重试")
        folder = self.design_root / "REQ-000000-预约重试"
        design = folder / "design.md"
        tasks = folder / "tasks.md"
        spec = design.read_text("utf8")
        self.assertNotIn("待确认与决策", spec)
        self.assertNotIn("引用测试或联调证据", spec)
        self.assertIn("](tasks.md)", spec)
        spec = spec.replace("填写核心场景", "预约超时后重试").replace("填写可验证结果", "不得重复占位")
        design.write_text(spec, encoding="utf8")
        original = design.read_bytes()
        pending = "进行中 | AC000000-1 | 模拟重试占位两次 | 【缺陷】待确认原预约识别方式 |"
        row = tasks.read_text("utf8").replace("待办 | AC000000-1 | — | — |", pending)
        tasks.write_text(row, encoding="utf8")
        self.assertIn("原预约识别方式", self.ok("--triage", "T000000-1"))
        self.ok("--write")
        self.assertIn("原预约识别方式", self.board.read_text("utf8"))
        done = "完成 | AC000000-1 | 重试仅占位一次 | test_retry 通过 |"
        tasks.write_text(row.replace(pending, done), encoding="utf8")
        self.ok("--review", "REQ-000000")
        self.ok("--write")
        self.ok("--check")
        self.assertNotIn("原预约识别方式", self.board.read_text("utf8"))
        self.assertEqual(design.read_bytes(), original)

    def test_phase_after_receipt_and_ambiguous_history(self):
        self.add_design("样本", rows="\n".join([
            "| T1 | 对账 | 进行中 | AC-1 | 预发通过 | QA-72；【待业务验收】等生产样本 |",
            "| T2 | 归因 | 进行中 | — | — | 原【缺陷】现【开发中】状态待查 |",
            "| T3 | 旧版 | 完成 | — | 修复 | 旧【缺陷】QA-83 已验收 |",
        ]))
        self.assertIn("T1", self.ok("--phase", "待业务验收"))
        self.assertNotIn("T1", self.ok("--phase", "未分类"))
        self.assertIn("阶段", self.ok("--triage"))
        self.assertIn("T2", self.ok("--phase", "未分类"))
        self.ok("--write")
        self.ok("--check")
        self.assertIn("QA-72", self.board.read_text("utf8"))

    def test_task_body_search_and_scoped_handoff(self):
        self.ok("--create", "共享")
        path = self.design_root / "REQ-000000-共享/tasks.md"
        text = path.read_text("utf8").replace(
            "待办 | AC000000-1 | — | — |",
            "进行中 | AC000000-1 | — | 【缺陷】复现 |\n"
            "| T000000-10 | 其他 | 进行中 | — | — | — |",
        )
        text += ("\n## 证据\n### T000000-1 · 重试\n#### 现场\n回执 E-9 仍显示旧值\n"
                 "### T000000-10 · 跨仓\n只属于另一个任务\n"
                 "## 未决问题\n- 允许转发还是仅限本人？\n- 周五确认转分享\n```\n示例不计\n```\n")
        path.write_text(text, encoding="utf8")
        focused = self.ok("--triage", "T000000-1")
        self.assertIn("回执 E-9", focused)
        self.assertNotIn("只属于另一个任务", focused)
        self.assertIn("周五确认转分享", focused)
        self.assertIn("周五确认转分享", self.ok("--next"))
        self.assertIn("未关联", self.ok("--next"))
        self.assertIn("未关联", self.ok("--next", "REQ-000000"))
        self.assertIn("tasks.md:", self.ok("--search", "E-9"))
        self.assertIn("周五确认转分享", self.ok("--search", "转分享"))
        self.assertIn("未命中", self.ok("--search", "示例不计"))
        self.assertEqual(path.read_text("utf8"), text)

    def test_numbered_creation_serializes_and_never_recycles(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda n: self.ok("--create", str(n)), range(4)))
        folders = sorted(self.design_root.glob("REQ-*"))
        self.assertEqual([x.name[:10] for x in folders], [f"REQ-{i:06d}" for i in range(4)])
        shutil.rmtree(folders[-1])
        self.ok("--create", "补充")
        self.assertIn("T000004-1", self.ok("--open", "REQ-000004"))
        self.assertIn("AC000004-1", self.ok("--search", "T000004-1"))
        self.assertIn("未命中", self.ok("--search", "T000004-10"))
        self.assertFalse((self.design_root / ".numbering.lock").exists())

    def test_split_by_id_survives_directory_title_change(self):
        self.ok("--create", "源")
        self.ok("--create", "子", "--split-from", "REQ-000000")
        (self.design_root / "REQ-000000-源").rename(self.design_root / "REQ-000000-新名")
        self.ok("--write")
        self.ok("--check")
        self.assertIn("REQ-000001-子", self.ok("--impact", "REQ-000000"))
        self.assertIn("REQ-000000 源", self.board.read_text("utf8"))
        self.assertNotEqual(self.run_board(self.project, "--create", "子", "--split-from", "未知").returncode, 0)

    def test_numbered_merge_restore_and_archive_do_not_allocate(self):
        self.ok("--create", "甲")
        self.ok("--create", "乙")
        folder = self.design_root / "REQ-000000-甲"
        tasks = folder / "tasks.md"
        tasks.write_text(tasks.read_text("utf8").replace("待办 |", "完成 |").replace(
            "| — | — |", "| 发布 | S-17 |"), encoding="utf8")
        original = tasks.read_bytes()
        self.ok("--merge-preview", "REQ-000000", "REQ-000001")
        self.ok("--archive", "REQ-000000", "--merged-into", "REQ-000001")
        self.assertIn('merged_into: "REQ-000001"', (folder / "design.md").read_text("utf8"))
        self.ok("--restore", "REQ-000000")
        self.ok("--archive", "REQ-000000")
        self.assertEqual(tasks.read_bytes(), original)
        self.ok("--create", "丙")
        self.assertIn("T000002-1", self.ok("--open", "REQ-000002"))

    def test_conflicting_branches_or_counter_fail_closed(self):
        self.ok("--create", "甲")
        clone = self.design_root / "REQ-000000-乙"
        shutil.copytree(self.design_root / "REQ-000000-甲", clone)
        self.assertIn("重复需求编号", self.run_board(self.project, "--write").stderr)
        shutil.rmtree(clone)
        counter = self.design_root / "sequence.json"
        for value in (0, True, -1, "3"):
            counter.write_text(json.dumps({"next_requirement": value}), encoding="utf8")
            self.assertNotEqual(self.run_board(self.project, "--create", "乙").returncode, 0)
        counter.write_text('{"next_requirement":1000000}', encoding="utf8")
        self.ok("--create", "超过六位")
        self.assertIn("T1000000-1", self.ok("--open", "REQ-1000000"))

    def test_number_owner_and_missing_coverage(self):
        self.ok("--create", "甲")
        folder = self.design_root / "REQ-000000-甲"
        task = folder / "tasks.md"
        text = task.read_text("utf8")
        for invalid in ("T1", "T000001-1", "T000000-0"):
            task.write_text(text.replace("T000000-1", invalid), encoding="utf8")
            self.assertNotEqual(self.run_board(self.project, "--write").returncode, 0)
        task.write_text(text.replace("AC000000-1", "—"), encoding="utf8")
        result = self.run_board(self.project, "--review", "REQ-000000")
        self.assertIn("AC000000-1 缺少", result.stderr)
        design = folder / "design.md"
        text = design.read_text("utf8")
        for invalid in ("AC000001-1", "AC-1", "AC00000-1"):
            design.write_text(text.replace("AC000000-1", invalid), encoding="utf8")
            self.assertNotEqual(self.run_board(self.project, "--write").returncode, 0)

    def test_in_place_id_migration_is_idempotent_and_preserves_evidence(self):
        name = "Req-20260201-签认"
        self.ok("--new", name)
        design = self.design_root / name / "design.md"
        task = design.with_name("tasks.md")
        extra = b"\r\n~~~md\r\n| AC-1 | sample |\r\n~~~\r\n"
        design.write_bytes(b"\xef\xbb\xbf" + design.read_bytes() + extra)
        task.write_bytes(task.read_bytes().replace(
            "| — | — |".encode(), b"| T1 | S-17 AC-1 |") + b"\n## T1 History\n## T9 Missing\n")
        old = design.read_bytes(), task.read_bytes()
        self.assertIn("REQ-000000", self.ok("--migrate-ids"))
        self.assertEqual(old, (design.read_bytes(), task.read_bytes()))
        self.assertFalse((self.design_root / "sequence.json").exists())
        self.ok("--migrate-ids", "--apply")
        notes = self.run_board(self.project, "--write").stderr
        self.assertNotIn("T1 未列入", notes)
        self.assertIn("T9 未列入", notes)
        self.assertIn(b"## T1 History", task.read_bytes())
        self.assertTrue(design.read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertTrue(design.read_bytes().endswith(extra))
        self.assertIn(b"| T1 | S-17 AC-1 |", task.read_bytes())
        self.assertIn("T000000-1", self.ok("--open", name))
        self.assertIn("无需迁移", self.ok("--migrate-ids", "--apply"))
        self.ok("--create", "新")
        self.ok("--open", "REQ-000001")

    def test_batch_migration_failure_rolls_back_records_without_recycling(self):
        for name in ("甲", "乙"):
            self.ok("--new", "Req-20260201-" + name)
        before = {f: f.read_bytes() for f in self.design_root.glob("*/*.md")}
        script = """
import sys
from pathlib import Path
import lifecycle as req
original = req.replace_file
def fail(path, old, new):
    if path.name == 'tasks.md' and path.parent.name.endswith('乙'):
        raise OSError('simulated interruption')
    original(path, old, new)
req.replace_file = fail
with req.ids.locked(Path(sys.argv[1])):
    req.migrate(Path(sys.argv[1]), True)
"""
        result = subprocess.run([sys.executable, "-X", "utf8", "-B", "-c", script, str(self.design_root)],
                                cwd=SCRIPT.parent, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"simulated interruption", result.stderr)
        self.assertEqual(before, {f: f.read_bytes() for f in self.design_root.glob("*/*.md")})
        self.ok("--migrate-ids", "--apply")
        self.assertIn("T000002-1", self.ok("--open", "REQ-000002"))

    def test_review_migrated_git_baseline_does_not_invent_business_changes(self):
        self.ok("--new", "Req-20260201-订单")
        for args in (("init",), ("add", "docs"), ("-c", "user.email=a@example.org", "-c", "user.name=test",
                                                 "commit", "-m", "seed")):
            subprocess.run(["git", *args], cwd=self.project, capture_output=True, check=True)
        self.ok("--migrate-ids", "--apply")
        self.assertIn("无变化", self.ok("--review", "REQ-000000", "--base", "HEAD"))
        path = self.design_root / "Req-20260201-订单/design.md"
        path.write_text(path.read_text("utf8").replace("填写核心场景", "用户付款"), encoding="utf8")
        result = self.ok("--review", "REQ-000000", "--base", "HEAD")
        self.assertIn("AC000000-1", result)
        self.assertIn("用户付款", result)

    def test_new_creates_pair_without_enabling_board(self):
        name = "Req-20261224-预约退信"
        result = self.run_board(self.project, "--new", name)
        self.assertEqual(result.returncode, 0, result.stderr)
        folder = self.design_root / name
        self.assertEqual({p.name for p in folder.iterdir()}, {"design.md", "tasks.md"})
        self.assertIn('# 预约退信', (folder / "design.md").read_text("utf-8"))
        self.assertIn("| T1 |", (folder / "tasks.md").read_text("utf-8"))
        self.assertFalse(self.board.exists())
        review = self.run_board(self.project, "--review", name)
        self.assertEqual(review.returncode, 0, review.stderr)
        self.assertFalse(review.stderr)

    def test_new_preserves_existing_design_and_rejects_invalid_paths(self):
        folder = self.design_root / "Req-20261224-旧版"
        folder.mkdir(parents=True)
        original = folder / "design.md"
        original.write_bytes(b"approved")
        for name in (folder.name, "Req-20261224-../other", "Req-20260230-日期", "Req-20261224-"):
            self.assertNotEqual(self.run_board(self.project, "--new", name).returncode, 0)
        self.assertEqual(original.read_bytes(), b"approved")
        self.assertEqual(list(folder.iterdir()), [original])

    def test_write_rejects_missing_project_without_creating_it(self):
        missing = self.project / "missing"
        result = self.run_board(missing, "--write")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("项目目录不存在", result.stderr)
        self.assertFalse(missing.exists())

    def test_review_reports_uncovered_and_cancelled_criteria_without_changing_board(self):
        requirement = self.design_root / "Req-20261113-数据导出"
        requirement.mkdir(parents=True)
        design_template = SCRIPT.parent.parent / "assets/design.md"
        design = design_template.read_text(encoding="utf-8")
        (requirement / "design.md").write_text(
            design.replace(
                "| AC-1 | 填写核心场景 | 填写可验证结果 |",
                "| AC-1 | 正常导出 | 下载文件 |\n"
                "| AC-2 | 跨部门 | HTTP 403 |\n"
                "| AC-3 | 正式数据 | 记录对账差异 |\n"
                "| AC-4 | 空结果 | CSV 仅有表头 |\n"
                "| AC-5 | 无权访问 | HTTP 403 |\n"
                "| AC-6 | 重复请求 | 响应一致 |",
            ) + (
                "\n## 3. 实施、验证与发布\n"
                "| 验收项 | 验证安排 | 证据链接 |\n"
                "|---|---|---|\n"
                "| AC-3 | 收到脱敏台账后按部门对账（已确认延期） | — |\n"
                "| AC-4 | 手工导出空结果，核对文件只含表头 | — |\n"
                "| AC-5 | 测试、命令或手工步骤 | 实现后填写 |\n"
                "| AC-6 | — | 上次发布的重试回归测试，契约一致 |\n\n"
                "```markdown\n"
                "| 验收项 | 验证方式 |\n"
                "|---|---|\n"
                "| AC-5 | 这里只是示例 |\n"
                "```\n"
            ),
            encoding="utf-8",
        )
        tasks_template = SCRIPT.parent.parent / "assets/tasks.md"
        (requirement / "tasks.md").write_text(
            tasks_template.read_text(encoding="utf-8").replace(
                "| T1 | 填写要交付的结果 | 待办 | AC-1 | — | — |",
                "| T1 | 正常导出下载文件 | 待办 | AC-1 | — | — |\n"
                "| T2 | 跨部门请求返回 403 | 取消 | AC-2 | — | — |",
            ),
            encoding="utf-8",
        )
        generated = self.run_board(self.project, "--write")
        self.assertEqual(generated.returncode, 0, generated.stderr)
        before = self.board.read_bytes()

        reviewed = self.run_board(self.project, "--review", requirement.name)
        self.assertEqual(reviewed.returncode, 0, reviewed.stderr)
        self.assertIn("AC-2 缺少关联任务或验证安排", reviewed.stderr)
        self.assertIn("AC-5 缺少关联任务或验证安排", reviewed.stderr)
        for criterion in ("AC-1", "AC-3", "AC-4", "AC-6"):
            self.assertNotIn(criterion, reviewed.stderr)
        self.assertEqual(self.board.read_bytes(), before)
        checked = self.run_board(self.project, "--check")
        self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_blocker_appears_after_refresh(self):
        requirement = self.design_root / "Req-20261113-数据导出"
        requirement.mkdir(parents=True)
        (requirement / "design.md").write_text(
            '---\ntitle: "数据导出"\n---\n\n## 需求与验收\n| AC-1 | 导出 | 下载文件 |\n',
            encoding="utf-8",
        )
        tasks = requirement / "tasks.md"
        template = SCRIPT.parent.parent / "assets/tasks.md"
        tasks.write_text(template.read_text(encoding="utf-8"), encoding="utf-8")
        initial = self.run_board(self.project, "--write")
        self.assertEqual(initial.returncode, 0, initial.stderr)
        self.assertNotIn("## 阻塞任务", self.board.read_text(encoding="utf-8"))

        task_text = tasks.read_text(encoding="utf-8")
        blocked = "| T1 | 正式数据验收 | 阻塞 | AC-1 | 隔离测试通过 | 等待上游样例后对账 |"
        tasks.write_text(
            task_text.replace("| T1 | 填写要交付的结果 | 待办 | AC-1 | — | — |", blocked),
            encoding="utf-8",
        )
        stale = self.run_board(self.project, "--check")
        self.assertEqual(stale.returncode, 1, stale.stderr)
        self.assertIn("看板需重新生成", stale.stderr)
        refreshed = self.run_board(self.project, "--write")
        self.assertEqual(refreshed.returncode, 0, refreshed.stderr)
        checked = self.run_board(self.project, "--check")
        self.assertEqual(checked.returncode, 0, checked.stderr)
        content = self.board.read_text(encoding="utf-8")
        self.assertIn("## 阻塞任务", content)
        self.assertIn("[数据导出 / T1]", content)
        self.assertIn("等待上游样例后对账", content)

        tasks.write_text(
            tasks.read_text(encoding="utf-8").replace("等待上游样例后对账", "—"),
            encoding="utf-8",
        )
        invalid = self.run_board(self.project, "--write")
        self.assertEqual(invalid.returncode, 1, invalid.stderr)
        self.assertIn("阻塞时须记录", invalid.stderr)
        self.assertEqual(self.board.read_text(encoding="utf-8"), content)

    def create_requirement(self, extra=""):
        requirement = self.design_root / "Req-example"
        requirement.mkdir(parents=True)
        (requirement / "design.md").write_text(
            '---\ntitle: "Example"\n---\n## 1. 需求与验收\n'
            '| AC-1 | input | output |\n' + extra, encoding="utf-8")
        (requirement / "tasks.md").write_text(
            (SCRIPT.parent.parent / "assets/tasks.md").read_text(encoding="utf-8"), encoding="utf-8")
        return requirement

    def test_search_finds_criterion_and_only_its_local_open_tasks_before_history(self):
        folder = self.create_requirement("| AC-2 | 预约退信 | 批准仍保留 |\n")
        tasks = folder / "tasks.md"
        tasks.write_text(tasks.read_text(encoding="utf-8").replace(
            "| T1 | 填写要交付的结果 | 待办 | AC-1 | — | — |",
            "| T1 | 名单导入 | 待办 | AC-1 | — | — |\n"
            "| T2 | 投递异常 | 进行中 | AC-2 | 模拟通过 | 需复核真实回执 |"), encoding="utf-8")
        for i in range(12):
            other = self.design_root / f"Req-{i:02}"
            other.mkdir()
            (other / "design.md").write_text((folder / "design.md").read_text(
                encoding="utf-8").replace("预约退信", "历史"), encoding="utf-8")
            (other / "tasks.md").write_text(tasks.read_text(encoding="utf-8").replace(
                "投递异常 | 进行中", "预约退信 | 完成"), encoding="utf-8")
        before = tasks.read_bytes()
        result = self.run_board(self.project, "--search", "预约退信")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(result.stdout.index("Req-example"), result.stdout.index("Req-00"))
        for text in ("design.md:6", "AC-2", "批准仍保留", "tasks.md:", "T2",
                     "进行中", "需复核真实回执", "完成", "13", "仅显示"):
            self.assertIn(text, result.stdout)
        self.assertNotIn("名单导入", result.stdout)
        self.assertNotIn("Req-11", result.stdout)
        self.assertFalse(self.board.exists())
        self.assertEqual(before, tasks.read_bytes())

        # Historical criteria can match verbatim too. Do not let them hide live work.
        for path in self.design_root.glob("Req-0*/design.md"):
            path.write_text((folder / "design.md").read_text(encoding="utf-8"), encoding="utf-8")
        rerun = self.run_board(self.project, "--search", "预约退信")
        self.assertIn("Req-example", rerun.stdout.splitlines()[1])

    def test_search_exposes_scoped_defect_without_claiming_a_direct_match(self):
        for i in range(10):
            self.add_design(f"旧{i}", rows="| T1 | 补发 | 完成 | AC-1 | 已核对 | 旧签批 |")
        self.add_design("营销", rows="| T1 | 补发 | 完成 | AC-1 | 初验 | V1 |\n"
                        "| T2 | 更新授权 | 进行中 | — | — | 【缺陷】回放 |")
        self.add_design("无关", rows="| T3 | 对账 | 进行中 | — | — | 【缺陷】回放 |")
        result = self.ok("--search", "补发")
        self.assertIn("营销", result.splitlines()[1])
        self.assertIn("同需求未直接命中的缺陷", result)
        self.assertIn("T2", result)
        self.assertNotIn("无关", result)
        self.assertNotIn("同需求未直接命中的缺陷", self.ok("--search", "T1"))

    def test_search_literal_text_ids_and_examples(self):
        folder = self.create_requirement("| AC-10 | 其他场景 | 其他结果 |\n"
                                         "## 决策\nAPI.V2 保留\n```\n虚构命中\n```\n")
        tasks = folder / "tasks.md"
        tasks.write_text(tasks.read_text(encoding="utf-8").replace(
            "| T1 |", "| T10 |"), encoding="utf-8")
        for term in ("api.v2", "Req-example", "EXAMPLE", "ac-10", "t10"):
            with self.subTest(term=term):
                result = self.run_board(self.project, "--search", term)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("Req-example", result.stdout)
        for term in ("api.v.", "虚构命中", "T1", "AC-100"):
            self.assertIn("未命中", self.run_board(self.project, "--search", term).stdout)
        self.assertNotEqual(self.run_board(self.project, "--search", "  ").returncode, 0)

    def test_search_reports_partial_results_for_invalid_requirement(self):
        self.create_requirement()
        broken = self.design_root / "Req-bad"
        broken.mkdir()
        (broken / "design.md").write_text("无元数据", encoding="utf-8")
        result = self.run_board(self.project, "--search", "example")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Req-example", result.stdout)
        self.assertIn("Req-bad", result.stderr)
        self.assertIn("不完整", result.stderr)

    def add_design(self, name, metadata="", rows=None):
        folder = self.design_root / name
        folder.mkdir(parents=True)
        (folder / "design.md").write_text(
            f'---\ntitle: "{name}"\n{metadata}---\n## 需求与验收\n| AC-1 | 输入 | 预期 |\n',
            encoding="utf-8")
        if rows is not None:
            (folder / "tasks.md").write_text(
                "| 编号 | 计划任务 | 状态 | 验收项 | 实际完成内容 | 证据或交接 |\n"
                "|---|---|---|---|---|---|\n" + rows, encoding="utf-8")

    def test_merge_preview_reports_collisions_references_and_preserves_files(self):
        self.add_design("old", rows="| T1 | 发件 | 完成 | AC-1 | 已送 | 签批 |")
        self.add_design("new", rows="| T1 | 退订 | 进行中 | AC-1 | — | 【待业务验收】核实 |")
        self.add_design("consumer", 'depends_on: ["old"]\n')
        note = self.project / "docs/签批.md"
        note.write_text("[旧单](design/old/tasks.md#t1)", encoding="utf8")
        before = {p:p.read_bytes() for p in self.project.rglob("*.md")}
        result = self.run_board(self.project, "--merge-preview", "old", "new")
        self.assertEqual(result.returncode, 0, result.stderr)
        for token in ("old/AC-1 ↔ new/AC-1", "old/T1 ↔ new/T1", "consumer", "签批.md:1", "待业务验收"):
            self.assertIn(token, result.stdout)
        self.assertEqual(before, {p:p.read_bytes() for p in self.project.rglob("*.md")})
        for target in ("old", "missing"):
            self.assertNotEqual(self.run_board(self.project, "--merge-preview", "old", target).returncode, 0)

    def test_archive_is_reversible_and_history_is_searchable(self):
        self.add_design("old", rows="| T1 | 退订 | 完成 | AC-1 | 已送 | 签批 |")
        self.add_design("new", rows="| T1 | 实测 | 阻塞 | AC-1 | — | 缺凭据 |")
        path = self.design_root / "old/design.md"
        data = b"\xef\xbb\xbf" + path.read_text("utf8").encode().replace(b"\n", b"\r\n")
        path.write_bytes(data)
        self.assertIn("候选", self.run_board(self.project, "--archive-preview", "old").stdout)
        self.assertEqual(path.read_bytes(), data)
        r = self.run_board(self.project, "--archive", "old", "--merged-into", "new")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.board.exists())
        self.assertEqual(self.run_board(self.project, "--write").returncode, 0)
        text = self.board.read_text("utf8")
        self.assertIn("已归档 1", text)
        self.assertIn("缺凭据", text)
        self.assertNotIn("已送", text)
        self.assertEqual(self.run_board(self.project, "--check").returncode, 0)
        for query in (("--search", "退订"), ("--next", "old"), ("--open", "old")):
            result = self.run_board(self.project, *query)
            self.assertIn("已归档", result.stdout)
            self.assertIn("new", result.stdout)
        self.assertEqual(self.run_board(self.project, "--restore", "old").returncode, 0)
        self.assertEqual(path.read_bytes(), data)

    def test_audit_and_archive_refuse_incomplete_records(self):
        self.add_design("missing")
        self.add_design("empty", rows="")
        self.add_design("handoff", rows="| T1 | a | 完成 | AC-1 | x | 【交接】待签字 |")
        self.add_design("todo", rows="| T1 | a | 待办 | AC-1 | — | 【后置】排期 |")
        self.add_design("cancel", rows="| T1 | a | 取消 | AC-1 | — | — |")
        self.add_design("done", rows="| T1 | a | 完成 | AC-1 | ok | v1 |")
        report = self.run_board(self.project, "--audit")
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertIn("候选", report.stdout)
        self.assertIn("交接", report.stdout)
        for key in ("missing", "empty", "handoff", "todo", "cancel"):
            path = self.design_root / key / "design.md"
            before = path.read_bytes()
            result = self.run_board(self.project, "--archive", key)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(path.read_bytes(), before)
        self.assertFalse(self.board.exists())

    def test_invalid_archive_marker_cannot_hide_pending_work(self):
        self.add_design("blocked", "archived: true\n", "| T1 | a | 阻塞 | AC-1 | — | 依赖 |")
        self.assertIn("阻塞", self.run_board(self.project, "--write").stderr)
        self.assertFalse(self.board.exists())
        self.assertEqual(self.run_board(self.project, "--restore", "blocked").returncode, 0)
        self.assertIn("依赖", self.run_board(self.project, "--next").stdout)

    def test_merge_target_must_stay_live_and_must_not_depend_on_source(self):
        row = "| T1 | a | 完成 | AC-1 | ok | v1 |"
        self.add_design("old", rows=row)
        self.add_design("new", rows=row)
        self.add_design("child", 'depends_on: ["old"]\n', row)
        for target in ("old", "child", "missing"):
            self.assertNotEqual(self.run_board(self.project, "--archive", "old", "--merged-into", target).returncode, 0)
        self.assertEqual(self.run_board(self.project, "--archive", "old", "--merged-into", "new").returncode, 0)
        self.assertNotEqual(self.run_board(self.project, "--archive", "new").returncode, 0)
        self.assertIn("已归档", self.run_board(self.project, "--audit").stdout)

    def test_archive_board_preserves_handoff_and_rechecks_old_evidence(self):
        self.add_design("pending", rows="| T1 | a | 完成 | AC-1 | ok | 【交接】待正式验收 |")
        self.add_design("old", rows="| T1 | old | 完成 | AC-1 | 旧交付 | v1 |")
        self.board.write_bytes(b"# Team\n<!-- wanwan:board -->\n<!-- /wanwan:board -->\nTail\n")
        self.assertEqual(self.run_board(self.project, "--archive", "old").returncode, 0)
        self.assertEqual(self.run_board(self.project, "--write").returncode, 0)
        before = self.board.read_bytes()
        self.assertTrue(before.startswith(b"# Team\n"))
        self.assertTrue(before.endswith(b"Tail\n"))
        self.assertIn("待正式验收", before.decode())
        self.assertIn("待正式验收", self.run_board(self.project, "--next").stdout)
        archived = self.design_root / "old/tasks.md"
        archived.write_bytes(archived.read_bytes().replace(b"v1", b""))
        self.assertEqual(self.run_board(self.project, "--write").returncode, 1)
        self.assertEqual(before, self.board.read_bytes())

    def test_all_archived_is_not_empty_or_unplanned(self):
        self.add_design("closed", rows="| T1 | a | 完成 | AC-1 | ok | v1 |")
        self.assertEqual(self.run_board(self.project, "--archive", "closed").returncode, 0)
        text = self.run_board(self.project).stdout
        self.assertIn("暂无未归档需求", text)
        self.assertNotIn("待建任务", text)
        self.assertEqual(self.run_board(self.project, "--next").returncode, 0)
        self.assertEqual(self.run_board(self.project, "--archive", "closed").returncode, 1)

    def test_global_next_starts_with_project_guidance_not_a_random_sample(self):
        self.add_design("export", rows="\n".join(
            f"| T{i} | 导出{i} | 进行中 | — | — | 证据{i} |" for i in range(1, 9)))
        self.board.write_text(
            "# 需求看板\n\n## 本轮安排\n先核对 T8 导出版本。\n"
            + "[交接](export/tasks.md#长锚点)" * 48 + "\n开发缺口见 T6。\n"
            "```\n<!-- wanwan:board -->\n仅为示例\n```\n"
            "<!-- wanwan:board -->\n生成的旧摘要\n<!-- /wanwan:board -->\n",
            encoding="utf-8-sig")
        before = self.board.read_bytes()
        out = self.run_board(self.project, "--next").stdout
        self.assertIn("先核对 T8 导出版本", out)
        self.assertIn("开发缺口见 T6", out)
        self.assertLess(out.index("先核对"), out.index("导出1"))
        self.assertIn("共 8 项，展示 5 项", out)
        for hidden in ("生成的旧摘要", "仅为示例", "证据1"):
            self.assertNotIn(hidden, out)
        scoped = self.run_board(self.project, "--next", "export").stdout
        self.assertNotIn("先核对", scoped)
        self.assertIn("证据1", scoped)
        self.assertEqual(before, self.board.read_bytes())

    def test_next_limits_board_excerpt_and_ignores_generated_only_board(self):
        self.add_design("a", rows="| T1 | 验证 | 待办 | — | — | — |")
        self.run_board(self.project, "--write")
        self.assertNotIn("看板摘录", self.run_board(self.project, "--next").stdout)
        self.board.write_text("优先核对版本\n" + "详细背景" * 1000 + "\n"
                              + self.board.read_text(encoding="utf-8"), encoding="utf-8")
        out = self.run_board(self.project, "--next").stdout
        self.assertIn("优先核对版本", out)
        self.assertIn("截断", out)
        self.assertLess(len(out), 1500)

    def test_scoped_next_reads_current_handoff_before_sampling_tasks(self):
        self.add_design("mail", rows="| T1 | 验证 | 进行中 | — | 模拟成功 | 待实测 |")
        path = self.design_root / "mail/tasks.md"
        path.write_text("# 任务看板\n\n**当前交接** 修复尚未部署。\n" +
                        path.read_text(encoding="utf-8"), encoding="utf-8")
        result = self.run_board(self.project, "--next", "mail")
        self.assertIn("修复尚未部署", result.stdout)
        self.assertLess(result.stdout.index("修复尚未部署"), result.stdout.index("模拟成功"))
        self.assertEqual(result.stdout.count("模拟成功"), 1)

    def test_check_warns_about_task_headings_missing_from_table_without_rewriting(self):
        self.add_design("a", rows="| T1 | 修复 | 进行中 | — | — | — |")
        self.run_board(self.project, "--write")
        path = self.design_root / "a/tasks.md"
        with path.open("a", encoding="utf-8") as stream:
            stream.write("\n## T1 复验\n引用 T12\n```md\n## T23 示例\n```\n### T19 新增修复\n")
        before = path.read_bytes()
        for mode in ("--check", "--next", "--write"):
            result = self.run_board(self.project, mode)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("tasks.md:9", result.stderr)
            self.assertIn("T19 未列入任务表", result.stderr)
            self.assertNotIn("T1 ", result.stderr)
            self.assertNotIn("T12", result.stderr)
            self.assertNotIn("T23", result.stderr)
        self.assertEqual(before, path.read_bytes())

    def test_waiting_is_open_but_does_not_displace_development(self):
        self.add_design("a", rows="\n".join(
            f"| T{i} | 核对{i} | 进行中 | AC-1 | 已实现 | 【待验证】复测 |" for i in range(1, 7)))
        self.add_design("b", rows="| T1 | 改接口 | 待办 | AC-1 | — | 【近期】本周 |")
        output = self.ok("--next")
        self.assertIn("改接口", output.split("等待验证或发布")[0])
        self.assertIn("等待验证或发布任务（共 6 项", output)
        self.assertIn("暂无候选", self.ok("--next", "a"))
        self.assertIn("核对6", self.ok("--open", "a"))
        self.assertIn("已标开发 0", self.ok())

    def test_triage_keeps_old_rows_unclassified_and_groups_explicit_references(self):
        self.ok("--create", "联合")
        path = self.design_root / "REQ-000000-联合/tasks.md"
        path.write_text(path.read_text("utf8").replace("待办 |", "进行中 |").replace(
            "| — | — |", "| 模拟通过 | 现场待验 |\n"
            "| T000000-2 | 断线 | 进行中 | AC000000-1 | 已实现 | 【待验证】共验 T000000-1，另查重连 |\n"
            "| T000000-3 | 旧项 | 取消 | AC000000-1 | — | 并入 T000000-2 |\n"
            "| T000000-4 | 另一项 | 进行中 | — | — | 共验 T000000-9 |"), "utf8")
        original = path.read_bytes()
        output = self.ok("--triage")
        for token in ("未分类 2", "待验证 1", "模拟通过", "共验 T000000-1", "并入 T000000-2",
                      "找不到 T000000-9", "AC000000-1", "另查重连"):
            self.assertIn(token, output)
        self.assertEqual(original, path.read_bytes())
        self.assertFalse(self.board.exists())
        focused = self.ok("--triage", "T000000-1", "T000000-2")
        self.assertEqual(focused.count("填写核心场景"), 2)  # one per phase
        self.assertIn("并入 T000000-2 ←", focused)
        self.assertNotIn("另一项", focused)
        self.assertNotEqual(self.run_board(self.project, "--triage", "T000000-3").returncode, 0)
        # A handoff can appear in the result, the evidence, or both.
        for cells in ("并入 T000000-2 | 范围相同", "并入 T000000-2 | 并入 T000000-2"):
            path.write_bytes(original.replace("— | 并入 T000000-2".encode(), cells.encode()))
            summary = self.ok("--triage", "T000000-2")
            self.assertEqual(summary.count("REQ-000000-联合/T000000-3"), 1)

    def test_triage_scopes_short_ids_and_keeps_unmarked_out_of_candidates(self):
        for name in ("a", "b"):
            self.add_design(name, rows=(
                "| T1 | 旧工作 | 进行中 | AC-1 | 已有代码 | 共验 T2 |\n"
                "| T2 | 另一项 | 进行中 | AC-1 | — | 待发布 |"))
        self.add_design("c", rows="| T1 | 已排期 | 待办 | AC-1 | — | 【近期】周五 |")
        output = self.ok("--triage")
        self.assertIn("未分类 4", output)
        self.assertNotEqual(self.run_board(self.project, "--triage", "T1").returncode, 0)
        self.assertNotIn("共验 T2 ←", output)
        next_work = self.ok("--next")
        candidates, unmarked = next_work.split("未分类任务")
        self.assertIn("已排期", candidates)
        self.assertNotIn("旧工作", candidates)
        self.assertIn("旧工作", unmarked)

    def test_phases_surface_late_defect_and_keep_waiting_work_separate(self):
        rows = [f"| T{i} | 账号{i} | 进行中 | AC-1 | 已实现 | 【待业务验收】双账号 |"
                for i in range(1, 7)]
        rows.extend([
            "| T7 | 故障定位 | 进行中 | AC-1 | 现场拒绝 | 【缺陷】复核版本 |",
            "| T8 | 锁定修复 | 进行中 | AC-1 | — | 【开发中】补回归 |",
            "| T9 | 未来能力 | 待办 | — | — | 【后置】等待立项 |",
            "| T10 | 原有任务 | 进行中 | — | — | 测试通过，待业务验收 |",
            "| T11 | 旧结果 | 完成 | AC-1 | 已部署 | 【交接】查旧版 |",
        ])
        self.add_design("room", rows="\n".join(rows))
        top = self.run_board(self.project).stdout.split("<details>")[0]
        for value in ("缺陷 1", "开发中 1", "待业务验收 6", "未分类 1", "故障定位"):
            self.assertIn(value, top)
        for value in ("未来能力", "旧结果", "账号6"):
            self.assertNotIn(value, top)
        result = self.run_board(self.project, "--next").stdout
        self.assertIn("故障定位", result)
        self.assertLess(result.index("故障定位"), result.index("账号1"))
        self.assertNotIn("未来能力", result)
        waiting = self.run_board(self.project, "--phase", "待业务验收")
        self.assertEqual(waiting.returncode, 0, waiting.stderr)
        self.assertIn("room/tasks.md:8", waiting.stdout)
        self.assertIn("双账号", waiting.stdout)
        self.assertNotIn("原有任务", waiting.stdout)
        self.assertFalse(self.board.exists())

    def test_deferred_only_is_still_open_but_not_a_next_candidate(self):
        self.add_design("future", rows="| T1 | 新来源 | 待办 | AC-1 | — | 【后置】另行评审 |")
        self.assertIn("暂无候选", self.run_board(self.project, "--next").stdout)
        self.assertIn("新来源", self.run_board(self.project, "--open", "future").stdout)
        self.assertIn("新来源", self.run_board(self.project, "--phase", "后置").stdout)
        self.assertIn("后置 1", self.run_board(self.project).stdout)

    def test_phase_views_keep_context_and_do_not_repeat_the_same_lead(self):
        self.add_design("a", rows="\n".join([
            "| T1 | 修复 | 进行中 | AC-1 | 失败 | 【缺陷】复现 |",
            "| T2 | 验证甲 | 进行中 | AC-1 | — | 【待验证】回归 |",
            "| T3 | 待安排 | 待办 | — | — | 等待回执 |",
            "| T4 | 历史 | 完成 | — | 部署 | 【交接】旧版 |",
        ]))
        self.add_design("b", rows="\n".join([
            "| T1 | 验证乙 | 进行中 | AC-1 | — | 【待验证】见[样例](../long.md) |",
            "| T2 | 上线 | 进行中 | AC-1 | 灰度通过 | 【待发布】核对版本 |",
            "| T3 | 排期 | 待办 | AC-1 | — | 【近期】补用例 |",
            "| T4 | 依赖 | 阻塞 | AC-1 | — | 等待服务恢复 |",
        ]))
        self.board.write_text("# 需求看板\n\n先复核候选版本。\n"
                              "<!-- wanwan:board -->\n<!-- /wanwan:board -->\n",
                              encoding="utf-8")
        result = self.run_board(self.project, "--write")
        self.assertEqual(result.returncode, 0, result.stderr)
        board = self.board.read_text(encoding="utf-8")
        for text in ("先复核候选版本", "见样例", "待发布 1", "近期 1", "未排期 1", "等待服务恢复"):
            self.assertIn(text, board)
        self.assertNotIn("../long.md", board)
        self.assertIn("../long.md", self.run_board(self.project, "--phase", "待验证").stdout)
        self.assertIn("待安排", self.run_board(self.project, "--phase", "未排期").stdout)
        out = self.run_board(self.project, "--next").stdout
        self.assertLess(out.index("验证乙"), out.index("验证甲"))
        self.assertIn("旧版", self.run_board(self.project, "--next", "a").stdout)
        self.assertEqual(self.run_board(self.project, "--check").returncode, 0)

    def test_invalid_phase_does_not_rewrite_or_count_as_evidence(self):
        self.add_design("x", rows="")
        path = self.design_root / "x/tasks.md"
        header = path.read_text(encoding="utf-8")
        for status, note in (("待办", "【开发中】补用例"), ("进行中", "【后置】扩展"),
                             ("完成", "【待验证】"), ("阻塞", "【待发布】核对授权"),
                             ("进行中", "【待验证】—"), ("进行中", "【待验证】【待发布】交付")):
            with self.subTest(status=status, note=note):
                path.write_text(header + f"| T1 | 验收 | {status} | — | 已改 | {note} |",
                                encoding="utf-8")
                result = self.run_board(self.project, "--write")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("tasks.md:3", result.stderr)
                self.assertFalse(self.board.exists())

    def test_impact_traces_diamond_once_without_expanding_related_or_versions(self):
        self.add_design("core", 'related: ["audit"]\nfollows: ["old"]\ndepends_on: ["base"]\n')
        for name in ("old", "audit", "base"):
            self.add_design(name)
        for name in ("mail", "site"):
            self.add_design(name, 'depends_on: ["core"]\n')
        self.add_design("digest", 'depends_on: ["mail", "site"]\n')
        self.add_design("reports", 'depends_on: ["audit"]\n')
        self.add_design("renew", 'follows: ["core"]\n')
        self.add_design("team", 'related: ["core"]\n')
        result = self.run_board(self.project, "--impact", "core")
        self.assertEqual(result.returncode, 0, result.stderr)
        for text in ("直接依赖", "间接依赖", "mail", "site", "前置", "base", "演进自",
                     "old", "后续", "renew", "关联", "audit", "team"):
            self.assertIn(text, result.stdout)
        self.assertEqual(result.stdout.count("docs/design/digest/design.md"), 1)
        self.assertNotIn("reports", result.stdout)
        self.assertFalse(self.board.exists())

    def test_next_preserves_blockers_and_upstream_context_without_global_veto(self):
        self.add_design("base", rows="| T1 | 上游字段 | 阻塞 | AC-1 | — | 等待样本 |")
        self.add_design("audit", rows="| T1 | 审计 | 进行中 | — | — | — |")
        self.add_design("mail", 'depends_on: ["base"]\nrelated: ["audit"]\n',
                        "| T1 | 联调 | 阻塞 | AC-1 | — | 等待上游字段 |\n"
                        "| T2 | 上线 | 待办 | AC-1 | — | 等正式联调通过 |\n"
                        "| T3 | 本地回放 | 进行中 | AC-1 | 模拟通过 | 复核退信 |\n"
                        "| T4 | 历史 | 完成 | — | 旧实现 | 旧回执 |\n"
                        "| T5 | 作废 | 取消 | — | — | — |")
        result = self.run_board(self.project, "--next", "mail")
        self.assertEqual(result.returncode, 0, result.stderr)
        for text in ("base", "阻塞", "等待上游字段", "tasks.md:5", "AC-1", "复核退信",
                     "模拟通过"):
            self.assertIn(text, result.stdout)
        tasks, prerequisites = result.stdout.split("需求级前置")
        self.assertNotIn("base", tasks)
        self.assertEqual(prerequisites.count("mail 的前置 base：阻塞 1"), 1)
        candidates, blockers = tasks.split("阻塞任务（1）")
        self.assertIn("待办 T2  上线（AC-1）\n  待办交接（未标阻塞）：等正式联调通过", candidates)
        self.assertNotIn("上线", blockers)
        self.assertIn("阻塞 T1  联调（AC-1）\n  阻塞原因或交接：等待上游字段", blockers)
        self.assertNotIn("未通过", result.stdout)
        self.assertLess(result.stdout.index("本地回放"), result.stdout.index("上线"))
        for text in ("审计", "旧回执", "作废"):
            self.assertNotIn(text, result.stdout)
        self.assertFalse(self.board.exists())

    def test_scoped_handoff_keeps_selected_evidence_out_of_the_work_queue(self):
        self.add_design("mail", rows=(
            "| T1 | 发布 | 完成 | AC-1 | 预览上线 | 【交接】预览通过，正式对账待验 |\n"
            "| T2 | 历史 | 完成 | AC-1 | 无关结果 | 旧回执 |\n"
            "| T3 | 正式对账 | 阻塞 | AC-1 | — | 等待样例 |\n"
            "| T4 | 旧方案 | 取消 | — | — | 【交接】废弃 |"))
        path = self.design_root / "mail" / "tasks.md"
        before = path.read_bytes()
        result = self.run_board(self.project, "--next", "mail")
        self.assertEqual(result.returncode, 0, result.stderr)
        tasks, evidence = result.stdout.split("历史交接")
        self.assertIn("阻塞 T3", tasks)
        self.assertNotIn("完成 T1", tasks)
        self.assertIn("tasks.md:3  完成 T1", evidence)
        self.assertIn("预览通过，正式对账待验", evidence)
        self.assertNotIn("旧回执", result.stdout)
        self.assertNotIn("废弃", result.stdout)
        for args in [("--next",), ("--open", "mail")]:
            self.assertNotIn("预览上线", self.run_board(self.project, *args).stdout)
        self.assertEqual(before, path.read_bytes())
        path.write_text(before.decode().replace("【交接】", ""), encoding="utf-8")
        self.assertNotIn("预览上线", self.run_board(self.project, "--next", "mail").stdout)

    def test_closed_legacy_tasks_show_one_record_without_claiming_acceptance(self):
        self.add_design("report", rows=(
            "| T1 | 初版 | 完成 | AC-1 | 旧结果 | 已过期 |\n"
            "| T3 | 预览 | 完成 | AC-1 | 模拟通过 | 正式验收待补 |\n"
            "| T4 | 取消项 | 取消 | — | — | — |"))
        output = self.run_board(self.project, "--next", "report").stdout
        self.assertIn("表中最后一条完成记录", output)
        self.assertIn("正式验收待补", output)
        self.assertNotIn("已过期", output)
        self.assertIn("暂无候选", output)

    def test_handoff_is_bounded_with_explicit_overflow(self):
        self.add_design("large", rows="\n".join(
            f"| T{i} | 验证 | 完成 | AC-1 | 结果 | 【交接】范围{i} |" for i in range(1, 8)))
        output = self.run_board(self.project, "--next", "large").stdout
        self.assertEqual(output.count("【交接】范围"), 3)
        self.assertIn("另有 4 项", output)
        self.assertIn("范围7", output)
        self.assertNotIn("范围1", output)

    def test_handoff_marker_alone_is_not_evidence_or_a_recovery_condition(self):
        self.add_design("invalid", rows=(
            "| T1 | 预览 | 完成 | AC-1 | 编译通过 | 【交接】 — |\n"
            "| T2 | 复核 | 阻塞 | AC-1 | — | 【交接】 |"))
        result = self.run_board(self.project, "--next", "invalid")
        self.assertEqual(result.returncode, 1)
        self.assertIn("完成时须记录", result.stderr)
        self.assertIn("阻塞时须记录", result.stderr)

    def test_empty_project_explains_optional_board_without_creating_files(self):
        for args in (("--next",), ("--impact", "mail")):
            with self.subTest(args=args):
                result = self.run_board(self.project, *args)
                self.assertEqual(result.returncode, 1)
                self.assertIn("design.md", result.stderr)
                self.assertIn("原工单", result.stderr)
                self.assertFalse(self.design_root.exists())

    def test_next_project_samples_across_requirements_and_reports_missing_tasks(self):
        self.add_design("a", rows="\n".join(
            f"| T{i} | 项目{i} | 进行中 | — | — | — |" for i in range(1, 15)))
        self.add_design("b", rows="| T1 | 另一需求 | 进行中 | — | — | — |")
        self.add_design("c")
        result = self.run_board(self.project, "--next")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("另一需求", result.stdout)
        self.assertIn("待建任务", result.stdout)
        self.assertNotIn("项目5", result.stdout)
        self.assertIn("另有 10", result.stdout)
        self.assertIn("待建任务", self.run_board(self.project, "--next", "c").stdout)

    def test_relationship_queries_fail_closed_on_unknown_target_or_broken_graph(self):
        self.add_design("a", rows="| T1 | 旧项 | 取消 | — | — | — |")
        self.assertIn("暂无候选", self.run_board(self.project, "--next", "a").stdout)
        for mode in ("--next", "--impact"):
            self.assertEqual(self.run_board(self.project, mode, "../bad").returncode, 1)
        self.add_design("b", 'depends_on: ["c"]\n')
        self.add_design("c", 'depends_on: ["b"]\n')
        for mode in ("--next", "--impact"):
            result = self.run_board(self.project, mode, "a")
            self.assertEqual(result.returncode, 1)
            self.assertIn("循环", result.stderr)
            self.assertFalse(result.stdout)

    def test_unknown_verification_reference_is_not_a_definition(self):
        requirement = self.create_requirement(
            '## 3. 实施、验证与发布\n| 验收项 | 验证方式 |\n|---|---|\n| AC-999 | test |\n')
        tasks = requirement / "tasks.md"
        tasks.write_text(tasks.read_text(encoding="utf-8").replace("AC-1", "AC-999"), encoding="utf-8")
        for mode in (("--write",), ("--review", requirement.name)):
            with self.subTest(mode=mode):
                result = self.run_board(self.project, *mode)
                self.assertEqual(result.returncode, 1)
                self.assertIn("未知验收项", result.stderr)
        self.assertFalse(self.board.exists())

    def test_duplicate_definitions_are_rejected(self):
        self.create_requirement('| AC-1 | another input | conflicting output |\n')
        result = self.run_board(self.project, "--write")
        self.assertEqual(result.returncode, 1)
        self.assertIn("重复验收编号", result.stderr)

    def test_fenced_examples_cannot_define_acceptance(self):
        requirement = self.create_requirement('```md\n| AC-999 | example | example |\n```\n')
        tasks = requirement / "tasks.md"
        tasks.write_text(tasks.read_text(encoding="utf-8").replace("AC-1", "AC-999"), encoding="utf-8")
        result = self.run_board(self.project, "--write")
        self.assertEqual(result.returncode, 1)
        self.assertIn("未知验收项", result.stderr)

    def test_table_whitespace_and_fenced_task_examples_are_accepted(self):
        requirement = self.create_requirement()
        tasks = requirement / "tasks.md"
        original = tasks.read_text(encoding="utf-8")
        tasks.write_text('```md\n' + original + '\n```\n' + original.replace(' | ', '|'), encoding="utf-8")
        result = self.run_board(self.project, "--write")
        self.assertEqual(result.returncode, 0, result.stderr)
        reviewed = self.run_board(self.project, "--review", requirement.name)
        self.assertEqual(reviewed.returncode, 0, reviewed.stderr)
        self.assertIn("不代表验收通过", reviewed.stdout)

    def test_team_index_is_preserved_until_a_region_is_selected(self):
        self.create_requirement()
        start = b"<!-- wanwan:board -->"
        end = b"<!-- /wanwan:board -->"
        prefix = b"\xef\xbb\xbf# Team index\r\n\r\n```md\r\n" + start + b"\r\n" + end + b"\r\n```\r\n"
        suffix = b"\r\n## Release notes\r\nKeep this note."
        for markers in (b"", start, end, end + b"\r\n" + start, start + b"\r\n" + start + b"\r\n" + end):
            with self.subTest(markers=markers):
                original = prefix + markers + suffix
                self.board.write_bytes(original)
                result = self.run_board(self.project, "--write")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(self.board.read_bytes(), original)
        self.board.write_bytes(prefix + start + b"\r\n" + end + suffix)
        self.assertEqual(self.run_board(self.project, "--check").returncode, 1)
        self.assertEqual(self.run_board(self.project, "--write").returncode, 0)
        generated = self.board.read_bytes()
        self.assertTrue(generated.startswith(prefix + start + b"\r\n"))
        self.assertTrue(generated.endswith(end + suffix))
        self.assertIn(b"Req-example/design.md", generated)
        self.assertNotIn(b"\n", generated.replace(b"\r\n", b""))
        self.assertEqual(self.run_board(self.project, "--check").returncode, 0)
        self.assertEqual(self.run_board(self.project, "--write").returncode, 0)
        self.assertEqual(self.board.read_bytes(), generated)

    def test_board_surfaces_blockers_and_bounds_active_work_before_history(self):
        tasks = self.create_requirement() / "tasks.md"
        rows = [f"| T{i} | 增量{i} | 进行中 | AC-1 | — | — |" for i in range(1, 35)]
        rows.extend(["| T35 | 联调 | 阻塞 | AC-1 | — | 等待样例 |",
                     "| T36 | 旧交付 | 完成 | AC-1 | 历史结果 | 回执 |"])
        tasks.write_text(tasks.read_text(encoding="utf-8").replace(
            "| T1 | 填写要交付的结果 | 待办 | AC-1 | — | — |", "\n".join(rows)), encoding="utf-8")
        preview = self.run_board(self.project)
        self.assertEqual(preview.returncode, 0, preview.stderr)
        top, history = preview.stdout.split("<details>", 1)
        self.assertIn("进行中 34", top)
        self.assertLess(top.index("等待样例"), top.index("增量1"))
        self.assertIn("另有 29 项进行中", top)
        self.assertNotIn("增量6", top)
        self.assertNotIn("历史结果", top)
        self.assertIn("历史结果", history)
        self.assertFalse(self.board.exists())
        self.board.write_text(preview.stdout, encoding="utf-8")
        self.assertEqual(self.run_board(self.project, "--check").returncode, 0)

    def test_overview_shows_more_than_the_first_busy_requirement(self):
        first = self.create_requirement()
        tasks = first / "tasks.md"
        template = tasks.read_text(encoding="utf-8")
        design = (first / "design.md").read_text(encoding="utf-8")

        def add(name, title, rows):
            folder = self.design_root / name
            folder.mkdir(exist_ok=True)
            (folder / "design.md").write_text(
                design.replace("Example", title), encoding="utf-8")
            (folder / "tasks.md").write_text(template.replace(
                "| T1 | 填写要交付的结果 | 待办 | AC-1 | — | — |", rows), encoding="utf-8")

        add(first.name, "Example", "\n".join(
            f"| T{i} | 批次{i} | 进行中 | AC-1 | — | — |" for i in range(1, 20)))
        add("Req-z", "通知", "| T1 | 失败恢复 | 进行中 | AC-1 | — | — |")
        top = self.run_board(self.project).stdout.split("<details>", 1)[0]
        self.assertIn("通知 / T1", top)
        self.assertIn("另有 15 项进行中", top)
        self.assertNotIn("批次5", top)
        add(first.name, "Example", "| T1 | 排队 | 待办 | AC-1 | — | — |")
        add("Req-z", "通知", "| T1 | 检查 | 待办 | AC-1 | — | — |")
        top = self.run_board(self.project).stdout.split("<details>", 1)[0]
        self.assertIn("排队", top)
        self.assertIn("检查", top)

    def test_open_filters_history_preserving_ids_evidence_and_disk(self):
        folder = self.create_requirement()
        tasks = folder / "tasks.md"
        rows = [f"| T{i} | 旧项 | 完成 | AC-1 | 历史结果 | 回执 |" for i in range(1, 501)]
        rows.extend(["| T501 | 取消项 | 取消 | AC-1 | — | — |",
                     "| T502 | 恢复 | 进行中 | AC-1 | 已联调 | 下一步复测 |",
                     "| T503 | 交付 | 阻塞 | AC-1 | — | 等待样例 |",
                     "| T504 | 记录 | 待办 | — | — | — |"])
        tasks.write_text(tasks.read_text(encoding="utf-8").replace(
            "| T1 | 填写要交付的结果 | 待办 | AC-1 | — | — |", "\n".join(rows))
            + "\n## 旧证据\n历史日志\n", encoding="utf-8")
        original = tasks.read_bytes()
        result = self.run_board(self.project, "--open", folder.name)
        self.assertEqual(result.returncode, 0, result.stderr)
        for phrase in ("T502", "已联调", "下一步复测", "T503", "等待样例", "AC-1", "T504"):
            self.assertIn(phrase, result.stdout)
        self.assertLess(result.stdout.index("T503"), result.stdout.index("T502"))
        line = tasks.read_text(encoding="utf-8").splitlines().index(rows[-2]) + 1
        self.assertIn(f"L{line}  阻塞 T503", result.stdout)
        for phrase in ("历史", "取消项", "旧项"):
            self.assertNotIn(phrase, result.stdout)
        self.assertEqual(tasks.read_bytes(), original)
        self.assertFalse(self.board.exists())
        self.assertIn("未找到需求", self.run_board(self.project, "--open", "../bad").stderr)

    def test_open_distinguishes_unplanned_and_closed_and_checks_invalid_rows(self):
        folder = self.create_requirement()
        tasks = folder / "tasks.md"
        template = tasks.read_text(encoding="utf-8")
        tasks.unlink()
        self.assertIn("待建任务", self.run_board(self.project, "--open", folder.name).stdout)
        tasks.write_text(template.replace("| 待办 |", "| 取消 |"), encoding="utf-8")
        self.assertIn("暂无未完任务", self.run_board(self.project, "--open", folder.name).stdout)
        tasks.write_text(template.replace("| 待办 |", "| 完成 |"), encoding="utf-8")
        invalid = self.run_board(self.project, "--open", folder.name)
        self.assertEqual(invalid.returncode, 1)
        self.assertIn("完成时须记录", invalid.stderr)

    def test_unplanned_requirement_is_distinct_from_empty_board(self):
        empty = self.run_board(self.project)
        self.assertIn("暂无需求", empty.stdout)
        (self.create_requirement() / "tasks.md").unlink()
        preview = self.run_board(self.project)
        self.assertIn("1 个需求待建任务", preview.stdout)
        self.assertNotIn("## 进行中", preview.stdout)

    def test_legacy_board_refreshes_but_mixed_legacy_index_requires_opt_in(self):
        self.create_requirement()
        legacy = ("# 需求看板\n\n由各需求的 `design.md` 和 `tasks.md` 生成。\n\n"
                  "| 需求 | 当前任务 | 已完成增量 | 前置需求 | 演进自 | 相关 |\n"
                  "|---|---|---|---|---|---|\n"
                  "| [Example](Req-example/design.md) | [待办 1](Req-example/tasks.md) | — | — | — | — |\n")
        self.board.write_text(legacy, encoding="utf-8")
        self.assertIn("看板需重新生成", self.run_board(self.project, "--check").stderr)
        extra = legacy + "\n## Release notes\nHandwritten\n"
        self.board.write_text(extra, encoding="utf-8")
        self.assertEqual(self.run_board(self.project, "--write").returncode, 1)
        self.assertEqual(self.board.read_text(encoding="utf-8"), extra)
        self.board.write_text(legacy.replace("待办 1", "待办 2"), encoding="utf-8")
        self.assertEqual(self.run_board(self.project, "--check").returncode, 1)
        self.assertEqual(self.run_board(self.project, "--write").returncode, 0)
        self.assertIn("<!-- wanwan:board -->", self.board.read_text(encoding="utf-8"))
        self.assertIn("待办 1", self.board.read_text(encoding="utf-8"))

    def test_detached_blocked_task_is_reported_before_board_is_replaced(self):
        requirement = self.create_requirement()
        tasks = requirement / "tasks.md"
        original = tasks.read_text(encoding="utf-8")
        self.assertEqual(self.run_board(self.project, "--write").returncode, 0)
        before = self.board.read_bytes()
        blocked = "| T2 | 等待样本 | 阻塞 | AC-1 | — | 上游提供样本后验收 |"
        for location in ("before", "after"):
            with self.subTest(location=location):
                detached = blocked + "\n\n" + original if location == "before" else original + "\n" + blocked
                tasks.write_text(detached, encoding="utf-8")
                result = self.run_board(self.project, "--write")
                self.assertEqual(result.returncode, 1)
                self.assertIn("T2 位于标准任务表之外", result.stderr)
                self.assertEqual(self.board.read_bytes(), before)
        tasks.write_text(original.replace("| — | — |\n", "| — | — |\n" + blocked + "\n"), encoding="utf-8")
        self.assertEqual(self.run_board(self.project, "--write").returncode, 0)
        self.assertIn("上游提供样本后验收", self.board.read_text(encoding="utf-8"))

    def test_checks_report_table_and_independent_row_errors_without_writing(self):
        requirement = self.create_requirement("| AC-2 | another input | another output |\n")
        tasks = requirement / "tasks.md"
        original = tasks.read_text(encoding="utf-8")
        self.assertEqual(self.run_board(self.project, "--write").returncode, 0)
        board_before = self.board.read_bytes()
        header = next(line for line in original.splitlines() if line.startswith("| 编号"))
        broken = original + (
            f"\n{header}\n|---|---|---|---|---|---|\n"
            "| T2 | 复验 | 完成（按回执覆盖范围） | AC-1、回归 AC-1 至 AC-2 | 已复验 | 浏览器报告 |\n"
            "\n| T3 | 等待真实数据 | 阻塞 | AC-404 | — | — |\n"
        )
        tasks.write_text(broken, encoding="utf-8")
        task_before = tasks.read_bytes()
        row_number = next(i for i, line in enumerate(broken.splitlines(), 1) if line.startswith("| T2"))

        for mode in (("--check",), ("--write",), ("--review", requirement.name)):
            with self.subTest(mode=mode):
                result = self.run_board(self.project, *mode)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(f"tasks.md:{row_number}: T2 的状态无效", result.stderr)
                self.assertIn("T2 的验收项格式无效", result.stderr)
                self.assertIn("应包含一份标准任务表", result.stderr)
                self.assertIn("T3 位于标准任务表之外", result.stderr)
                self.assertIn("T3 引用了未知验收项：AC-404", result.stderr)
                self.assertIn("T3 阻塞时须记录", result.stderr)
                self.assertEqual(self.board.read_bytes(), board_before)
                self.assertEqual(tasks.read_bytes(), task_before)

    def test_check_reports_errors_in_independent_requirements(self):
        first = self.create_requirement()
        second = self.design_root / "Req-second"
        second.mkdir()
        (second / "design.md").write_bytes((first / "design.md").read_bytes())
        template = (first / "tasks.md").read_text(encoding="utf-8")
        (first / "tasks.md").write_text(template.replace("待办 | AC-1", "待办（待安排） | AC-1"), encoding="utf-8")
        (second / "tasks.md").write_text(template.replace("| AC-1 |", "| AC-404 |"), encoding="utf-8")

        result = self.run_board(self.project, "--check")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(str((first / "tasks.md").resolve()), result.stderr)
        self.assertIn(str((second / "tasks.md").resolve()), result.stderr)
        self.assertIn("状态无效", result.stderr)
        self.assertIn("未知验收项：AC-404", result.stderr)
        self.assertFalse(self.board.exists())

    def test_misplaced_separator_is_reported_as_table_syntax(self):
        requirement = self.create_requirement()
        tasks = requirement / "tasks.md"
        original = tasks.read_text(encoding="utf-8")
        tasks.write_text(original.replace("|---|---|---|---|---|---|", "\n|---|---|---|---|---|---|"),
                         encoding="utf-8")

        result = self.run_board(self.project, "--review", requirement.name)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("分隔行须紧跟表头", result.stderr)
        self.assertNotIn("缺少任务表分隔行", result.stderr)
        self.assertNotIn("任务编号无效", result.stderr)
        self.assertNotIn("状态无效", result.stderr)

    def test_base_review_requires_tracked_project_files_when_using_an_outer_repository(self):
        self.project = self.project / "snapshot"
        self.design_root = self.project / "docs/design"
        requirement = self.create_requirement()
        repo = self.project.parent
        (repo / "README.md").write_text("Outer repository\n", encoding="utf-8")

        def git(*args):
            subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)

        git("init", "-q")
        git("add", "README.md")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "-qm", "outer baseline")
        review = ("--review", requirement.name)
        comparison = (*review, "--base", "HEAD")

        snapshot = self.run_board(self.project, *comparison)
        self.assertEqual(snapshot.returncode, 1, snapshot.stdout)
        self.assertIn("外层仓库未跟踪该项目的文件", snapshot.stderr)
        self.assertEqual(self.run_board(self.project, *review).returncode, 0)

        (self.project / "README.md").write_text("Nested project\n", encoding="utf-8")
        git("add", "snapshot/README.md")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "-qm", "track nested project")
        new_design = self.run_board(self.project, *comparison)
        self.assertEqual(new_design.returncode, 0, new_design.stderr)
        self.assertIn("AC-1: （基准无此项）", new_design.stdout)

    def test_base_review_shows_changed_expectation_and_completed_task_in_nested_project(self):
        self.project = self.project / "子项目"
        self.design_root = self.project / "docs/design"
        requirement = self.create_requirement("| AC-2 | old | retired |\n")
        design = requirement / "design.md"
        tasks = requirement / "tasks.md"
        tasks.write_text(tasks.read_text(encoding="utf-8").replace(
            "待办 | AC-1 | — | —", "完成 | AC-1 | 生成文件 | 二月为空"), encoding="utf-8")
        def git(*args):
            subprocess.run(["git", "-C", str(self.project.parent), *args], check=True, capture_output=True)
        git("init", "-q")
        git("add", ".")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "-qm", "baseline")
        options = ("--review", requirement.name, "--base", "HEAD")
        first = self.run_board(self.project, *options)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("条目无变化", first.stdout)
        design.write_text(design.read_text(encoding="utf-8").replace(
            "input | output", "input | fill zero").replace("AC-2 | old | retired", "AC-3 | new | added"),
            encoding="utf-8")
        review = self.run_board(self.project, *options)
        self.assertEqual(review.returncode, 0, review.stderr)
        self.assertIn("AC-1: input / output → input / fill zero。当前关联任务：T1（完成）", review.stdout)
        self.assertIn("AC-2: old / retired → （当前无此项）", review.stdout)
        self.assertIn("AC-3: （基准无此项） → new / added", review.stdout)
        self.assertFalse((self.design_root / "README.md").exists())
        self.assertNotEqual(self.run_board(self.project, "--review", requirement.name,
                                          "--base", "missing-revision").returncode, 0)
