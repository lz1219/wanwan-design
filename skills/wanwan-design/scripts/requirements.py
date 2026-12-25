"""Validate requirement relationships and tasks, then render the Markdown board."""

import argparse
import sys
from pathlib import Path

import numbering as ids
from records import PHASE_NAMES, UNMARKED, load_designs, read_design, review_changes
from board import board_document, render_board
from search import impact, next_tasks, open_tasks, phase_view, search_designs, triage
from lifecycle import (
    audit,
    create,
    lifecycle_preview,
    migrate,
    new_requirement,
    replace_file,
    set_archive,
)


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
    mode.add_argument("--triage", nargs="*", metavar="任务编号", help="盘点进行中任务，指定完整编号时附验收原文")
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
        if args.triage is not None:
            sys.stdout.reconfigure(encoding="utf-8")
            print(triage(designs, set(args.triage)))
            return 0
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
