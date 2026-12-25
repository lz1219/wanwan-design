"""Validate requirement relationships and tasks, then render the Markdown board."""

import argparse
from collections import Counter, defaultdict, deque
from datetime import datetime
from graphlib import CycleError, TopologicalSorter
from itertools import zip_longest
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.parse import quote, unquote

import numbering as ids


RELATIONS = ids.FIELDS
TASK_HEADER = "| 编号 | 计划任务 | 状态 | 验收项 | 实际完成内容 | 证据或交接 |"
TASK_STATES = ("待办", "进行中", "阻塞", "完成", "取消")
EMPTY_CELLS = {"", "—", "-"}
ACCEPTANCE_SECTION = re.compile(r"^##\s+(?:\d+\.\s*)?需求与验收\s*$")
VERIFICATION_PLACEHOLDERS = EMPTY_CELLS | {"测试、命令或手工步骤", "实现后填写"}
BOARD_START = "<!-- wanwan:board -->"
BOARD_END = "<!-- /wanwan:board -->"
OLD_MARKERS = ("<!-- ai-workflow:board -->", "<!-- /ai-workflow:board -->")
BOARD_SOURCE = "由各需求的 `design.md` 和 `tasks.md` 生成。"
BOARD_HEADER = "| 需求 | 当前任务 | 已完成增量 | 前置需求 | 演进自 | 相关 |"
ACTIVE_LIMIT = 5
PHASES = {
    "进行中": ("缺陷", "开发中", "待验证", "待业务验收", "待发布"),
    "待办": ("近期", "后置"),
}
PHASE_NAMES = tuple(name for group in PHASES.values() for name in group)
UNMARKED = {"进行中": "未分类", "待办": "未排期"}
PHASE_LIMIT = 2
HANDOFF_MARK = "【交接】"
HANDOFF_LIMIT = 3
SEARCH_LIMIT = 8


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
    metadata["tasks"], metadata["task_notes"] = read_tasks(path.with_name("tasks.md"), criteria.keys())
    ids.check_owner(path.parent.name, metadata, criteria)
    if review:
        metadata["criteria"] = criteria
        metadata["coverage_warnings"] = review_coverage(criteria.keys(), verification, metadata["tasks"])
    return metadata


def read_tasks(path, acceptance_ids):
    if not path.is_file():
        return None, []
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
        phase = next((p for p in PHASE_NAMES if evidence.startswith(f"【{p}】")), None)
        if phase:
            note = evidence.removeprefix(f"【{phase}】").strip()
            if phase not in PHASES.get(status, ()):
                report(index, f"{task_id} 的【{phase}】与状态{status}不匹配，请更新或移除标记")
            elif note in EMPTY_CELLS or any(note.startswith(f"【{p}】") for p in PHASE_NAMES):
                report(index, f"{task_id} 只标一个阶段，并在标记后写下一步或条件")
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
            "acceptance": references,
            "result": result,
            "evidence": evidence,
        })
    if errors:
        by_line = sorted(errors, key=lambda error: error[0])
        raise ValueError("\n".join(f"{path}:{index + 1}: {message}" for index, message in by_line))
    # A heading may also refer to a historical or external task. Never infer a row from it.
    notes = []
    for number, line in enumerate(lines, 1):
        match = re.match(r"^#{1,6}\s+(" + ids.TASK.pattern + r")(?=\s|[：:]|$)", line)
        if match and match[1] not in seen:
            notes.append(f"{path}:{number}: 提示：标题中的 {match[1]} 未列入任务表，"
                         "看板不会统计。若是本需求的任务，请更新原行或补入表内。")
    return tasks, notes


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


def table_text(value):
    title = value.replace(r"\|", "|").replace("\\", "\\\\")
    for character in "[]|":
        title = title.replace(character, "\\" + character)
    return title


def design_link(name, designs):
    prefix = designs[name].get("requirement_id", "")
    prefix = prefix + " " if prefix else ""
    return f"[{prefix}{table_text(designs[name]['title'])}]({quote(name, safe='')}/design.md)"


def current_status(tasks):
    if tasks is None:
        return "待建任务"
    counts = Counter(task["status"] for task in tasks)
    return "，".join(
        f"{status} {counts[status]}" for status in ("进行中", "阻塞", "待办") if counts[status]
    ) or "暂无未完任务"


def task_summary(name, tasks):
    current = current_status(tasks)
    if tasks is None:
        return current, "—"
    task_link = f"[{current}]({quote(name, safe='')}/tasks.md)"
    completed = [task for task in reversed(tasks) if task["status"] == "完成"]
    results = [
        f"{task['id']} {table_text(task['result'])}" for task in completed[:3]
    ]
    if len(completed) > len(results):
        results.append(f"另 {len(completed) - len(results)} 项见任务记录")
    return task_link, "；".join(results) or "—"


def search_candidate(path, match, *, exact_id):
    """Return one bounded location per requirement, joining ACs only within it."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    design = read_design(path, lines=lines)
    name = path.parent.name
    criteria = {}
    location = None
    in_acceptance = False
    for number, line in enumerate(visible_lines(lines), 1):
        if re.match(r"^#{1,2}\s", line):
            in_acceptance = bool(ACCEPTANCE_SECTION.fullmatch(line))
        hit = match(line)
        if not hit:
            continue
        cells = table_cells(line) if in_acceptance else None
        is_ac = cells and ids.AC.fullmatch(cells[0])
        start = max(0, hit.start() - 45)
        snippet = ("…" if start else "") + line[start:start + 140]
        if start + 140 < len(line):
            snippet += "…"
        source = f"design.md:{number}  {snippet}"
        if is_ac:
            criteria[cells[0]] = source
        elif location is None:
            location = source
    if not location and (match(name) or match(design["title"])):
        location = "design.md:1"

    pending = []
    history = None
    linked_source = None
    for task in design["tasks"] or []:
        refs = task["acceptance"]
        linked = criteria.keys() & refs
        if not linked and not any(match(s) for s in (
            task["id"], task["plan"], task["result"], task["evidence"], *refs
        )):
            continue
        label = "、".join(sorted(refs)) or "—"
        text = (f"tasks.md:{task['line']}  {task['status']} {task['id']}（{label}）"
                f"{task['plan']} | {task['result']} | {task['evidence']}")
        if len(text) > 220:
            text = text[:219] + "…"
        if task["status"] in ("完成", "取消"):
            history = history or text
        else:
            if linked and not linked_source:
                linked_source = criteria[min(linked)]
            pending.append(text)
    source = linked_source or next(iter(criteria.values()), location)
    if not (source or history or pending):
        return None
    result = [f"docs/design/{name} · {design['title'][:100]}"]
    if design.get("archived"):
        result.append(archive_label(design))
    if source:
        result.append(source)
    if history and not pending:
        result.append(history)
    result.extend(pending[:2])
    if len(pending) > 2:
        result.append(f"另有 {len(pending) - 2} 项未完匹配，见 --open {name}")
    # A historical hit may share its design with a current defect. Keep direct hits first.
    defect = None
    if not exact_id and not pending and not design.get("archived"):
        defect = next((t for t in design["tasks"] or [] if t["phase"] == "缺陷"), None)
        if defect:
            result.append(f"同需求未直接命中的缺陷（需核对范围） tasks.md:{defect['line']} "
                          f"{defect['id']} {preview(defect['plan'])}")
    rank = (bool(design.get("archived")), not pending, not defect, not criteria, not source)
    return rank, name, "\n  ".join(result)


def search_designs(root, query):
    if not root.is_dir():
        raise ValueError(f"未找到需求根目录：{root}")
    keyword = re.escape(query)
    exact_id = any(p.fullmatch(query.upper()) for p in (ids.REQ, ids.AC, ids.TASK))
    if exact_id:
        keyword = rf"(?<![A-Za-z0-9]){keyword}(?![A-Za-z0-9])"
    match = re.compile(keyword, re.IGNORECASE).search
    hits, errors = [], []
    for path in sorted(root.glob("*/design.md")):
        try:
            candidate = search_candidate(path, match, exact_id=exact_id)
        except (OSError, ValueError) as error:
            errors.append(f"{path.parent.name}：{error}")
            continue
        if candidate:
            hits.append(candidate)
    if hits:
        more = f"，仅显示前 {SEARCH_LIMIT} 个，请缩小关键词" if len(hits) > SEARCH_LIMIT else ""
        print(f"匹配 {len(hits)} 个需求{more}。候选需核对适用范围。")
        for _, _, result in sorted(hits)[:SEARCH_LIMIT]:
            print(result)
    else:
        print("已读取的需求未命中，请核对同义词、专题页或其他项目记录。")
    if errors:
        print(f"检索不完整，{len(errors)} 个需求读取失败：", *errors[:3], sep="\n", file=sys.stderr)
        return 1
    return 0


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


def audit(designs):
    lines = ["结构候选不证明已验收或发布。核对签认、版本、未决事项和恢复依据。"]
    sources = defaultdict(list)
    for key, record in designs.items():
        if record.get("merged_into"):
            sources[record["merged_into"]].append(key)
    for name, meta in designs.items():
        if meta.get("archived"):
            status = archive_label(meta)
        else:
            issues = archive_issues(meta)
            status = ("保留 · " + "；".join(issues[:3]) + f"（共 {len(issues)} 项）" if issues else "收尾候选")
            owners = sources[name]
            if owners:
                status = "现行入口，归档前先处理来源 " + "、".join(owners) + (" · " + status if issues else "")
        lines.append(f"{name}  {status}")
    return "\n".join(lines)


def reference_hits(root, name, rid=None):
    """Literal directory references in project Markdown, not a full link parser."""
    for folder in (root.parent, root.parent.parent):
        paths = folder.rglob("*.md") if folder == root.parent else folder.glob("*.md")
        for path in sorted(paths):
            if root / name in path.parents or path.is_symlink():
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
                if name in unquote(line) or (rid and rid in unquote(line)):
                    yield f"{path.relative_to(root.parent.parent).as_posix()}:{n}"


def lifecycle_preview(root, designs, name, target):
    if name not in designs or target == name or (target is not None and target not in designs):
        raise ValueError("请指定已有且不同的需求目录")
    source = designs[name]
    lines = [impact(designs, name), "引用线索（根目录与 docs 的 Markdown 字面匹配，含生成索引，需人工核实）"]
    lines.extend(reference_hits(root, name, source.get("requirement_id")))
    if source.get("archived"):
        lines.append(archive_label(source))
    if target is not None:
        other = designs[target]
        lines.append(f"合并方向 {name} → {target}。同号不代表同义，保留原编号、对应关系与证据。")
        for label, left, right in (
            ("验收", source["criteria"], other["criteria"]),
            ("任务", {t["id"] for t in source["tasks"] or []}, {t["id"] for t in other["tasks"] or []}),
        ):
            pairs = [f"{name}/{key} ↔ {target}/{key}" for key in sorted(set(left) & set(right))]
            lines.append(f"{label}重号：" + ("、".join(pairs) or "无"))
        lines.append(impact(designs, target))
        lines.append(open_tasks(target, other))
    try:
        validate_archives(archive_plan(designs, name, target))
        lines.append("收尾候选，仍需核对验收、发布及未决事项。")
    except ValueError as error:
        lines.append(f"暂不能归档：{error}")
    lines.append("仅预览。还需检查代码、外部引用、受控原件与恢复版本。")
    return "\n".join(lines)


def archive_plan(designs, name, target):
    if name not in designs or designs[name].get("archived"):
        raise ValueError("来源必须是未归档的已有需求")
    updated = dict(designs[name], archived=True)
    if target is not None:
        updated["merged_into"] = target
    return {**designs, name: updated}


def set_archive(root, name, restore, target):
    path = next((p for p in root.glob("*/design.md") if p.parent.name == name), None)
    if not path:
        raise ValueError(f"未找到需求目录：{name}")
    for item in (root.parent, root, path.parent, path):
        if item.is_symlink() or getattr(item.lstat(), "st_file_attributes", 0) & 0x400:
            raise ValueError(f"不写入链接路径：{item}")
    original = path.read_bytes()
    if restore:
        if read_design(path).get("archived") is not True:
            raise ValueError("只恢复已归档需求")
    else:
        designs = load_designs(root)
        validate_archives(archive_plan(designs, name, target))
        if target:
            target = designs[target].get("requirement_id", target)
    text = original.decode("utf-8-sig")
    lines = text.splitlines(keepends=True)
    end = next(i for i, line in enumerate(lines) if i and line.rstrip("\r\n") == "---")
    header = [line for line in lines[:end] if not line.startswith(("archived:", "merged_into:"))]
    if not restore:
        nl = "\r\n" if lines[0].endswith("\r\n") else "\n"
        header.append("archived: true" + nl)
        if target is not None:
            header.append("merged_into: " + json.dumps(target, ensure_ascii=False) + nl)
    encoding = "utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8"
    replace_file(path, original, "".join(header + lines[end:]).encode(encoding))
    print(f"{name} 已{'恢复' if restore else '原地归档'}。仅修改元数据，已启用看板时运行 --write 和 --check。")


def impact(designs, name):
    """Trace consumers breadth first. Neither provenance nor relatedness propagates."""
    consumers = defaultdict(list)
    for key, metadata in designs.items():
        for parent in metadata["depends_on"]:
            consumers[parent].append(key)
    origin = designs[name]
    lines = [f"{name} · 仅按已登记关系列出复核范围，实际影响需核对代码和契约。"]

    def describe(label, key, via=""):
        lines.append(f"{label}  docs/design/{key}/design.md  {designs[key]['title']}{via}")

    queue = deque([name])
    seen = {name}
    downstream = []
    while queue:
        parent = queue.popleft()
        for child in consumers[parent]:
            if child in seen:
                continue
            seen.add(child)
            queue.append(child)
            downstream.append(child)
    for child in downstream:
        parents = designs[child]["depends_on"]
        if name in parents:
            describe("直接依赖", child)
        else:
            via = "、".join(k for k in parents if k in seen)
            describe("间接依赖", child, f"（经 {via}）")
    if len(seen) == 1:
        lines.append("未登记下游依赖。")
    for key in origin["depends_on"]:
        describe("自身前置", key)
    for key in origin["follows"]:
        describe("演进自", key)
    for key, metadata in designs.items():
        if name in metadata["follows"]:
            describe("后续演进", key)
        if key in origin["related"] or name in metadata["related"]:
            describe("关联", key)
    return "\n".join(lines)


def task_lines(task):
    criteria = "、".join(sorted(task["acceptance"])) or "—"
    lines = [f"{task['status']} {task['id']}  {task['plan']}（{criteria}）"]
    evidence_label = {
        "待办": "待办交接（未标阻塞）",
        "阻塞": "阻塞原因或交接",
    }.get(task["status"], "证据或交接")
    for key, label in (("result", "实际完成"), ("evidence", evidence_label)):
        if task[key] not in EMPTY_CELLS:
            lines.append(f"  {label}：{task[key]}")
    return "\n".join(lines)


def open_tasks(name, metadata):
    """Read-only console view. Keep original task IDs and source line numbers."""
    lines = [f"{metadata['title']} · docs/design/{name}/tasks.md"]
    tasks = metadata["tasks"]
    if metadata.get("archived"):
        return "\n".join(lines + [archive_label(metadata)])
    if tasks is None:
        return "\n".join(lines + ["待建任务"])
    for status in ("阻塞", "进行中", "待办"):
        for task in tasks:
            if task["status"] != status:
                continue
            lines.append(f"L{task['line']}  {task_lines(task)}")
    if len(lines) == 1:
        lines.append("暂无未完任务。发布条件需另行核对。")
    return "\n".join(lines)


def phase_view(designs, phase):
    lines = []
    for name, metadata in designs.items():
        for task in metadata["tasks"] or []:
            if task["phase"] == phase:
                lines.append(f"docs/design/{name}/tasks.md:{task['line']}  {task_lines(task)}")
    return "\n".join([f"{phase} {len(lines)} 项", *lines])


def sample_tasks(designs, status, phase=None, seen=()):
    """Take at most one task per requirement per round, in source order."""
    groups = []
    for name, metadata in designs.items():
        tasks = [task for task in metadata["tasks"] or []
                 if task["status"] == status and (phase is None or task["phase"] == phase)]
        if tasks:
            groups.append((name, tasks))
    if seen:
        groups.sort(key=lambda group: group[0] in seen)
    sample = []
    for offset in range(ACTIVE_LIMIT):
        for name, tasks in groups:
            if offset >= len(tasks):
                continue
            sample.append((name, tasks[offset]))
            if len(sample) == ACTIVE_LIMIT:
                return sample
    return sample


def phase_samples(scope):
    """Prefer requirements that did not lead an earlier phase."""
    seen = set()
    for status, phases in PHASES.items():
        for phase in (*phases, UNMARKED[status]):
            if phase == "后置":
                continue
            sample = sample_tasks(scope, status, phase, seen)
            if sample:
                seen.add(sample[0][0])
                yield status, phase, sample


def next_candidates(scope):
    groups = defaultdict(list)
    for status, _, sample in phase_samples(scope):
        groups[status].append(sample)
    return [item for status in PHASES for turn in zip_longest(*groups[status])
            for item in turn if item is not None][:ACTIVE_LIMIT]


def handoff_lines(name, tasks):
    """Keep the original task as the only source of historical evidence."""
    completed = [t for t in tasks if t["status"] == "完成"]
    marked = [t for t in completed if t["evidence"].startswith(HANDOFF_MARK)]
    if marked:
        selected = marked[-HANDOFF_LIMIT:]
        label = "按表序展示标记项"
    elif completed and all(t["status"] in ("完成", "取消") for t in tasks):
        selected = completed[-1:]
        label = "表中最后一条完成记录"
    else:
        return []
    lines = [f"历史交接（{label}，不代表当前验收通过）"]
    for task in selected:
        lines.append(f"docs/design/{name}/tasks.md:{task['line']}  {task_lines(task)}")
    if len(marked) > len(selected):
        lines.append(f"另有 {len(marked) - len(selected)} 项，请在原任务表查找 {HANDOFF_MARK}。")
    return lines


def link_labels(text):
    """Keep the label when quoting Markdown away from its source directory."""
    return re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)


def handoff_intro(root, name):
    """Quote the authored preamble, excluding generated content and task rows."""
    path = root / name / "tasks.md" if name else root / "README.md"
    if not path.is_file():
        return []
    label = "任务交接" if name else "项目看板"
    header = table_cells(TASK_HEADER)
    lines = []
    remaining = 900
    for line in visible_lines(path.read_text(encoding="utf-8-sig").splitlines()):
        if line in (BOARD_START, BOARD_END, BOARD_SOURCE, *OLD_MARKERS) or table_cells(line) == header:
            break
        if not line or line.startswith("# "):
            continue
        line = link_labels(line)
        if len(line) > remaining:
            if not lines:
                lines.append(line[:remaining])
            lines.append("…（截断，详见原文）")
            break
        lines.append(line)
        remaining -= len(line) + 1
    if not lines:
        return []
    source = path.relative_to(root).as_posix()
    return [f"{label}摘录 · docs/design/{source}（请核对适用版本）", *lines, ""]


def next_tasks(designs, name, root):
    if name and designs[name].get("archived"):
        return open_tasks(name, designs[name])
    scope = {name: designs[name]} if name else live_designs(designs)
    lines = handoff_intro(root, name)
    hint = "用 --open 查看全部未完任务。" if name else "用 --next 需求目录名 核对交接和证据。"
    lines.append("接手候选 · 任务抽样不代表优先级。" + hint)
    counts = Counter(t["status"] for d in scope.values() for t in d["tasks"] or [])
    missing = [k for k, d in scope.items() if d["tasks"] is None]
    if missing:
        lines.append(f"待建任务 {len(missing)} 项（最多列五项）：{'、'.join(missing[:ACTIVE_LIMIT])}")
    if not name:
        lines.extend(handoff_summary(scope))
    candidates = next_candidates(scope)
    deferred = sum(t["phase"] == "后置" for d in scope.values() for t in d["tasks"] or [])
    if deferred:
        lines.append(f"后置 {deferred} 项，未列入候选。用 --phase 后置 查看项目清单。")
    blocked = sample_tasks(scope, "阻塞")
    prerequisites = {}
    for label, items, total in (
        ("候选", candidates, counts["进行中"] + counts["待办"] - deferred),
        ("阻塞", blocked, counts["阻塞"]),
    ):
        if not items:
            lines.append(f"暂无{label}任务。")
            continue
        summary = f"共 {total} 项，展示 {len(items)} 项" if total > len(items) else str(total)
        lines.append(f"{label}任务（{summary}）")
        for key, task in items:
            if not name and label == "候选":
                phase = task["phase"] or task["status"]
                detail = f"{task['status']} {task['id']}  {preview(task['plan'])}（{phase}）"
            else:
                detail = task_lines(task)
            lines.append(f"docs/design/{key}/tasks.md:{task['line']}  {detail}")
            if designs[key]["depends_on"]:
                prerequisites[key] = designs[key]["depends_on"]
        if total > len(items):
            lines.append(f"另有 {total - len(items)} 项{label}任务，按需求用 --open 查看。")
    if prerequisites:
        lines.append("需求级前置（单项任务是否受影响须另行核对）")
        for key, parents in prerequisites.items():
            for parent in parents:
                current = (archive_label(designs[parent]) if designs[parent].get("archived")
                           else current_status(designs[parent]["tasks"]))
                lines.append(f"  核对 {key} 的前置 {parent}：{current}")
    if name:
        lines.extend(handoff_lines(name, designs[name]["tasks"] or []))
    return "\n".join(lines)


def task_item(name, metadata, task, *, compact=False):
    label = table_text(f"{metadata['title']} / {task['id']}")
    plan = preview(task["plan"]) if compact else table_text(task["plan"])
    return f"- [{label}]({quote(name, safe='')}/tasks.md) {plan}"


def preview(text, limit=54):
    text = link_labels(text).replace("`", "")
    return table_text(text if len(text) <= limit else text[:limit] + "…")


def phase_rows(designs, counts):
    rows = ["", "## 下一步", "", f"每组最多 {PHASE_LIMIT} 项。用 `--phase 阶段名` 查完整交接。"]
    for _, phase, sample in phase_samples(designs):
        if phase == "未排期":
            continue
        rows.extend(["", f"### {phase} {counts[phase]}", ""])
        for key, task in sample[:PHASE_LIMIT]:
            item = task_item(key, designs[key], task, compact=True)
            note = task["evidence"].removeprefix(f"【{phase}】").strip()
            if note not in EMPTY_CELLS:
                item += " — " + preview(note)
            rows.append(item)
    backlog = [f"{p} {counts[p]}" for p in ("后置", "未排期") if counts[p]]
    if backlog:
        rows.extend(["", " · ".join(backlog) + "，详见需求索引。"])
    return rows


def live_designs(designs):
    return {k: m for k, m in designs.items() if not m.get("archived")}


def handoff_summary(designs):
    marked = [(name, t) for name, meta in designs.items() for t in meta["tasks"] or []
              if t["status"] == "完成" and t["evidence"].startswith(HANDOFF_MARK)]
    if not marked:
        return []
    lines = [f"仍需交接 {len(marked)} 项（最多列五项，按需求用 --next 核对）"]
    for key, task in marked[:ACTIVE_LIMIT]:
        note = task["evidence"].removeprefix(HANDOFF_MARK).strip()
        lines.append(f"- {key} / {task['id']}  {preview(note)}")
    return lines


def render_board(designs, has_overview):
    all_designs = designs
    designs = live_designs(all_designs)
    archived = len(all_designs) - len(designs)
    rows = [
        "# 需求看板",
        "",
        BOARD_SOURCE,
        "",
    ]
    if has_overview:
        rows.extend(["业务背景见 [项目概览](../project.md)。", ""])
    counts = Counter()
    phases = Counter()
    blockers = []
    index = [
        BOARD_HEADER,
        "|---|---|---|---|---|---|",
    ]
    for name, metadata in designs.items():
        current, results = task_summary(name, metadata["tasks"])
        cells = [design_link(name, designs), current, results]
        for references in (metadata["depends_on"], metadata["follows"], metadata["related"]):
            cells.append("、".join(design_link(key, all_designs) for key in references) or "—")
        index.append("| " + " | ".join(cells) + " |")
        for task in metadata["tasks"] or []:
            status = task["status"]
            counts[status] += 1
            if task["phase"]:
                phases[task["phase"]] += 1
            if status == "阻塞":
                blockers.append(f"{task_item(name, metadata, task)} — {table_text(task['evidence'])}")
    if archived:
        rows.extend([f"已归档 {archived} 个需求，不计入下方统计。用 `--audit` 查看原路径与合并去向。", ""])
    if not designs and archived:
        return "\n".join(rows + ["暂无未归档需求。"]) + "\n"
    if not designs:
        return "\n".join(rows + ["暂无需求。"]) + "\n"
    stats = " · ".join(f"{state} {counts[state]}" for state in TASK_STATES)
    rows.append(f"**{len(designs)} 个需求 · {sum(counts.values())} 条任务**　{stats}")
    missing = sum(meta["tasks"] is None for meta in designs.values())
    if missing:
        rows.extend(["", f"其中 {missing} 个需求待建任务。"])
    if blockers:
        rows.extend(["", "## 阻塞任务", "", *blockers])
    if archived:  # Keep existing boards byte-compatible until the first archive.
        reminders = handoff_summary(designs)
        if reminders:
            rows.extend(["", "## " + reminders[0], "", *reminders[1:]])
    focus = "进行中" if counts["进行中"] else "待办"
    if any(phases[p] for p in PHASE_NAMES):
        rows.extend(phase_rows(designs, phases))
    elif counts[focus]:
        sample = [task_item(key, designs[key], task) for key, task in sample_tasks(designs, focus)]
        rows.extend(["", f"## {focus}（按需求轮流展示）", "", *sample])
        remaining = counts[focus] - len(sample)
        if remaining:
            rows.extend(["", f"另有 {remaining} 项{focus}，展开索引查看各需求的任务记录。"])
    label = "未归档需求" if archived else "全部需求"
    rows.extend(["", "<details>", f"<summary>{label}、已完成增量与依赖</summary>", "",
                 *index, "", "</details>"])
    return "\n".join(rows) + "\n"


def legacy_board(text):
    """Recognize the previous generator's layout, including a stale task list."""
    lines = text.splitlines()
    if lines[:4] != ["# 需求看板", "", BOARD_SOURCE, ""]:
        return False
    lines = lines[4:]
    if lines[:2] == ["业务背景见 [项目概览](../project.md)。", ""]:
        lines = lines[2:]
    if lines[:2] != [BOARD_HEADER, "|---|---|---|---|---|---|"]:
        return False
    index = 2
    while index < len(lines):
        cells = table_cells(lines[index])
        if not cells or len(cells) != 6:
            break
        if not (cells[0] == "暂无需求" or re.fullmatch(r"\[.+\]\([^)]+/design\.md\)", cells[0])):
            return False
        index += 1
    rest = lines[index:]
    return index > 2 and (not rest or (
        rest[:3] == ["", "## 阻塞任务", ""] and len(rest) > 3
        and all(re.fullmatch(r"- \[.+ / T\d+\]\([^)]+/tasks\.md\) .+ — .+", line) for line in rest[3:])
    ))


def board_document(original, content):
    """Replace only the opted-in region, preserving surrounding bytes."""
    bom = b"\xef\xbb\xbf" if original and original.startswith(b"\xef\xbb\xbf") else b""
    text = (original or b"").decode("utf-8-sig")
    lines = text.splitlines(keepends=True)
    markers = [(i, line) for i, line in enumerate(visible_lines(lines))
               if line in (BOARD_START, BOARD_END, *OLD_MARKERS) and lines[i].rstrip("\r\n") == line]
    title, body = content.split("\n\n", 1)
    if markers:
        if tuple(line for _, line in markers) not in ((BOARD_START, BOARD_END), OLD_MARKERS):
            raise ValueError("看板生成区标记缺失、重复或顺序有误，请保留一对独立成行的标记")
        start, end = (i for i, _ in markers)
        newline = "\r\n" if lines[start].endswith("\r\n") else "\n"
        document = "".join(lines[:start + 1]) + body.replace("\n", newline) + "".join(lines[end:])
    else:
        if original is not None and not legacy_board(text):
            raise ValueError(f"已有需求索引。接入自动看板时，在选定位置分别加入 {BOARD_START} 和 {BOARD_END}")
        newline = "\r\n" if "\r\n" in text else "\n"
        document = f"{title}\n\n{BOARD_START}\n{body}{BOARD_END}\n".replace("\n", newline)
    return bom + document.encode("utf-8")


def replace_file(path, original, updated):
    path.parent.mkdir(parents=True, exist_ok=True)
    if original is None:
        with path.open("xb") as output:
            output.write(updated)
        return
    path = path.resolve()
    with NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
    try:
        temporary.write_bytes(updated)
        shutil.copymode(path, temporary)
        if path.read_bytes() != original:
            raise ValueError(f"{path}: 写入期间文件发生变化，请重新读取原文件")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def qualify(text, serial, *, tasks=False):
    """Rewrite only identifier columns, never prose, examples or signed evidence."""
    from_lines = text.splitlines(keepends=True)
    section = ""
    verify = False
    for i, line in enumerate(visible_lines(from_lines)):
        if re.match(r"^#{1,2}\s", line):
            section = line
            verify = False
        if not line.startswith("|"):
            verify = False
            continue
        columns = re.split(r"(?<!\\)\|", from_lines[i])
        key = columns[1].strip()
        if key == "验收项":
            verify = "验证" in section or "验收" in section
        if tasks and re.fullmatch(r"T[1-9]\d*", key):
            columns[1] = columns[1].replace("T", f"T{serial}-")
            columns[4] = columns[4].replace("AC-", f"AC{serial}-")
        elif not tasks and (verify or ACCEPTANCE_SECTION.fullmatch(section)) and re.fullmatch(r"AC-\d+", key):
            columns[1] = columns[1].replace("AC-", f"AC{serial}-")
        else:
            continue
        from_lines[i] = "|".join(columns)
    return "".join(from_lines)


def new_requirement(root, name, rid=None, source=None):
    if rid:
        title = name
        name = f"{rid}-{title}"
    else:  # Compatibility for older project instructions.
        match = re.fullmatch(r'Req-([0-9]{8})-([^<>:"/\\|?*\x00-\x1f]+)', name)
        if not match or not match[2].strip() or name.endswith((" ", ".")):
            raise ValueError("请输入单个需求目录名 Req-YYYYMMDD-需求名称")
        datetime.strptime(match[1], "%Y%m%d")
        title = match[2].strip()
    target = root / name
    if target.exists() or target.is_symlink():
        raise ValueError(f"需求目录已存在，请核对原设计和任务：{target}")
    assets = Path(__file__).resolve().parents[1] / "assets"
    design = (assets / "design.md").read_text(encoding="utf-8")
    design = design.replace('"需求名称"', json.dumps(title, ensure_ascii=False), 1)
    design = design.replace("# 需求名称", "# " + title, 1)
    tasks = (assets / "tasks.md").read_bytes()
    if rid:
        design = add_id(design, rid)
        if source:
            design = design.replace("follows: []", "follows: " + json.dumps([source], ensure_ascii=False), 1)
        tasks = qualify(tasks.decode(), rid[4:], tasks=True).encode()
    root.mkdir(parents=True, exist_ok=True)
    # Publish the pair together. Board discovery only sees direct children.
    with TemporaryDirectory(dir=root) as staging:
        pair = Path(staging) / name
        pair.mkdir()
        (pair / "design.md").write_bytes(design.encode("utf-8"))
        (pair / "tasks.md").write_bytes(tasks)
        read_design(pair / "design.md")
        pair.rename(target)
    print(f"已创建 {target} 下的 design.md 和 tasks.md。请填写实际验收场景与任务，替换占位内容。")


def add_id(text, rid):
    nl = "\r\n" if text.startswith("---\r\n") else "\n"
    text = text.replace("---" + nl, "---" + nl + f'requirement_id: "{rid}"' + nl, 1)
    return qualify(text, rid[4:])


def create(root, title, source):
    if (not re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f]+', title) or title != title.strip()
            or title.endswith(".") or not title or title.startswith("REQ-")):
        raise ValueError("只填写单行需求名称，不带编号、路径或首尾空格")
    designs = load_designs(root)
    if source is not None:
        name = ids.index(designs).get(source, source)
        if name not in designs:
            raise ValueError(f"未找到拆分来源：{source}")
        source = designs[name].get("requirement_id", name)
    state = ids.sequence(root, designs)
    rid = f"REQ-{state[2]:06d}"
    if rid in designs:
        raise ValueError(f"旧目录名 {rid} 与新编号冲突，请先核对目录引用")
    # A crash may leave a gap. Never give the same ID to a second requirement.
    ids.reserve(state, 1, replace_file)
    new_requirement(root, title, rid, source)


def migrate(root, apply):
    designs = load_designs(root)
    state = ids.sequence(root, designs)
    pending = [name for name, meta in designs.items() if not meta.get("requirement_id")]
    if not pending:
        print("无需迁移。")
        return
    changes = {}
    for offset, name in enumerate(pending):
        rid = f"REQ-{state[2] + offset:06d}"
        if rid in designs:
            raise ValueError(f"旧目录名 {rid} 与新编号冲突，请先核对目录引用")
        print(f"{name} → {rid}")
        folder = root / name
        for path in (root.parent, root, folder, folder / "design.md", folder / "tasks.md"):
            ids.safe_path(path)
        for filename in ("design.md", "tasks.md"):
            path = folder / filename
            if not path.exists():
                continue
            old = path.read_bytes()
            encoding = "utf-8-sig" if old.startswith(b"\xef\xbb\xbf") else "utf-8"
            text = old.decode(encoding)
            new = add_id(text, rid) if filename == "design.md" else qualify(text, rid[4:], tasks=True)
            if new != text:
                changes[path] = old, new.encode(encoding)
    # Validate the transformed tables before publishing any of the batch.
    with TemporaryDirectory() as temp:
        for name in pending:
            folder = Path(temp) / name
            folder.mkdir()
            for filename in ("design.md", "tasks.md"):
                path = root / name / filename
                if path.exists():
                    (folder / filename).write_bytes(changes[path][1] if path in changes else path.read_bytes())
            read_design(folder / "design.md", review=True)
    if not apply:
        print("仅预览。保留原目录、正文和证据，更新设计头与表格编号。核对受控文件后用 --migrate-ids --apply。")
        return
    ids.reserve(state, len(pending), replace_file)
    written = []
    try:
        for path, (old, new) in changes.items():
            replace_file(path, old, new)
            written.append(path)
        load_designs(root)
    except (ValueError, OSError):
        for path in reversed(written):
            old, new = changes[path]
            replace_file(path, new, old)
        raise
    print("原地迁移完成。核对正文和外部引用，已启用看板时运行 --write 再 --check。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd())
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--audit", action="store_true", help="只读列出收尾候选、保留原因及归档去向")
    mode.add_argument("--archive-preview", metavar="需求", help="检查收尾条件和引用")
    mode.add_argument("--merge-preview", nargs=2, metavar=("来源", "目标"), help="只读核对合并影响及编号冲突")
    mode.add_argument("--archive", metavar="需求", help="原地归档，仅修改设计元数据")
    mode.add_argument("--restore", metavar="需求", help="撤销归档标记，不撤销业务编辑")
    parser.add_argument("--merged-into", metavar="目标", help="配合 --archive 登记已经合并的现行入口")
    mode.add_argument("--create", metavar="名称", help="分配六位递增编号并创建设计和任务")
    parser.add_argument("--split-from", metavar="来源", help="配合 --create 登记拆分来源")
    mode.add_argument("--migrate-ids", action="store_true", help="预览旧需求原地编号，配合 --apply 写入")
    parser.add_argument("--apply", action="store_true", help="应用 --migrate-ids")
    mode.add_argument("--new", metavar="Req-YYYYMMDD-需求名称", help="仅兼容旧日期目录，新增请用 --create")
    mode.add_argument("--write", action="store_true", help="更新 docs/design/README.md")
    mode.add_argument("--check", action="store_true", help="检查需求关系、任务记录和看板时效")
    mode.add_argument("--open", dest="unfinished", metavar="需求目录名", help="只读查看未完任务、行号与交接")
    mode.add_argument("--phase", choices=(*PHASE_NAMES, *UNMARKED.values()),
                      help="按交接标记查看项目任务、原始行号与下一步")
    mode.add_argument("--search", metavar="关键词", help="只读检索主设计、验收和任务，返回原行号")
    mode.add_argument("--impact", metavar="需求目录名", help="按已登记关系查下游复核范围")
    mode.add_argument("--next", nargs="?", const="", metavar="需求目录名", help="只读查看接手候选、阻塞和前置，指定需求时附历史交接")
    mode.add_argument("--review", metavar="需求目录名", help="只读检查指定需求的验收覆盖，缺口输出提示")
    parser.add_argument("--base", metavar="Git版本", help="配合 --review 对比同一路径的验收条目与关联任务")
    args = parser.parse_args()
    if args.base is not None and args.review is None:
        parser.error("--base 需与 --review 同用")
    project = args.project.resolve()
    root = project / "docs" / "design"
    board = root / "README.md"
    try:
        if not project.is_dir():
            raise ValueError(f"项目目录不存在或不是目录：{project}")
        if args.merged_into is not None and args.archive is None:
            parser.error("--merged-into 只能配合 --archive")
        if args.apply and not args.migrate_ids:
            parser.error("--apply 只能配合 --migrate-ids")
        if args.split_from is not None and args.create is None:
            parser.error("--split-from 只能配合 --create")
        if args.migrate_ids and not args.apply:
            migrate(root, False)
            return 0
        if args.create is not None or args.migrate_ids:
            with ids.locked(root):
                if args.migrate_ids:
                    migrate(root, True)
                else:
                    create(root, args.create, args.split_from)
            return 0
        fields = ("archive", "restore", "merged_into", "review", "unfinished", "impact", "next", "archive_preview")
        if args.merge_preview or any(ids.REQ.fullmatch(getattr(args, f) or "") for f in fields):
            lookup = ids.index(load_designs(root))
            for field in fields:
                value = getattr(args, field)
                setattr(args, field, lookup.get(value, value))
            if args.merge_preview:
                args.merge_preview = [lookup.get(v, v) for v in args.merge_preview]
        if args.archive is not None or args.restore is not None:
            set_archive(root, args.restore if args.restore is not None else args.archive,
                        args.restore is not None, args.merged_into)
            return 0
        if args.new is not None:
            new_requirement(root, args.new)
            return 0
        if args.search is not None:
            if not args.search.strip():
                parser.error("--search 需要非空关键词")
            sys.stdout.reconfigure(encoding="utf-8")
            return search_designs(root, args.search.strip())
        selected = args.review if args.review is not None else args.unfinished
        if selected is not None:
            design = next(
                (path for path in root.glob("*/design.md") if path.parent.name == selected),
                None,
            )
            if design is None:
                raise ValueError(f"未找到需求目录：{selected}")
            if args.unfinished is not None:
                sys.stdout.reconfigure(encoding="utf-8")
                print(open_tasks(selected, read_design(design)))
                return 0
            current = read_design(design, review=True)
            warnings = current["coverage_warnings"]
            if args.base is not None:
                revision, changes = review_changes(project, design, args.base, current)
                print(f"{args.review}: 对比 {revision[:12]} 与工作区")
                for change in changes:
                    print(change)
                print("请核对变更项的现行预期和原证据适用范围。" if changes else "同一路径的验收表条目无变化。")
            for warning in warnings:
                print(f"{args.review}: {warning}", file=sys.stderr)
            if not warnings:
                print(f"{args.review}: 验收项均已安排任务或验证；此检查不代表验收通过。")
            return 0
        designs = load_designs(root)
        if args.audit:
            print(audit(designs))
            return 0
        if args.archive_preview is not None or args.merge_preview:
            print(lifecycle_preview(root, designs, *(args.merge_preview or (args.archive_preview, None))))
            return 0
        if args.check or args.write or args.next is not None:
            for key, metadata in designs.items():
                if not args.next or args.next == key:
                    for note in metadata["task_notes"]:
                        print(note, file=sys.stderr)
        if args.phase is not None:
            sys.stdout.reconfigure(encoding="utf-8")
            print(phase_view(designs, args.phase))
            return 0
        if args.impact is not None or args.next is not None:
            if not designs:
                raise ValueError(
                    f"未找到需求：{root} 下没有可查询的需求。请核对项目根目录。\n"
                    "沿用原工单的项目可直接查工单。启用看板时，在 docs/design/<需求目录>/ "
                    "填写 design.md 和 tasks.md，再运行 --write。"
                )
            target = args.impact if args.impact is not None else args.next
            if (target or args.impact is not None) and target not in designs:
                raise ValueError(f"未找到需求目录：{target}")
            sys.stdout.reconfigure(encoding="utf-8")
            print(impact(designs, target) if args.impact is not None else next_tasks(designs, target, root))
            return 0
        content = render_board(designs, (root.parent / "project.md").is_file())
        if args.write or args.check:
            original = board.read_bytes() if board.exists() else None
            updated = board_document(original, content)
            if args.write and original != updated:
                replace_file(board, original, updated)
            elif args.check and original != updated:
                raise ValueError(f"{board}: 看板需重新生成")
        else:
            sys.stdout.reconfigure(encoding="utf-8")
            print(board_document(None, content).decode("utf-8"), end="")
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
