from typing import List
from .storage import Meeting, TodoItem, Decision, PendingItem


def export_markdown(meeting: Meeting, include_pendings: bool = True) -> str:
    lines = []
    lines.append(f"# {meeting.title}")
    lines.append("")
    lines.append(f"**项目**：{meeting.project}  ")
    lines.append(f"**日期**：{meeting.date}  ")
    if meeting.time:
        lines.append(f"**时间**：{meeting.time}  ")
    if meeting.location:
        lines.append(f"**地点**：{meeting.location}  ")
    if meeting.attendees:
        lines.append(f"**参会人**：{', '.join(meeting.attendees)}  ")
    lines.append("")

    if meeting.summary:
        lines.append("## 会议摘要")
        lines.append("")
        lines.append(meeting.summary)
        lines.append("")

    if meeting.utterances:
        lines.append("## 会议记录")
        lines.append("")
        for u in meeting.utterances:
            ts = f" [{u.timestamp}]" if u.timestamp else ""
            lines.append(f"**{u.speaker}**{ts}：{u.content}")
            lines.append("")

    if meeting.decisions:
        lines.append("## 决策结论")
        lines.append("")
        for idx, d in enumerate(meeting.decisions, 1):
            who = f"（{d.made_by}）" if d.made_by else ""
            lines.append(f"{idx}. {d.content}{who}")
        lines.append("")

    if meeting.todos:
        lines.append("## 待办事项")
        lines.append("")
        lines.append("| 状态 | 内容 | 负责人 | 截止日期 | 优先级 |")
        lines.append("|------|------|--------|----------|--------|")
        for t in meeting.todos:
            status = "✅ 完成" if t.status == "done" else "⏳ 进行中" if t.status == "in_progress" else "📋 待办"
            lines.append(f"| {status} | {t.content} | {t.assignee or '-'} | {t.due_date or '-'} | {t.priority} |")
        lines.append("")

    if include_pendings and meeting.pendings:
        lines.append("## ⚠️ 待确认事项")
        lines.append("")
        for idx, p in enumerate(meeting.pendings, 1):
            who = f"（{p.question_for}）" if p.question_for else ""
            lines.append(f"{idx}. ❓ {p.content}{who}")
        lines.append("")

    return "\n".join(lines)


def export_plain_text(meeting: Meeting, include_pendings: bool = True) -> str:
    lines = []
    lines.append("=" * 60)
    lines.append(f"  {meeting.title}")
    lines.append("=" * 60)
    lines.append(f"项目：{meeting.project}")
    lines.append(f"日期：{meeting.date}  {meeting.time}")
    if meeting.location:
        lines.append(f"地点：{meeting.location}")
    if meeting.attendees:
        lines.append(f"参会人：{', '.join(meeting.attendees)}")
    lines.append("")

    if meeting.summary:
        lines.append("-" * 40)
        lines.append("【会议摘要】")
        lines.append(meeting.summary)
        lines.append("")

    if meeting.utterances:
        lines.append("-" * 40)
        lines.append("【会议记录】")
        lines.append("")
        for u in meeting.utterances:
            ts = f" [{u.timestamp}]" if u.timestamp else ""
            lines.append(f"{u.speaker}{ts}：{u.content}")
        lines.append("")

    if meeting.decisions:
        lines.append("-" * 40)
        lines.append("【决策结论】")
        for idx, d in enumerate(meeting.decisions, 1):
            who = f"（{d.made_by}）" if d.made_by else ""
            lines.append(f"  {idx}. {d.content}{who}")
        lines.append("")

    if meeting.todos:
        lines.append("-" * 40)
        lines.append("【待办事项】")
        for idx, t in enumerate(meeting.todos, 1):
            status = "[x]" if t.status == "done" else "[~]" if t.status == "in_progress" else "[ ]"
            parts = [f"  {idx}. {status} {t.content}"]
            if t.assignee:
                parts.append(f" | 负责人: {t.assignee}")
            if t.due_date:
                parts.append(f" | 截止: {t.due_date}")
            parts.append(f" | 优先级: {t.priority}")
            lines.append("".join(parts))
        lines.append("")

    if include_pendings and meeting.pendings:
        lines.append("-" * 40)
        lines.append("【待确认事项】")
        for idx, p in enumerate(meeting.pendings, 1):
            who = f"（{p.question_for}）" if p.question_for else ""
            lines.append(f"  {idx}. [?] {p.content}{who}")
        lines.append("")

    lines.append("=" * 60)
    return "\n".join(lines)


def export_pendings_only(meetings: List[Meeting]) -> str:
    all_pendings: List[PendingItem] = []
    for m in meetings:
        all_pendings.extend(m.pendings)

    if not all_pendings:
        return "暂无待确认事项。\n"

    lines = []
    lines.append("# 待确认事项汇总")
    lines.append("")
    lines.append(f"共 {len(all_pendings)} 项待确认：")
    lines.append("")

    current_mid = ""
    for p in all_pendings:
        if p.meeting_id != current_mid:
            m = next((x for x in meetings if x.id == p.meeting_id), None)
            if m:
                lines.append(f"## {m.date} {m.title}")
                lines.append("")
            current_mid = p.meeting_id
        who = f"（询问：{p.question_for}）" if p.question_for else ""
        lines.append(f"- ❓ {p.content}{who}")
        lines.append("")

    return "\n".join(lines)


def check_missing_fields(meeting: Meeting) -> dict:
    issues = {}
    if not meeting.title:
        issues["title"] = "缺少会议标题"
    if not meeting.project:
        issues["project"] = "缺少项目名称"
    if not meeting.date:
        issues["date"] = "缺少会议日期"
    if not meeting.attendees:
        issues["attendees"] = "缺少参会人员"
    if not meeting.utterances:
        issues["utterances"] = "缺少会议记录内容"
    if not meeting.todos:
        issues["todos"] = "未识别到待办事项（请确认是否需要添加）"
    if not meeting.decisions:
        issues["decisions"] = "未识别到决策结论（请确认是否需要添加）"

    for idx, t in enumerate(meeting.todos):
        if not t.assignee:
            issues[f"todo_{t.id}"] = f"待办#{idx + 1}「{t.content[:20]}...」缺少负责人"
        if not t.due_date:
            issues[f"todo_date_{t.id}"] = f"待办#{idx + 1}「{t.content[:20]}...」缺少截止日期"

    return issues
