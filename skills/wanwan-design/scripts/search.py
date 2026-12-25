"""Read-only keyword search, impact analysis and handoff views."""

import re
import sys
from collections import Counter
from collections import defaultdict
from collections import deque
from itertools import zip_longest

import numbering as ids
from records import (
    ACCEPTANCE_SECTION,
    HANDOFF_MARK,
    PHASES,
    TASK_HEADER,
    archive_label,
    read_design,
    table_cells,
    task_lines,
    visible_lines,
)
from board import (
    ACTIVE_LIMIT,
    BOARD_END,
    BOARD_SOURCE,
    BOARD_START,
    HANDOFF_LIMIT,
    OLD_MARKERS,
    current_status,
    handoff_summary,
    link_labels,
    live_designs,
    phase_samples,
    preview,
    sample_tasks,
)


SEARCH_LIMIT = 8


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
