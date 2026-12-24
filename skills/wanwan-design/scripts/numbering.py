"""Project-scoped requirement IDs. The counter and records travel together in Git."""

from contextlib import contextmanager
import json
import re
import time


SERIAL = r"(?:[0-9]{6}|[1-9][0-9]{6,})"
REQ = re.compile("REQ-" + SERIAL)
AC = re.compile(rf"AC(?:{SERIAL})?-[0-9]+")
TASK = re.compile(rf"T(?:{SERIAL}-)?[1-9][0-9]*")
FIELDS = ("depends_on", "follows", "related")


def check_owner(name, metadata, criteria):
    rid = metadata.get("requirement_id")
    if "requirement_id" in metadata and (not isinstance(rid, str) or not REQ.fullmatch(rid)):
        raise ValueError(f"{name}: requirement_id 无效")
    if rid and re.match(rf"REQ-{SERIAL}-", name) and not name.startswith(rid + "-"):
        raise ValueError(f"{name}: 目录与 requirement_id 不一致")
    serial = rid[4:] if rid else ""
    for key in criteria:
        if not key.startswith(f"AC{serial}-") or (serial and key.split("-")[1].startswith("0")):
            raise ValueError(f"{name}: 验收编号不属于本需求 {key}")
    for task in metadata["tasks"] or []:
        key = task["id"]
        if not (key.startswith(f"T{serial}-") if serial else "-" not in key):
            raise ValueError(f"{name}: 任务编号不属于本需求 {key}")


def index(designs):
    ids = {}
    for name, meta in designs.items():
        rid = meta.get("requirement_id")
        if rid:
            if rid in ids or rid in designs:
                raise ValueError(f"重复需求编号 {rid}，请重新分配未合入的需求并核对引用")
            ids[rid] = name
    return ids


def resolve_relations(designs):
    ids = index(designs)
    for name, meta in designs.items():
        for field in FIELDS:
            values = [ids.get(v, v) for v in meta[field]]
            if len(set(values)) != len(values):
                raise ValueError(f"{name}: {field} 含重复引用")
            meta[field] = values
        target = meta.get("merged_into")
        if isinstance(target, str):
            meta["merged_into"] = ids.get(target, target)


def safe_path(path):
    if path.is_symlink() or (path.exists() and getattr(path.lstat(), "st_file_attributes", 0) & 0x400):
        raise ValueError(f"不写入链接路径：{path}")


@contextmanager
def locked(root):
    for path in (root.parent, root):
        safe_path(path)
    root.mkdir(parents=True, exist_ok=True)
    lock = root / ".numbering.lock"
    deadline = time.monotonic() + 10
    while True:
        try:
            lock.mkdir()
            break
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise ValueError(f"编号锁忙，确认没有写入进程后检查 {lock}")
            time.sleep(0.05)
    try:
        yield
    finally:
        lock.rmdir()


def sequence(root, designs):
    path = root / "sequence.json"
    safe_path(path)
    old = path.read_bytes() if path.exists() else None
    data = json.loads(old) if old is not None else {}
    if not isinstance(data, dict) or (old is not None and set(data) != {"next_requirement"}):
        raise ValueError(f"{path}: 编号记录损坏")
    value = data.get("next_requirement", 0)
    if type(value) is not int or value < 0:
        raise ValueError(f"{path}: next_requirement 无效")
    ids = index(designs)
    if ids and value <= max(int(key[4:]) for key in ids):
        raise ValueError(f"{path}: 编号记录缺失或落后，请从 Git 核对已分配的最大编号")
    return path, old, value


def reserve(state, count, replace_file):
    path, old, value = state
    data = json.dumps({"next_requirement": value + count}) + "\n"
    replace_file(path, old, data.encode())
