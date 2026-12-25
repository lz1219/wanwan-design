"""Render the board and shared task summaries without writing files."""

import re
from collections import Counter
from urllib.parse import quote

from records import (
    EMPTY_CELLS,
    HANDOFF_MARK,
    PHASES,
    PHASE_NAMES,
    TASK_STATES,
    UNMARKED,
    WAITING,
    table_cells,
    visible_lines,
)


BOARD_START = "<!-- wanwan:board -->"
BOARD_END = "<!-- /wanwan:board -->"
OLD_MARKERS = ("<!-- ai-workflow:board -->", "<!-- /ai-workflow:board -->")
BOARD_SOURCE = "由各需求的 `design.md` 和 `tasks.md` 生成。"
BOARD_HEADER = "| 需求 | 当前任务 | 已完成增量 | 前置需求 | 演进自 | 相关 |"
ACTIVE_LIMIT = 5
PHASE_LIMIT = 2
HANDOFF_LIMIT = 3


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


def link_labels(text):
    """Keep the label when quoting Markdown away from its source directory."""
    return re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)


def task_item(name, metadata, task, *, compact=False):
    label = table_text(f"{metadata['title']} / {task['id']}")
    plan = preview(task["plan"]) if compact else table_text(task["plan"])
    return f"- [{label}]({quote(name, safe='')}/tasks.md) {plan}"


def preview(text, limit=54):
    text = link_labels(text).replace("`", "")
    return table_text(text if len(text) <= limit else text[:limit] + "…")


def progress_summary(counts):
    return (f"已标开发 {counts['开发中']} · 缺陷 {counts['缺陷']} · "
            f"等待验证或发布 {sum(counts[p] for p in WAITING)} · 未分类 {counts['未分类']}")


def phase_rows(designs, counts):
    rows = ["", "## 下一步", "", f"每组最多 {PHASE_LIMIT} 项。用 `--phase 阶段名` 查完整交接。"]
    for _, phase, sample in phase_samples(designs):
        if phase == "未排期":
            continue
        rows.extend(["", f"### {phase} {counts[phase]}", ""])
        for key, task in sample[:PHASE_LIMIT]:
            item = task_item(key, designs[key], task, compact=True)
            note = task["evidence"].replace(f"【{phase}】", "", 1).strip()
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
    if counts["进行中"]:
        rows.extend(["", progress_summary(phases) + "。用 `--triage` 逐项核对进行中任务。"])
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
