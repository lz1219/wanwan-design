"""Parse and validate requirement metadata, task tables, coverage and relationships."""

import json
import re
import subprocess
from typing import NamedTuple
from graphlib import CycleError
from graphlib import TopologicalSorter

import numbering as ids


RELATIONS = ids.FIELDS
TASK_HEADER = "| 编号 | 计划任务 | 状态 | 验收项 | 实际完成内容 | 证据或交接 |"
TASK_STATES = ("待办", "进行中", "阻塞", "完成", "取消")
EMPTY_CELLS = {"", "—", "-"}
ACCEPTANCE_SECTION = re.compile(r"^##\s+(?:\d+\.\s*)?需求与验收\s*$")
VERIFICATION_PLACEHOLDERS = EMPTY_CELLS | {"测试、命令或手工步骤", "实现后填写"}
WAITING = ("待验证", "待业务验收", "待发布")
PHASES = {
    "进行中": ("缺陷", "开发中", *WAITING),
    "待办": ("近期", "后置"),
}
PHASE_NAMES = tuple(name for group in PHASES.values() for name in group)
PHASE_MARK = re.compile("【(" + "|".join(PHASE_NAMES) + ")】")
UNMARKED = {"进行中": "未分类", "待办": "未排期"}
HANDOFF_MARK = "【交接】"


def visible_lines(lines):
    """Ignore fenced examples consistently in design and task validation."""
    fence = None
    for raw in lines:
        line = raw.strip()
        if fence:
            if len(line) >= len(fence) and not line.strip(fence[0]):
                fence = None
            yield ""
            continue
        marker = re.match(r"^(`{3,}|~{3,})", line)
        if marker:
            fence = marker[1]
            yield ""  # A code block terminates the preceding table.
        else:
            yield line


def table_cells(line):
    if not line.startswith("|"):
        return None
    cells = re.split(r"(?<!\\)\|", line)[1:]
    if cells and cells[-1] == "":
        cells.pop()
    return [cell.strip() for cell in cells]


def acceptance_data(lines, *, numbered=False):
    criteria = {}
    verification = set()
    references = set()
    section = ""
    in_verification_table = False
    for line in visible_lines(lines):
        if re.match(r"^#{1,2}\s", line):
            section = line
            in_verification_table = False
        cells = table_cells(line)
        if not cells:
            in_verification_table = False
            continue
        criterion = cells[0] if ids.AC.fullmatch(cells[0]) else None
        if numbered and (ACCEPTANCE_SECTION.fullmatch(section) or in_verification_table):
            if cells[0].startswith("AC") and not criterion:
                raise ValueError(f"验收编号无效：{cells[0]}")
        if ACCEPTANCE_SECTION.fullmatch(section):
            if criterion:
                if criterion in criteria:
                    raise ValueError(f"重复验收编号：{criterion}")
                criteria[criterion] = tuple(cells[1:])
        elif cells[0] == "验收项":
            in_verification_table = "验证" in section or "验收" in section
        elif in_verification_table and criterion:
            references.add(criterion)
            if any(cell not in VERIFICATION_PLACEHOLDERS for cell in cells[1:]):
                verification.add(criterion)
    if references - criteria.keys():
        raise ValueError("验证表引用了未知验收项：" + ", ".join(sorted(references - criteria.keys())))
    return criteria, verification


def read_design(path, *, review=False, lines=None):
    if lines is None:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError(f"{path}: 缺少需求元数据")
    metadata = {}
    for line in lines[1:lines.index("---", 1)]:
        key, separator, value = line.partition(":")
        if not separator or key in metadata:
            raise ValueError(f"{path}: 元数据格式有误：{line}")
        try:
            metadata[key] = json.loads(value.strip())
        except ValueError as error:
            raise ValueError(f"{path}: {key} 应使用 JSON 格式的值") from error
    title = metadata.get("title")
    if not isinstance(title, str) or not title.strip() or len(title.splitlines()) != 1:
        raise ValueError(f"{path}: title 应为单行字符串")
    for field in RELATIONS:
        references = metadata.setdefault(field, [])
        if not isinstance(references, list) or any(not isinstance(name, str) for name in references):
            raise ValueError(f"{path}: {field} 应为目录名列表")
        if len(references) != len(set(references)):
            raise ValueError(f"{path}: {field} 含重复引用")
    try:
        criteria, verification = acceptance_data(lines, numbered="requirement_id" in metadata)
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from error
    metadata["tasks"], metadata["task_notes"], metadata["body"] = read_tasks(
        path.with_name("tasks.md"), criteria.keys())
    ids.check_owner(path.parent.name, metadata, criteria)
    if review:
        metadata["criteria"] = criteria
        metadata["coverage_warnings"] = review_coverage(criteria.keys(), verification, metadata["tasks"])
    return metadata


def read_tasks(path, acceptance_ids):
    if not path.is_file():
        return None, [], []
    lines = list(visible_lines(path.read_text(encoding="utf-8-sig").splitlines()))
    rows = [table_cells(line) for line in lines]
    header = table_cells(TASK_HEADER)
    headers = [index for index, cells in enumerate(rows) if cells == header]
    if not headers:
        raise ValueError(f"{path}: 应包含一份标准任务表。请使用表头 {TASK_HEADER}")

    errors = []

    def report(index, message):
        errors.append((index, message))

    def is_separator(cells):
        return cells is not None and len(cells) == 6 and all(
            re.fullmatch(r":?-{3,}:?", cell) for cell in cells
        )

    table_rows = set()
    for start in headers:
        if start != headers[0]:
            report(
                start,
                f"应包含一份标准任务表。把此表的任务并入第 {headers[0] + 1} 行开始的任务表，"
                "删除重复表头和分隔行，确保任务行连续排列",
            )
        separator = rows[start + 1] if start + 1 < len(rows) else None
        first_row = start + 2
        if not is_separator(separator):
            if first_row < len(rows) and is_separator(rows[first_row]):
                report(first_row, "分隔行须紧跟表头，请移除两行之间的空行或其他内容")
                first_row += 1
            else:
                report(start, "缺少任务表分隔行。表头下一行填写六列分隔符，如 |---|---|---|---|---|---|")
                if separator and ids.TASK.fullmatch(separator[0]):
                    first_row -= 1
        for index in range(first_row, len(rows)):
            if rows[index] is None or rows[index] == header:
                break
            table_rows.add(index)

    tasks = []
    seen = set()
    for index, cells in enumerate(rows):
        if index not in table_rows:
            if not cells or not ids.TASK.fullmatch(cells[0]):
                continue
            report(index, f"{cells[0]} 位于标准任务表之外，请移回表内并移除行间空行")
            if len(cells) != 6:
                continue
        if len(cells) != 6:
            report(index, "任务行应包含六列，请按表头对齐")
            continue
        if is_separator(cells):
            report(index, "分隔行须紧跟表头，请移除错位或重复的分隔行")
            continue
        task_id, plan, status, acceptance, result, evidence = cells
        if not ids.TASK.fullmatch(task_id):
            report(index, f"任务编号无效：{task_id!r}。请沿用本需求的编号格式，如 T000000-1（旧表 T1）")
        elif task_id in seen:
            report(index, f"重复任务编号：{task_id}。每个任务编号只应使用一次")
        else:
            seen.add(task_id)
        if plan in EMPTY_CELLS:
            report(index, f"{task_id} 缺少计划，请填写要交付的结果")
        if status not in TASK_STATES:
            report(index, f"{task_id} 的状态无效：{status!r}。状态栏只填{'、'.join(TASK_STATES)}之一")
        references = set(re.split(r"[、,，]\s*", acceptance)) if acceptance not in EMPTY_CELLS else set()
        malformed = {ref for ref in references if not ids.AC.fullmatch(ref)}
        if malformed:
            invalid = "、".join(repr(ref) for ref in sorted(malformed))
            report(index, f"{task_id} 的验收项格式无效：{invalid}。逐项填写设计中的编号，如 AC000000-1（旧表 AC-1），回归说明写入实际完成内容或证据栏")
        unknown = references - malformed - acceptance_ids
        if unknown:
            report(index, f"{task_id} 引用了未知验收项：{'、'.join(sorted(unknown))}。请核对 design.md 中的已定义编号")
        marks = list(PHASE_MARK.finditer(evidence))
        phase = None
        ambiguous = False
        if marks and marks[0].start() == 0:
            phase = marks[0][1]
            note = evidence[marks[0].end():].strip()
            if phase not in PHASES.get(status, ()):
                report(index, f"{task_id} 的【{phase}】与状态{status}不匹配，请更新或移除标记")
            elif note in EMPTY_CELLS or PHASE_MARK.match(note):
                report(index, f"{task_id} 只标一个阶段，并在标记后写下一步或条件")
            elif len(marks) > 1:
                phase, ambiguous = None, True
        elif marks and status in PHASES:
            # Older receipts can precede the marker. Never pick one of several by order.
            if len(marks) == 1 and marks[0][1] in PHASES[status]:
                phase = marks[0][1]
            else:
                ambiguous = True
        evidence_text = evidence.removeprefix(HANDOFF_MARK).strip()
        if status == "完成" and (result in EMPTY_CELLS or evidence_text in EMPTY_CELLS):
            report(index, f"{task_id} 完成时须记录实际内容和证据")
        if status == "阻塞" and evidence_text in EMPTY_CELLS:
            report(index, f"{task_id} 阻塞时须记录原因或恢复条件")
        tasks.append({
            "line": index + 1,
            "id": task_id,
            "plan": plan,
            "status": status,
            "phase": phase or UNMARKED.get(status),
            "ambiguous": ambiguous,
            "acceptance": references,
            "result": result,
            "evidence": evidence,
        })
    if errors:
        by_line = sorted(errors, key=lambda error: error[0])
        raise ValueError("\n".join(f"{path}:{index + 1}: {message}" for index, message in by_line))
    body, notes = task_body(path, lines, seen, headers[0], max(table_rows, default=headers[0] + 1))
    return tasks, notes, body


class BodyLine(NamedTuple):
    number: int
    text: str
    owner: str
    unassigned: bool


def task_body(path, lines, seen, table_start, table_end):
    # A heading may also refer to a historical or external task. Never infer a row from it.
    # Migration preserves old heading anchors. Resolve short IDs only within this table.
    aliases = {"T" + key.split("-")[1]: key for key in seen if "-" in key}
    notes = []
    body = []
    sections = []
    for number, line in enumerate(lines, 1):
        if number - 1 == table_start:
            sections.clear()
        if not line or table_start <= number - 1 <= table_end:
            continue
        heading = re.match(r"^(#{1,6})\s+(.+)", line)
        if heading:
            depth, title = len(heading[1]), heading[2]
            while sections and sections[-1][0] >= depth:
                sections.pop()
            owner, pending = sections[-1][1:] if sections else (None, False)
            match = re.match(r"(" + ids.TASK.pattern + r")(?=\s|[：:]|$)", title)
            if match:
                owner = match[1] if match[1] in seen else aliases.get(match[1])
                if not owner:
                    notes.append(f"{path}:{number}: 提示：标题中的 {match[1]} 未列入任务表，"
                                 "看板不会统计。若是本需求的任务，请更新原行或补入表内。")
            pending = pending or bool(re.search("待确认|未决|待决|待核对", title))
            sections.append((depth, owner, pending))
        owner, pending = sections[-1][1:] if sections else (None, False)
        body.append(BodyLine(number, line, owner or "", pending and not owner and not heading))
    return body, notes


def review_coverage(criteria, verification, tasks):
    if not criteria:
        return ["未识别「需求与验收」中的验收条目，请核对设计范围和表格。"]
    for task in tasks or []:
        if task["status"] != "取消":
            verification.update(task["acceptance"])
    return [
        f"{criterion} 缺少关联任务或验证安排，请补充任务、手工验证、历史证据或延期安排。"
        for criterion in sorted(criteria - verification, key=lambda value: (int(value.split("-")[-1]), value))
    ]


def review_changes(project, design, base, current):
    def git(*args):
        result = subprocess.run(["git", "-C", str(project), *args], capture_output=True)
        if result.returncode:
            raise ValueError(result.stderr.decode("utf-8", errors="replace").strip() or "无法读取 Git 基准")
        return result.stdout

    revision = git("rev-parse", "--verify", "--end-of-options", base + "^{commit}").decode().strip()
    entry = git("ls-tree", "-z", revision, "--", design.relative_to(project).as_posix())
    if not entry and git("rev-parse", "--show-prefix").rstrip(b"\r\n"):
        if not git("ls-files", "-z", "--", "."):
            raise ValueError("外层仓库未跟踪该项目的文件，无法使用该 Git 基准。请去掉 --base 检查验收覆盖。")
    previous = {}
    if entry:
        object_id = entry.split(b"\t", 1)[0].split()[2].decode()
        previous, _ = acceptance_data(git("cat-file", "blob", object_id).decode("utf-8-sig").splitlines())
    if current.get("requirement_id"):
        serial = current["requirement_id"][4:]
        previous = {key.replace("AC-", f"AC{serial}-"): v for key, v in previous.items()}
    criteria = current["criteria"]
    changes = []
    for key in sorted(previous.keys() | criteria.keys(), key=lambda k: (int(k.split("-")[-1]), k)):
        if previous.get(key) == criteria.get(key):
            continue
        old = " / ".join(previous[key]) if key in previous else "（基准无此项）"
        new = " / ".join(criteria[key]) if key in criteria else "（当前无此项）"
        tasks = [f"{t['id']}（{t['status']}）" for t in current["tasks"] or [] if key in t["acceptance"]]
        changes.append(f"{key}: {old} → {new}。当前关联任务：{'、'.join(tasks) or '无'}")
    return revision, changes


def load_designs(root):
    designs = {}
    errors = []
    for path in sorted(root.glob("*/design.md")):
        try:
            designs[path.parent.name] = read_design(path, review=True)
        except (ValueError, OSError) as error:
            errors.append(str(error))
    if errors:
        raise ValueError("\n".join(errors))
    ids.resolve_relations(designs)
    ids.sequence(root, designs)
    for name, metadata in designs.items():
        for field in RELATIONS:
            for reference in metadata[field]:
                if reference == name or reference not in designs:
                    raise ValueError(f"{name}: {field} 指向无效需求 {reference!r}")
    prerequisites = {
        name: [*metadata["depends_on"], *metadata["follows"]]
        for name, metadata in designs.items()
    }
    try:
        TopologicalSorter(prerequisites).prepare()
    except CycleError as error:
        raise ValueError("需求依赖或演进关系形成循环：" + " → ".join(error.args[1])) from error
    validate_archives(designs)
    return designs


def archive_issues(meta):
    tasks = meta["tasks"]
    if not tasks:
        return ["缺少任务记录，不能推断完成"]
    issues = []
    for t in tasks:
        if t["status"] not in ("完成", "取消"):
            issues.append(task_lines(t))
        elif t["evidence"].startswith(HANDOFF_MARK):
            issues.append(f"{t['id']} 仍有交接")
        elif t["status"] == "取消" and t["evidence"] in EMPTY_CELLS:
            issues.append(f"{t['id']} 取消缺少去向")
    return issues + meta["task_notes"] + meta["coverage_warnings"]


def archive_label(meta):
    target = meta.get("merged_into")
    return "已归档" + (f" → 现行入口 {target}" if target else "")


def validate_archives(designs):
    for key, meta in designs.items():
        if type(meta.get("archived", False)) is not bool:
            raise ValueError(f"{key}: archived 只接受 true 或 false")
        if meta.get("archived"):
            issues = archive_issues(meta)
            if issues:
                raise ValueError(f"{key} 不能归档：" + "；".join(issues))
        if "merged_into" in meta:
            target = meta["merged_into"]
            if (not meta.get("archived") or not isinstance(target, str)
                    or target not in designs or designs[target].get("archived")):
                raise ValueError(f"{key}: 合并必须从归档记录指向有效的现行需求")
            queue, seen = [target], set()
            while queue:
                node = queue.pop()
                if node == key:
                    raise ValueError(f"{target} 仍依赖合并来源 {key}，先核对依赖")
                if node not in seen:
                    seen.add(node)
                    queue.extend(designs[node]["depends_on"])


def task_lines(task):
    criteria = "、".join(sorted(task["acceptance"])) or "—"
    lines = [f"{task['status']} {task['id']}  {task['plan']}（{criteria}）"]
    if task.get("ambiguous"):
        lines.append("  阶段标记不明确，请核对当前阶段。")
    evidence_label = {
        "待办": "待办交接（未标阻塞）",
        "阻塞": "阻塞原因或交接",
    }.get(task["status"], "证据或交接")
    for key, label in (("result", "实际完成"), ("evidence", evidence_label)):
        if task[key] not in EMPTY_CELLS:
            lines.append(f"  {label}：{task[key]}")
    return "\n".join(lines)
