import re
from typing import List, Dict, Tuple, Optional
from datetime import datetime, date, timedelta
from .storage import Utterance, TodoItem, Decision, PendingItem, generate_id


WEEKDAY_MAP = {
    "一": 0, "1": 0,
    "二": 1, "2": 1,
    "三": 2, "3": 2,
    "四": 3, "4": 3,
    "五": 4, "5": 4,
    "六": 5, "6": 5,
    "日": 6, "天": 6, "7": 6,
}


def parse_relative_date(rel_text: str, base_date: date) -> Optional[date]:
    rel = rel_text.strip()
    rel_lower = rel

    m = re.match(r"^(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?$", rel)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None

    m = re.match(r"^明\s*天$", rel_lower)
    if m:
        return base_date + timedelta(days=1)
    m = re.match(r"^今\s*天$", rel_lower)
    if m:
        return base_date
    m = re.match(r"^后\s*天$", rel_lower)
    if m:
        return base_date + timedelta(days=2)

    m = re.match(r"^大?后\s*天$", rel_lower)
    if m:
        return base_date + timedelta(days=3 if "大" in rel else 2)

    m = re.match(r"^周\s*末$", rel_lower)
    if m:
        days_ahead = (5 - base_date.weekday()) % 7
        if days_ahead == 0:
            days_ahead = 7
        return base_date + timedelta(days=days_ahead)

    m = re.match(r"^月\s*底$", rel_lower)
    if m:
        if base_date.month == 12:
            next_month = date(base_date.year + 1, 1, 1)
        else:
            next_month = date(base_date.year, base_date.month + 1, 1)
        return next_month - timedelta(days=1)

    m = re.match(r"^月\s*初$", rel_lower)
    if m:
        return date(base_date.year, base_date.month, 1)

    m = re.match(r"^月\s*中$", rel_lower)
    if m:
        return date(base_date.year, base_date.month, 15)

    m = re.match(r"^本\s*周$", rel_lower)
    if m:
        days_ahead = (4 - base_date.weekday()) % 7
        if days_ahead == 0:
            days_ahead = 7
        return base_date + timedelta(days=days_ahead)

    m = re.match(r"^下\s*周$", rel_lower)
    if m:
        days_ahead = (7 - base_date.weekday()) + 4
        return base_date + timedelta(days=days_ahead)

    m = re.match(r"^下\s*下周$", rel_lower)
    if m:
        days_ahead = (14 - base_date.weekday()) + 4
        return base_date + timedelta(days=days_ahead)

    m = re.match(r"^(本|下|下下)\s*周\s*([一二三四五六日天1-7])\s*$", rel_lower)
    if m:
        week_prefix = m.group(1)
        weekday_char = m.group(2)
        target_weekday = WEEKDAY_MAP.get(weekday_char)
        if target_weekday is None:
            return None
        if week_prefix == "本":
            delta = target_weekday - base_date.weekday()
            if delta < 0:
                delta += 7
        elif week_prefix == "下":
            delta = (target_weekday - base_date.weekday()) + 7
            if delta <= 0:
                delta += 7
        else:
            delta = (target_weekday - base_date.weekday()) + 14
            if delta <= 0:
                delta += 7
        return base_date + timedelta(days=delta)

    m = re.match(r"^(周|星期)\s*([一二三四五六日天1-7])\s*$", rel_lower)
    if m:
        weekday_char = m.group(2)
        target_weekday = WEEKDAY_MAP.get(weekday_char)
        if target_weekday is None:
            return None
        delta = target_weekday - base_date.weekday()
        if delta <= 0:
            delta += 7
        return base_date + timedelta(days=delta)

    m = re.match(r"^(\d+)\s*天\s*(?:之|以)?前$", rel_lower)
    if m:
        return base_date + timedelta(days=int(m.group(1)))

    return None


def resolve_due_date(text: str, base_date_str: str) -> str:
    if not text:
        return ""
    try:
        base_date = datetime.strptime(base_date_str, "%Y-%m-%d").date()
    except ValueError:
        base_date = date.today()

    for pat in DATE_PATTERNS:
        m = re.search(pat, text)
        if m:
            raw = m.group(1).strip()
            resolved = parse_relative_date(raw, base_date)
            if resolved:
                return resolved.strftime("%Y-%m-%d")
    return ""


def is_date_overdue(due_date_str: str) -> bool:
    if not due_date_str:
        return False
    try:
        due = datetime.strptime(due_date_str, "%Y-%m-%d").date()
        return date.today() > due
    except ValueError:
        return False


TODO_PATTERNS = [
    r"(?:需要|要|应该|必须|得|待|负责|跟进|处理|完成|安排|落实|推进|执行).*?[。！？.!?\n]",
    r"(?:TODO|todo|待办|任务|行动项|Action\s*Item).*?[:：]?.*",
    r"(?:请|麻烦|希望|建议).*(?:处理|做|完成|准备|提供|发送|确认|联系|安排)",
    r"(?:由|让|找|@).*(?:负责|跟进|处理|完成|做|弄)",
]

DECISION_PATTERNS = [
    r"(?:决定|确定|达成共识|一致同意|通过|拍板|定了|就这么定|结论是|最终方案).*?[。！？.!?\n]",
    r"(?:确认|明确|约定|说好|规定).*(?:为|是|在|用|采用|选择)",
    r"(?:所以|因此|于是|那么).*(?:就|便|干脆|直接).*(?:这样|那样|这么|那么)做",
]

PENDING_PATTERNS = [
    r"(?:待确认|待核实|待讨论|待定|需要确认|需要核实|还需讨论|未确定|不确定).*?[。！？.!?\n]",
    r"(?:是否|要不要|能不能|可不可以|行不行).*(?:呢|吧|啊|？|\?)",
    r"(?:问问|确认一下|核实一下|讨论一下|再商量|再考虑).*",
]

ASSIGNEE_PATTERNS = [
    r"(?:由|让|找|给|@)\s*([\u4e00-\u9fa5A-Za-z]{2,8})\s*(?:负责|跟进|处理|完成|做|弄|准备|提供)",
    r"^([\u4e00-\u9fa5A-Za-z]{2,8})\s*(?:负责|来做|跟进一下|处理一下|搞定|提交|准备|提供|发送|确认|联系|安排|落实|推进|执行)",
    r"^([\u4e00-\u9fa5A-Za-z]{2,8})\s*(?:需要|要|应该|必须|得)\s+",
]

DATE_PATTERNS = [
    r"(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?)",
    r"((?:本|下|下下)\s*周\s*[一二三四五六日天1-7])",
    r"((?:周|星期)\s*[一二三四五六日天1-7])",
    r"((?:明天|后天|今天|大后天|大前天)\s*(?:之前|以前|内)?)",
    r"((?:本周|这周|下周|下下周|周末|月底|月初|月中)\s*(?:之前|以前|内)?)",
    r"((?:\d+)\s*天\s*(?:之|以)?前)",
]

SPEAKER_PATTERN = re.compile(
    r"^[\s>]*"
    r"(?:"
    r"([\u4e00-\u9fa5A-Za-z0-9_\-\s]{1,20})"
    r")"
    r"\s*[:：]\s*"
    r"(.+)$",
    re.MULTILINE,
)

TIMESTAMP_SPEAKER_PATTERN = re.compile(
    r"\[?(\d{1,2}:\d{2}(?::\d{2})?)\]?\s*"
    r"([\u4e00-\u9fa5A-Za-z0-9_\-\s]{1,20})"
    r"\s*[:：]\s*"
    r"(.+)$",
    re.MULTILINE,
)


def parse_transcript(text: str) -> Tuple[List[Utterance], str]:
    utterances: List[Utterance] = []
    lines = text.splitlines()
    current_speaker = ""
    current_content = ""
    current_ts = ""

    def flush():
        nonlocal current_speaker, current_content, current_ts
        if current_speaker and current_content.strip():
            utterances.append(Utterance(
                speaker=current_speaker.strip(),
                content=current_content.strip(),
                timestamp=current_ts,
            ))
        current_content = ""
        current_ts = ""

    for line in lines:
        line = line.rstrip()
        if not line.strip():
            flush()
            continue

        m_ts = TIMESTAMP_SPEAKER_PATTERN.match(line)
        if m_ts:
            flush()
            current_ts, current_speaker, content = m_ts.groups()
            current_content = content
            continue

        m = SPEAKER_PATTERN.match(line)
        if m:
            flush()
            current_speaker, content = m.groups()
            current_content = content
            continue

        if current_speaker:
            current_content += "\n" + line
        else:
            flush()
            current_speaker = "Unknown"
            current_content = line

    flush()

    if not utterances:
        clean = text.strip()
        if clean:
            utterances.append(Utterance(speaker="Unknown", content=clean))

    return utterances, text


def group_by_speaker(utterances: List[Utterance]) -> Dict[str, List[str]]:
    result: Dict[str, List[str]] = {}
    for u in utterances:
        if u.speaker not in result:
            result[u.speaker] = []
        result[u.speaker].append(u.content)
    return result


def _find_all_patterns(text: str, patterns: List[str]) -> List[str]:
    results = []
    seen = set()
    for pat in patterns:
        for m in re.finditer(pat, text):
            item = m.group(0).strip()
            if len(item) > 3 and item not in seen:
                seen.add(item)
                results.append(item)
    return results


def extract_decisions(utterances: List[Utterance], meeting_id: str = "") -> List[Decision]:
    decisions: List[Decision] = []
    for u in utterances:
        found_items = _find_all_patterns(u.content, DECISION_PATTERNS)
        for item_text in found_items:
            decisions.append(Decision(
                id=generate_id("d"),
                content=item_text,
                made_by=u.speaker if u.speaker != "Unknown" else "",
                meeting_id=meeting_id,
            ))
    return decisions


def extract_pendings(utterances: List[Utterance], meeting_id: str = "") -> List[PendingItem]:
    pendings: List[PendingItem] = []
    for u in utterances:
        found_items = _find_all_patterns(u.content, PENDING_PATTERNS)
        for item_text in found_items:
            pendings.append(PendingItem(
                id=generate_id("p"),
                content=item_text,
                question_for=u.speaker if u.speaker != "Unknown" else "",
                meeting_id=meeting_id,
            ))
    return pendings


def _extract_assignee(text: str, known_names: List[str] = None) -> str:
    if known_names:
        for name in known_names:
            if name and len(name) >= 2 and name in text:
                return name

    for pat in ASSIGNEE_PATTERNS:
        m = re.search(pat, text)
        if m:
            candidate = m.group(1).strip()
            if _is_likely_name(candidate):
                return candidate
    return ""


def _is_likely_name(text: str) -> bool:
    if len(text) < 2 or len(text) > 8:
        return False
    if re.search(r"(需要|应该|必须|预计|可能|大概|也许|这边|那边|今天|明天|后天|本周|下周|负责|跟进|处理|完成|提交|准备|提供|发送|确认|联系|安排|落实|推进|执行)", text):
        return False
    if re.match(r"^[那这你我他它她]\s*", text):
        return False
    if re.match(r"^[0-9]+$", text):
        return False
    return True


def _is_question(text: str) -> bool:
    if text.strip().endswith(("?", "？")):
        return True
    if re.search(r"(是否|要不要|能不能|可不可以|行不行|有没有|是不是|请问|请教)", text.strip()):
        return True
    return False


def _is_pending_text(text: str) -> bool:
    return bool(re.search(r"(待确认|待核实|待讨论|待定|需要确认|需要核实|还需讨论|未确定|不确定|后续再|下次再)", text))


def _is_discussion_topic(text: str) -> bool:
    if re.search(r"^(讨论|聊一聊|谈谈|说一下|说下|汇报|介绍|分享).*一下", text):
        return True
    if re.search(r"讨论一下|研究一下|协商一下|沟通一下", text):
        return True
    return False


def _has_action_item(text: str) -> bool:
    return bool(re.search(r"(负责|跟进|处理|完成|提交|准备|提供|发送|确认|联系|安排|落实|推进|执行|需要|要|应该|必须|得|请|麻烦)", text))


def _split_action_items(text: str) -> List[str]:
    items = []

    cleaned_text = re.sub(r"^.*?(?:总结一下|行动项|今天的|本次会议).*?[:：]\s*", "", text, count=1)

    separators = r"[；;]\s*|\n+|\s+[和与及]\s+"
    split_parts = re.split(separators, cleaned_text)

    for part in split_parts:
        part = part.strip()
        if len(part) > 4 and re.search(r"(负责|跟进|处理|完成|提交|准备|提供|发送|确认|联系|安排|落实|推进|执行|需要|要|应该|必须|得|请|麻烦)", part):
            items.append(part)

    if not items:
        if len(text) > 4 and re.search(r"(负责|跟进|处理|完成|提交|准备|提供|发送|确认|联系|安排|落实|推进|执行|需要|要|应该|必须|得|请|麻烦)", text):
            items.append(text.strip())

    return items


def _clean_todo_content(text: str) -> str:
    text = re.sub(r"^(请|麻烦|希望|建议)\s*", "", text)
    text = re.sub(r"^(需要|要|应该|必须|得)\s*", "", text)
    text = re.sub(r"\s*(?:了|哦|啊|呢|吧|嘛)\s*$", "", text)
    text = re.sub(r"[。！？.!?]$", "", text)
    return text.strip()


def extract_todos(utterances: List[Utterance], meeting_id: str = "", meeting_date: str = "", attendees: List[str] = None) -> List[TodoItem]:
    todos: List[TodoItem] = []
    seen_contents = set()

    for u in utterances:
        content = u.content

        action_items = _split_action_items(content)
        for item_text in action_items:
            if _is_question(item_text) or _is_pending_text(item_text) or _is_discussion_topic(item_text):
                continue

            if not _has_action_item(item_text):
                continue

            clean_text = _clean_todo_content(item_text)
            if len(clean_text) < 4:
                continue

            if clean_text in seen_contents:
                continue
            seen_contents.add(clean_text)

            assignee = _extract_assignee(item_text, attendees)
            if not assignee:
                assignee = _extract_assignee(content, attendees)
            if not assignee and u.speaker != "Unknown":
                assignee = u.speaker

            due_date = resolve_due_date(item_text, meeting_date)
            if not due_date:
                due_date = resolve_due_date(content, meeting_date)

            todo = TodoItem(
                id=generate_id("t"),
                content=clean_text,
                assignee=assignee,
                due_date=due_date,
                status="pending",
                priority="medium",
                created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                meeting_id=meeting_id,
            )
            todos.append(todo)

    return todos


def find_keyword(utterances: List[Utterance], keyword: str, case_sensitive: bool = False) -> List[Tuple[str, str]]:
    results = []
    kw = keyword if case_sensitive else keyword.lower()
    for u in utterances:
        content = u.content if case_sensitive else u.content.lower()
        if kw in content:
            results.append((u.speaker, u.content))
    return results


def generate_meeting_summary(meeting) -> str:
    lines = []
    speaker_groups = group_by_speaker(meeting.utterances)
    speakers = list(speaker_groups.keys())
    lines.append(f"本次会议有 {len(speakers)} 位发言人：{', '.join(speakers)}。")
    if meeting.todos:
        lines.append(f"会议共产生 {len(meeting.todos)} 项待办事项。")
    if meeting.decisions:
        lines.append(f"达成 {len(meeting.decisions)} 项决策结论。")
    if meeting.pendings:
        lines.append(f"另有 {len(meeting.pendings)} 项内容待确认。")
    return " ".join(lines)


def generate_full_minutes(meeting) -> str:
    lines = []
    lines.append(f"会议：{meeting.title}")
    lines.append(f"日期：{meeting.date}  {meeting.time}")
    if meeting.location:
        lines.append(f"地点：{meeting.location}")
    if meeting.attendees:
        lines.append(f"参会人：{', '.join(meeting.attendees)}")
    lines.append("")

    if meeting.summary:
        lines.append("## 会议摘要")
        lines.append(meeting.summary)
        lines.append("")

    speaker_groups = group_by_speaker(meeting.utterances)
    if speaker_groups:
        lines.append("## 发言人发言要点")
        for speaker, contents in speaker_groups.items():
            lines.append(f"### {speaker}")
            for c in contents[:3]:
                snippet = c[:200] + ("..." if len(c) > 200 else "")
                lines.append(f"- {snippet}")
            lines.append("")

    if meeting.decisions:
        lines.append("## 决策结论")
        for d in meeting.decisions:
            who = f"（{d.made_by}）" if d.made_by else ""
            lines.append(f"- {d.content}{who}")
        lines.append("")

    if meeting.todos:
        lines.append("## 待办事项")
        for t in meeting.todos:
            parts = [f"- [ ] {t.content}"]
            if t.assignee:
                parts.append(f" 负责人：{t.assignee}")
            if t.due_date:
                parts.append(f" 截止：{t.due_date}")
            lines.append("".join(parts))
        lines.append("")

    if meeting.pendings:
        lines.append("## 待确认事项")
        for p in meeting.pendings:
            who = f"（询问：{p.question_for}）" if p.question_for else ""
            lines.append(f"- {p.content}{who}")
        lines.append("")

    return "\n".join(lines)


def generate_weekly_report_snippet(meetings, from_date: str = "", to_date: str = "", project: str = "") -> str:
    lines = []

    if from_date and to_date:
        proj = f"【{project}】" if project else ""
        lines.append(f"# 周报 {proj} {from_date} ~ {to_date}")
    else:
        lines.append("## 本周会议总结")
    lines.append("")

    projects = {}
    for m in meetings:
        if m.project not in projects:
            projects[m.project] = []
        projects[m.project].append(m)

    lines.append(f"### 会议概览")
    lines.append("")
    for proj_name, proj_meetings in projects.items():
        lines.append(f"**{proj_name}**：共 {len(proj_meetings)} 场")
        for m in proj_meetings:
            lines.append(f"- {m.date} {m.title}")
    lines.append("")

    all_todos = []
    all_decisions = []
    all_pendings = []
    for m in meetings:
        all_todos.extend(m.todos)
        all_decisions.extend(m.decisions)
        all_pendings.extend(m.pendings)

    if all_decisions:
        lines.append("### 🎯 重要决策")
        lines.append("")
        seen = set()
        for d in all_decisions:
            if d.content not in seen:
                seen.add(d.content)
                who = f"（{d.made_by}）" if d.made_by else ""
                lines.append(f"- {d.content}{who}")
        lines.append("")

    in_progress = [t for t in all_todos if t.status != "done"]
    if in_progress:
        lines.append("### 🚀 进行中的任务")
        lines.append("")
        for t in in_progress:
            parts = [f"- [ ] {t.content}"]
            if t.assignee:
                parts.append(f"  **负责人：{t.assignee}**")
            if t.due_date:
                overdue = " ⚠️逾期" if is_date_overdue(t.due_date) else ""
                parts.append(f"  截止：{t.due_date}{overdue}")
            lines.append(" ".join(parts))
        lines.append("")

    done = [t for t in all_todos if t.status == "done"]
    if done:
        lines.append("### ✅ 已完成任务")
        lines.append("")
        for t in done:
            lines.append(f"- [x] {t.content}（{t.assignee or '未指派'}）")
        lines.append("")

    if all_pendings:
        lines.append("### ❓ 待确认事项")
        lines.append("")
        seen = set()
        for p in all_pendings:
            if p.content not in seen:
                seen.add(p.content)
                who = f"（{p.question_for}）" if p.question_for else ""
                lines.append(f"- ❓ {p.content}{who}")
        lines.append("")

    return "\n".join(lines)
