"""Preview and apply requirement creation, migration and archive operations."""

import json
import os
import re
import shutil
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from tempfile import TemporaryDirectory
from urllib.parse import unquote

import numbering as ids
from records import (
    ACCEPTANCE_SECTION,
    archive_issues,
    archive_label,
    load_designs,
    read_design,
    validate_archives,
    visible_lines,
)
from search import impact, open_tasks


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
