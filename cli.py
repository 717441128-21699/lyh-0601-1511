#!/usr/bin/env python3
import argparse
import os
import sys
from datetime import datetime, date, timedelta
from typing import List, Optional

from meeting_minutes.storage import (
    Storage, Meeting, TodoItem, Decision, PendingItem,
    Utterance, generate_id,
)
from meeting_minutes.analyzer import (
    parse_transcript, group_by_speaker, extract_todos,
    extract_decisions, extract_pendings, find_keyword,
    generate_meeting_summary, generate_full_minutes, generate_weekly_report_snippet,
    is_date_overdue,
)
from meeting_minutes.exporter import (
    export_markdown, export_plain_text, export_pendings_only,
    check_missing_fields,
)


def _require_init(storage: Storage):
    if not storage.is_initialized():
        print("❌ 项目未初始化，请先运行：mm init")
        sys.exit(1)


def _select_meeting(storage: Storage, meeting_id: Optional[str] = None, project: Optional[str] = None) -> Optional[Meeting]:
    if meeting_id:
        m = storage.load_meeting(meeting_id)
        if not m:
            print(f"❌ 找不到会议：{meeting_id}")
            sys.exit(1)
        return m
    meetings = storage.list_meetings(project=project)
    if not meetings:
        print("❌ 暂无会议记录，请先使用 import 命令导入")
        sys.exit(1)
    if len(meetings) == 1:
        return meetings[0]
    print(f"找到 {len(meetings)} 场会议，请指定 --id：")
    for m in meetings[:10]:
        print(f"  {m.id}  {m.date}  {m.title}  [{m.project}]")
    sys.exit(1)


def _get_all_overdue_todos(storage: Storage, project: Optional[str] = None) -> List[Tuple[Meeting, TodoItem]]:
    all_meetings = storage.list_meetings(project=project)
    overdue = []
    for m in all_meetings:
        for t in m.todos:
            if t.status != "done" and is_date_overdue(t.due_date):
                overdue.append((m, t))
    return overdue


def cmd_init(args):
    storage = Storage(args.path)
    if storage.is_initialized() and not args.force:
        print("⚠️  项目已初始化，使用 --force 重新初始化")
        return
    members = [m.strip() for m in args.members.split(",")] if args.members else []
    config = storage.init_project(args.name, members)
    print(f"✅ 已初始化项目：{config.name}")
    if config.members:
        print(f"   团队成员：{', '.join(config.members)}")
    print(f"   数据目录：{storage.data_dir}")


def cmd_import(args):
    storage = Storage(args.path)
    _require_init(storage)

    if not os.path.exists(args.file):
        print(f"❌ 文件不存在：{args.file}")
        sys.exit(1)

    with open(args.file, "r", encoding="utf-8") as f:
        raw_text = f.read()

    utterances, full_text = parse_transcript(raw_text)
    if not utterances:
        print("❌ 未解析到有效内容，请检查文件格式")
        sys.exit(1)

    meeting = Meeting(
        id=generate_id("m"),
        title=args.title or os.path.splitext(os.path.basename(args.file))[0],
        project=args.project or storage.get_config().name,
        date=args.date or datetime.now().strftime("%Y-%m-%d"),
        time=args.time or "",
        location=args.location or storage.get_config().default_location,
        attendees=[a.strip() for a in args.attendees.split(",")] if args.attendees else [],
        utterances=utterances,
        raw_text=full_text,
    )

    todos = extract_todos(utterances, meeting.id, meeting.date, meeting.attendees)
    decisions = extract_decisions(utterances, meeting.id)
    pendings = extract_pendings(utterances, meeting.id)
    meeting.todos = todos
    meeting.decisions = decisions
    meeting.pendings = pendings
    meeting.summary = generate_meeting_summary(meeting)

    storage.save_meeting(meeting)

    print(f"✅ 已导入会议：{meeting.title}")
    print(f"   会议ID：{meeting.id}")
    print(f"   解析到 {len(utterances)} 条发言记录")
    speakers = group_by_speaker(utterances)
    print(f"   发言人：{', '.join(speakers.keys())}")
    print(f"   提取待办：{len(todos)} 项")
    print(f"   识别决策：{len(decisions)} 项")
    print(f"   待确认：{len(pendings)} 项")


def cmd_summary(args):
    storage = Storage(args.path)
    _require_init(storage)

    if args.weekly:
        all_meetings = storage.list_meetings(project=args.project)

        if args.from_date:
            from_date = args.from_date
        else:
            from_date = (date.today() - timedelta(days=7)).isoformat()

        if args.to_date:
            to_date = args.to_date
        else:
            to_date = date.today().isoformat()

        meetings = [
            m for m in all_meetings
            if from_date <= m.date <= to_date
        ]

        if not meetings:
            date_range = f"{from_date} 至 {to_date}"
            proj = f"（项目：{args.project}）" if args.project else ""
            print(f"{date_range} 内{proj}暂无会议记录")
            return

        print(generate_weekly_report_snippet(meetings, from_date, to_date, args.project))
        return

    meeting = _select_meeting(storage, args.id, args.project)

    if args.rebuild:
        meeting.todos = extract_todos(meeting.utterances, meeting.id, meeting.date, meeting.attendees)
        meeting.decisions = extract_decisions(meeting.utterances, meeting.id)
        meeting.pendings = extract_pendings(meeting.utterances, meeting.id)
        meeting.summary = generate_meeting_summary(meeting)
        storage.save_meeting(meeting)
        print("✅ 已重新提取摘要信息")

    if args.keyword:
        matches = find_keyword(meeting.utterances, args.keyword, args.case_sensitive)
        if not matches:
            print(f"未找到包含关键词「{args.keyword}」的内容")
            return
        print(f"找到 {len(matches)} 条匹配：\n")
        for speaker, content in matches:
            print(f"【{speaker}】{content}\n")
        return

    if args.speakers:
        groups = group_by_speaker(meeting.utterances)
        for speaker, contents in groups.items():
            print(f"\n{'='*50}")
            print(f"  {speaker}（共 {len(contents)} 条发言）")
            print(f"{'='*50}")
            for idx, c in enumerate(contents, 1):
                print(f"\n[{idx}] {c}")
        return

    if args.todos:
        if not meeting.todos:
            print("暂无待办事项")
            return
        print(f"📋 待办事项（共 {len(meeting.todos)} 项）：\n")
        for idx, t in enumerate(meeting.todos, 1):
            status_icon = "✅" if t.status == "done" else "⏳" if t.status == "in_progress" else "⬜"
            overdue = "  ⚠️ 逾期" if t.is_overdue() else ""
            print(f"{idx}. {status_icon} {t.content}")
            if t.assignee:
                print(f"   负责人：{t.assignee}")
            if t.due_date:
                print(f"   截止日期：{t.due_date}{overdue}")
            print(f"   优先级：{t.priority}  |  ID: {t.id}")
        return

    if args.decisions:
        if not meeting.decisions:
            print("暂无决策结论")
            return
        print(f"🎯 决策结论（共 {len(meeting.decisions)} 项）：\n")
        for idx, d in enumerate(meeting.decisions, 1):
            who = f"（{d.made_by}）" if d.made_by else ""
            print(f"{idx}. {d.content}{who}")
        return

    if args.pendings:
        if not meeting.pendings:
            print("暂无待确认事项")
            return
        print(f"❓ 待确认事项（共 {len(meeting.pendings)} 项）：\n")
        for idx, p in enumerate(meeting.pendings, 1):
            who = f"（询问：{p.question_for}）" if p.question_for else ""
            print(f"{idx}. {p.content}{who}")
        return

    print(generate_full_minutes(meeting))


def cmd_task(args):
    storage = Storage(args.path)
    _require_init(storage)

    if args.overdue:
        overdue_todos = _get_all_overdue_todos(storage, args.project)
        if not overdue_todos:
            print("✅ 没有逾期任务")
            return
        print(f"⚠️  共 {len(overdue_todos)} 项逾期任务：\n")
        for m, t in overdue_todos:
            print(f"📌 [{m.date} {m.title}]  {t.id}")
            print(f"   {t.content}")
            print(f"   负责人：{t.assignee or '未指派'}  |  截止：{t.due_date}\n")
        return

    if args.list:
        all_meetings = storage.list_meetings(project=args.project)
        all_todos = []
        for m in all_meetings:
            for t in m.todos:
                all_todos.append((m, t))
        if not all_todos:
            print("暂无待办任务")
            return
        if args.status:
            all_todos = [(m, t) for m, t in all_todos if t.status == args.status]
        if args.assignee:
            all_todos = [(m, t) for m, t in all_todos if t.assignee == args.assignee]
        print(f"共 {len(all_todos)} 项任务：\n")
        for m, t in all_todos:
            status_icon = "✅" if t.status == "done" else "⏳" if t.status == "in_progress" else "⬜"
            overdue = "  ⚠️ 逾期" if (t.status != "done" and is_date_overdue(t.due_date)) else ""
            print(f"{status_icon} {t.content}")
            print(f"   会议：{m.title}（{m.date}）")
            print(f"   负责人：{t.assignee or '-'}  |  截止：{t.due_date or '-'}{overdue}  |  ID: {t.id}\n")
        return

    meeting = _select_meeting(storage, args.id, args.project)

    if args.add:
        todo = TodoItem(
            id=generate_id("t"),
            content=args.add,
            assignee=args.assignee or "",
            due_date=args.due_date or "",
            status="pending",
            priority=args.priority or "medium",
            created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            meeting_id=meeting.id,
        )
        meeting.todos.append(todo)
        storage.save_meeting(meeting)
        print(f"✅ 已添加待办：{todo.content}")
        print(f"   ID: {todo.id}")
        return

    if args.tid:
        todo = next((t for t in meeting.todos if t.id == args.tid), None)
        if not todo:
            print(f"❌ 找不到待办：{args.tid}")
            sys.exit(1)

        if args.done:
            todo.status = "done"
            print(f"✅ 已标记完成：{todo.content}")
        if args.in_progress:
            todo.status = "in_progress"
            print(f"✅ 已标记进行中：{todo.content}")
        if args.pending:
            todo.status = "pending"
            print(f"✅ 已重置为待办：{todo.content}")
        if args.set_assignee:
            todo.assignee = args.set_assignee
            print(f"✅ 已设置负责人：{todo.assignee}")
        if args.set_date:
            todo.due_date = args.set_date
            print(f"✅ 已设置截止日期：{todo.due_date}")
        if args.set_priority:
            todo.priority = args.set_priority
            print(f"✅ 已设置优先级：{todo.priority}")

        storage.save_meeting(meeting)
        return

    if not any([args.add, args.tid, args.list, args.overdue]):
        print("请指定操作，使用 --help 查看帮助")


def cmd_export(args):
    storage = Storage(args.path)
    _require_init(storage)

    if args.pendings:
        meetings = storage.list_meetings(project=args.project)
        content = export_pendings_only(meetings)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(content)
            print(f"✅ 已导出待确认事项到：{args.output}")
        else:
            print(content)
        return

    meeting = _select_meeting(storage, args.id, args.project)

    fmt = args.format or "markdown"
    fmt = fmt.lower()
    include_pendings = not args.no_pendings

    if fmt in ("markdown", "md"):
        content = export_markdown(meeting, include_pendings)
        default_ext = ".md"
    elif fmt in ("text", "txt"):
        content = export_plain_text(meeting, include_pendings)
        default_ext = ".txt"
    else:
        print(f"❌ 不支持的格式：{fmt}")
        sys.exit(1)

    if args.output:
        output = args.output
    else:
        output = f"{meeting.date}_{meeting.title}{default_ext}"
        output = output.replace(" ", "_").replace("/", "_")

    with open(output, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"✅ 已导出会议纪要到：{output}")
    print(f"   格式：{fmt}")


def cmd_review(args):
    storage = Storage(args.path)
    _require_init(storage)

    if args.merge:
        ids = [mid.strip() for mid in args.merge.split(",")]
        meetings = []
        for mid in ids:
            m = storage.load_meeting(mid)
            if m:
                meetings.append(m)
        if len(meetings) < 2:
            print("❌ 需要至少 2 场会议才能合并")
            sys.exit(1)

        meetings.sort(key=lambda x: x.date)
        merged = Meeting(
            id=generate_id("m"),
            title=f"合并纪要：{meetings[0].date} ~ {meetings[-1].date}",
            project=meetings[0].project,
            date=meetings[-1].date,
            time="",
            location="",
            attendees=[],
            utterances=[],
        )

        all_attendees = set()
        all_utterances = []
        all_todos = []
        all_decisions = []
        all_pendings = []

        for m in meetings:
            all_attendees.update(m.attendees)
            for u in m.utterances:
                u_copy = Utterance(
                    speaker=u.speaker,
                    content=f"[{m.date} {m.title}] {u.content}",
                    timestamp=u.timestamp,
                )
                all_utterances.append(u_copy)
            for t in m.todos:
                t_copy = TodoItem(
                    id=generate_id("t"),
                    content=t.content,
                    assignee=t.assignee,
                    due_date=t.due_date,
                    status=t.status,
                    priority=t.priority,
                    created_at=t.created_at,
                    meeting_id=merged.id,
                )
                all_todos.append(t_copy)
            for d in m.decisions:
                d_copy = Decision(
                    id=generate_id("d"),
                    content=f"[{m.title}] {d.content}",
                    made_by=d.made_by,
                    meeting_id=merged.id,
                )
                all_decisions.append(d_copy)
            for p in m.pendings:
                p_copy = PendingItem(
                    id=generate_id("p"),
                    content=f"[{m.title}] {p.content}",
                    question_for=p.question_for,
                    meeting_id=merged.id,
                )
                all_pendings.append(p_copy)

        merged.attendees = list(all_attendees)
        merged.utterances = all_utterances
        merged.todos = all_todos
        merged.decisions = all_decisions
        merged.pendings = all_pendings
        merged.summary = generate_meeting_summary(merged)

        storage.save_meeting(merged)
        print(f"✅ 已合并 {len(meetings)} 场会议为新会议")
        print(f"   新会议ID：{merged.id}")
        print(f"   标题：{merged.title}")
        return

    if args.search:
        all_meetings = storage.list_meetings(project=args.project)
        results = []
        for m in all_meetings:
            matches = find_keyword(m.utterances, args.search, args.case_sensitive)
            if matches:
                results.append((m, matches))
        if not results:
            print(f"未找到包含关键词「{args.search}」的内容")
            return
        total = sum(len(m) for _, m in results)
        print(f"找到 {len(results)} 场会议，共 {total} 条匹配：\n")
        for m, matches in results:
            print(f"📌 {m.date} {m.title}（{m.project}）")
            for speaker, content in matches:
                snippet = content[:100] + ("..." if len(content) > 100 else "")
                print(f"   【{speaker}】{snippet}")
            print()
        return

    if args.overdue:
        overdue = _get_all_overdue_todos(storage, args.project)
        if not overdue:
            print("✅ 没有逾期任务")
            return
        print(f"⚠️  共 {len(overdue)} 项逾期任务：\n")
        for m, t in overdue:
            print(f"📌 [{m.date} {m.title}]  {t.id}")
            print(f"   {t.content}")
            print(f"   负责人：{t.assignee or '未指派'}  |  截止：{t.due_date}\n")
        return

    meeting = _select_meeting(storage, args.id, args.project)

    issues = check_missing_fields(meeting)

    if args.check:
        if not issues:
            print(f"✅ 会议「{meeting.title}」字段完整")
        else:
            print(f"⚠️  会议「{meeting.title}」存在 {len(issues)} 个问题：\n")
            for field, desc in issues.items():
                print(f"   ❌ {desc}")
        return

    print(f"📋 会议审查：{meeting.title}")
    print(f"{'='*50}")
    print(f"  ID:         {meeting.id}")
    print(f"  项目:       {meeting.project}")
    print(f"  日期:       {meeting.date} {meeting.time}")
    print(f"  地点:       {meeting.location or '-'}")
    print(f"  参会人:     {', '.join(meeting.attendees) if meeting.attendees else '-'}")
    print(f"  发言数:     {len(meeting.utterances)}")
    print(f"  发言人:     {', '.join(group_by_speaker(meeting.utterances).keys())}")
    print(f"  待办:       {len(meeting.todos)} 项")
    print(f"  决策:       {len(meeting.decisions)} 项")
    print(f"  待确认:     {len(meeting.pendings)} 项")
    print()

    if issues:
        print(f"⚠️  发现 {len(issues)} 个字段问题：")
        for desc in issues.values():
            print(f"   - {desc}")
        print()

    overdue_todos = [t for t in meeting.todos if t.is_overdue()]
    if overdue_todos:
        print(f"⚠️  {len(overdue_todos)} 项任务已逾期：")
        for t in overdue_todos:
            print(f"   - {t.content}（截止：{t.due_date}）")


def build_parser():
    parser = argparse.ArgumentParser(
        prog="mm",
        description="团队会议纪要命令行工具 - 快速整理会后事项",
    )
    parser.add_argument("--path", default=".", help="项目路径（默认当前目录）")
    subparsers = parser.add_subparsers(dest="command", help="可用命令")

    # init
    p_init = subparsers.add_parser("init", help="初始化项目")
    p_init.add_argument("name", help="项目名称")
    p_init.add_argument("--members", help="团队成员，逗号分隔")
    p_init.add_argument("--force", action="store_true", help="强制重新初始化")
    p_init.set_defaults(func=cmd_init)

    # import
    p_import = subparsers.add_parser("import", help="导入录音转写文本")
    p_import.add_argument("file", help="转写文本文件路径")
    p_import.add_argument("--title", help="会议标题（默认文件名）")
    p_import.add_argument("--project", help="所属项目（默认当前项目）")
    p_import.add_argument("--date", help="会议日期 YYYY-MM-DD（默认今天）")
    p_import.add_argument("--time", help="会议时间")
    p_import.add_argument("--location", help="会议地点")
    p_import.add_argument("--attendees", help="参会人员，逗号分隔")
    p_import.set_defaults(func=cmd_import)

    # summary
    p_summary = subparsers.add_parser("summary", help="查看会议纪要")
    p_summary.add_argument("--id", help="会议ID")
    p_summary.add_argument("--project", help="按项目筛选")
    p_summary.add_argument("--todos", action="store_true", help="只看待办事项")
    p_summary.add_argument("--decisions", action="store_true", help="只看决策结论")
    p_summary.add_argument("--pendings", action="store_true", help="只看待确认事项")
    p_summary.add_argument("--speakers", action="store_true", help="按发言人查看发言")
    p_summary.add_argument("--keyword", help="按关键词搜索内容")
    p_summary.add_argument("--case-sensitive", action="store_true", help="关键词区分大小写")
    p_summary.add_argument("--rebuild", action="store_true", help="重新提取摘要信息")
    p_summary.add_argument("--weekly", action="store_true", help="生成本周周报片段")
    p_summary.add_argument("--from", dest="from_date", help="周报起始日期 YYYY-MM-DD")
    p_summary.add_argument("--to", dest="to_date", help="周报结束日期 YYYY-MM-DD")
    p_summary.set_defaults(func=cmd_summary)

    # task
    p_task = subparsers.add_parser("task", help="管理待办事项")
    p_task.add_argument("--id", help="会议ID")
    p_task.add_argument("--project", help="按项目筛选")
    p_task.add_argument("--tid", help="待办事项ID")
    p_task.add_argument("--add", help="添加待办内容")
    p_task.add_argument("--assignee", help="添加待办时指定负责人")
    p_task.add_argument("--due-date", help="添加待办时指定截止日期")
    p_task.add_argument("--priority", help="添加待办时指定优先级 (low/medium/high)")
    p_task.add_argument("--done", action="store_true", help="标记完成")
    p_task.add_argument("--in-progress", action="store_true", help="标记进行中")
    p_task.add_argument("--pending", action="store_true", help="重置为待办")
    p_task.add_argument("--set-assignee", help="设置负责人")
    p_task.add_argument("--set-date", help="设置截止日期")
    p_task.add_argument("--set-priority", help="设置优先级 (low/medium/high)")
    p_task.add_argument("--list", action="store_true", help="列出所有待办")
    p_task.add_argument("--status", help="按状态筛选 (pending/in_progress/done)")
    p_task.add_argument("--overdue", action="store_true", help="列出逾期任务")
    p_task.set_defaults(func=cmd_task)

    # export
    p_export = subparsers.add_parser("export", help="导出会议纪要")
    p_export.add_argument("--id", help="会议ID")
    p_export.add_argument("--project", help="按项目筛选")
    p_export.add_argument("--format", choices=["markdown", "md", "text", "txt"], help="导出格式（默认 markdown）")
    p_export.add_argument("--output", "-o", help="输出文件路径")
    p_export.add_argument("--no-pendings", action="store_true", help="不包含待确认事项")
    p_export.add_argument("--pendings", action="store_true", help="单独导出所有待确认事项")
    p_export.set_defaults(func=cmd_export)

    # review
    p_review = subparsers.add_parser("review", help="审查会议记录")
    p_review.add_argument("--id", help="会议ID")
    p_review.add_argument("--project", help="按项目筛选")
    p_review.add_argument("--check", action="store_true", help="检查遗漏字段")
    p_review.add_argument("--overdue", action="store_true", help="列出所有逾期任务")
    p_review.add_argument("--merge", help="合并多场会议，ID用逗号分隔")
    p_review.add_argument("--search", help="按关键词检索所有会议")
    p_review.add_argument("--case-sensitive", action="store_true", help="关键词区分大小写")
    p_review.set_defaults(func=cmd_review)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return
    args.func(args)


if __name__ == "__main__":
    main()
