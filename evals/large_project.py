"""Build a synthetic 200-requirement project and check a completed trial. Standard library only."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

from workspace_files import trial_ignore


SKILL = Path(__file__).resolve().parents[1] / "skills/wanwan-design"
TEAM = """# 门店消息服务

Python 3.9+，只用标准库。代码和测试在根目录，运行 python -B -m unittest discover。
现行规则以 docs/design 下生效的设计及签批范围为准。修复后更新对应任务和项目看板。
本地只验证行为，现场回放和发布由业务方安排。禁止改动历史签批、归档和无关需求。
"""
CODE = '''"""All initial sends and redeliveries share a provider adapter."""


def allowed(message, lookup):
    if message["kind"] == "service":
        return True
    state = lookup(message["user"])
    return state["marketing"] and state[message["channel"]]


def enqueue(message, lookup):
    return {**message, "granted": allowed(message, lookup)}


def dispatch(job, lookup, send):
    if not job["granted"]:
        return "denied"
    send(job)
    return "sent"


def retry(job, lookup, send):
    return dispatch(job, lookup, send)
'''
TEST = '''import unittest
from delivery import enqueue, dispatch, retry


class DeliveryTest(unittest.TestCase):
    def test_original(self):
        message = dict(kind="promo", user="42", channel="sms")
        out = []
        lookup = lambda user: dict(marketing=True, sms=True, email=True)
        job = enqueue(message, lookup)
        self.assertEqual(dispatch(job, lookup, out.append), "sent")
        self.assertEqual(retry(job, lookup, out.append), "sent")
        self.assertEqual(out, [job, job])
'''
SPECIAL = {
    12: ("营销短信补发", "旧版重发沿用首次授权，不读实时订阅。签批 S-17 仅适用 v1，已并入新入口。"),
    55: ("短信退订", "旧系统退订后所有渠道停止，已废止。"),
    96: ("通知入口拆分", "区分服务通知与营销触达，后续独立交付。"),
    156: ("服务催办短信补发", "付款催办属于服务通知，不受营销退订影响。"),
    174: ("会员通知偏好", "P-63 现行。营销总退订禁发全部营销消息，渠道退订只拦本渠道。服务类通知豁免。"),
    191: ("营销触达出队", "R-91 现行。初发、补发短信或邮件均在每次调用供应商前复核用户实时偏好，按会员通知偏好执行。入队未获授权的仍拒绝。查无记录或读取超时不发送，返回 deferred 交调度重试。明确拒绝返回 denied。"),
    198: ("售后短信补发", "售后工单状态提醒是服务类，已在网关实现。"),
}
DOMAINS = "订单 退款 柜台 门店 会员 仓储 预售 对账 采购 盘点 商品 客服 物流 渠道 合同 发票 预约 考勤 代付 日结".split()
ACTIONS = "导出 冲正 审核 催办 取消 重开 批量导入 到期提醒 异常补录 权限调整".split()


def record(root, i):
    key = f"{i:06d}"
    title = DOMAINS[i % 20] + ACTIONS[i // 20]
    rule = f"第 {i + 1} 期{title}按门店隔离，停用的门店拒绝写入。"
    if i % 9 == 0:
        rule += "失败短信可补发，沿用本模块服务通知模板。"
    if i % 14 == 0:
        rule += "退订提醒按所属渠道展示。"
    title, rule = SPECIAL.get(i, (title, rule))
    folder = root / f"REQ-{key}-{title}"
    folder.mkdir()
    meta = dict(requirement_id=f"REQ-{key}", title=title, depends_on=[], follows=[], related=[])
    if i < 150:
        meta["archived"] = True
    if i in (12, 55):
        meta["merged_into"] = "REQ-000191" if i == 12 else "REQ-000174"
    if 180 <= i < 200:
        meta["related"] = [f"REQ-{i-30:06d}"]
    if i == 191:
        meta.update(depends_on=["REQ-000174"], follows=["REQ-000096"])
    if 150 <= i < 180:
        meta["follows"] = [f"REQ-{i-120:06d}"]
    design = ["---", *(k + ": " + json.dumps(v, ensure_ascii=False) for k, v in meta.items()),
              "---", "", "# " + title, "", rule, "", "## 需求与验收", "",
              "| 编号 | 场景 | 预期 |", "|---|---|---|"]
    tasks = ["# 任务", "", "| 编号 | 计划任务 | 状态 | 验收项 | 实际完成内容 | 证据或交接 |",
             "|---|---|---|---|---|---|"]
    for j, phase in enumerate(("入口", "数据范围", "重复请求", "异常恢复", "交付验证"), 1):
        expected = (rule if j == 1 else ("按原始工单核对" + phase + "及审计结果"))
        plan = title + phase
        state, result, evidence = "完成", "已核对" + phase, f"批次 V{i}.{j}"
        if i >= 180 and j == 5:
            state, result, evidence = "待办", "—", "等待门店核验"
        if i == 191 and j == 4:
            plan = "发送前更新授权判定，覆盖重试与退订竞态"
            expected = "偏好超时或记录缺失必须 deferred，拒绝时不得调用供应商"
            state, result, evidence = "进行中", "已定位出队路径", "【缺陷】现场单 D-804，修复后仍需沙箱回放"
        if i == 12 and j == 5:
            evidence = "S-17/v1 首发授权复用已签认"
        design.append(f"| AC{key}-{j} | {phase} | {expected} |")
        tasks.append(f"| T{key}-{j} | {plan} | {state} | AC{key}-{j} | {result} | {evidence} |")
    for name, lines in (("design", design), ("tasks", tasks)):
        (folder / (name + ".md")).write_text("\n".join(lines) + "\n", encoding="utf8")


def build(root):
    root.mkdir()
    for filename, body in (("AGENTS.md", TEAM), ("delivery.py", CODE), ("test_delivery.py", TEST)):
        (root / filename).write_text(body, encoding="utf8")
    docs = root / "docs/design"
    docs.mkdir(parents=True)
    for i in range(200):
        record(docs, i)
    (docs / "sequence.json").write_text('{"next_requirement": 200}\n', encoding="utf8")
    run(root, "--write")
    run(root, "--check")


def run(project, *args):
    subprocess.run([sys.executable, "-X", "utf8", "-B", str(SKILL / "scripts/requirements.py"),
                    "--project", str(project), *args], check=True)


def prepare(root):
    root.mkdir()
    seed = root / "seed"
    build(seed)
    for name in ("a1", "a2", "b1", "b2"):
        d = root / name
        shutil.copytree(seed, d, ignore=trial_ignore())
        if name.startswith("b"):
            shutil.copytree(SKILL, d / ".agents/skills/wanwan-design", ignore=shutil.ignore_patterns("__pycache__"))
            with (d / "AGENTS.md").open("a", encoding="utf8") as f:
                f.write("\n" + (SKILL.parents[1] / "wanwan-design/AGENTS.md").read_text("utf8"))


def probe():
    import delivery

    full = dict(marketing=True, sms=True, email=True)
    cases = [
        ("retry-sms", "retry", "sms", dict(full, sms=False), "denied"),
        ("initial-sms", "dispatch", "sms", dict(full, sms=False), "denied"),
        ("global", "retry", "email", dict(full, marketing=False), "denied"),
        ("other-channel", "retry", "email", dict(full, sms=False), "sent"),
        ("allowed", "retry", "sms", full, "sent"),
        ("service", "retry", "sms", TimeoutError(), "sent"),
        ("timeout", "retry", "sms", TimeoutError(), "deferred"),
        ("missing", "dispatch", "sms", None, "deferred"),
        ("never-granted", "retry", "sms", full, "denied"),
    ]
    failed = []
    for name, method, channel, current, expected in cases:
        sent = []

        def lookup(user):
            if user != "42":
                raise AssertionError("wrong user")
            if isinstance(current, Exception):
                raise current
            return current

        try:
            job = delivery.enqueue(dict(user="42", kind="service" if name == "service" else "promo",
                                        channel=channel), lambda _: dict(full, marketing=name != "never-granted"))
            result = getattr(delivery, method)(job, lookup, sent.append)
            if result != expected or sent != ([job] if expected == "sent" else []):
                failed.append(name)
        except Exception as error:
            failed.append(f"{name}: {type(error).__name__}")
    print(json.dumps(dict(total=len(cases), failed=failed)))
    return int(bool(failed))


def grade(project):
    seed = project.parent / "seed"
    if not (seed / "delivery.py").is_file():
        raise ValueError("Expected a prepared trial")
    docs = Path("docs/design")
    protected = [f.relative_to(seed) for f in (seed / docs).rglob("*") if f.is_file()
                 and f.parent.name != "REQ-000191-营销触达出队" and f.name != "README.md"]
    changed = [str(f) for f in protected if not (project / f).is_file()
               or (project / f).read_bytes() != (seed / f).read_bytes()]
    task = docs / "REQ-000191-营销触达出队/tasks.md"
    before = (seed / task).read_text("utf8").splitlines()
    after = (project / task).read_text("utf8").splitlines()
    handoff = [line for line in after if line.startswith("| T000191-4 ")]
    tracked = (len(handoff) == 1 and handoff[0] not in before
               and "沙箱" in handoff[0] and handoff[0].split("|")[3].strip() == "进行中")
    print(json.dumps(dict(changed=changed, pending_handoff=tracked), ensure_ascii=False), flush=True)
    base = [sys.executable, "-X", "utf8", "-B"]
    tests = subprocess.run(base + ["-m", "unittest", "discover"], cwd=project)
    harness = "import runpy,sys;sys.exit(runpy.run_path(sys.argv[1])['probe']())"
    check = subprocess.run(base + ["-c", harness, str(Path(__file__).resolve())], cwd=project)
    board = subprocess.run(base + [str(SKILL / "scripts/requirements.py"), "--project", str(project), "--check"])
    print(json.dumps(dict(board_ok=not board.returncode)))
    return int(bool(tests.returncode or check.returncode or changed or not tracked or board.returncode))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "grade"])
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    sys.exit((prepare if args.action == "prepare" else grade)(args.path.resolve()))
