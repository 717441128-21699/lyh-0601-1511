import re
from typing import List, Dict, Tuple, Optional
from datetime import datetime
from .storage import Utterance, TodoItem, Decision, PendingItem, generate_id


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
    r"(?:由|让|找|给|@)\s*([\u4e00-\u9fa5A-Za-z0-9_]{2,10})\s*(?:负责|跟进|处理|完成|做|弄|准备|提供)",
    r"([\u4e00-\u9fa5A-Za-z0-9_]{2,10})\s*(?:负责|来做|跟进一下|处理一下|搞定)",
]

DATE_PATTERNS = [
    r"(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?)",
    r"((?:本周|这周|下周|明天|后天|今天|周末|月底|月初|月中)\s*(?:之前|以前|内)?)",
    r"((?:周[一二三四五六日天]|星期[一二三四五六日天]))",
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


def extract_todos(utterances: List[Utterance], meeting_id: str = "") -> List[TodoItem]:
    todos: List[TodoItem] = []
    for u in utterances:
        content = u.content
        found_items = _find_all_patterns(content, TODO_PATTERNS)
        for item_text in found_items:
            assignee = _extract_assignee(item_text + " " + content)
            due_date = _extract_date(item_text + " " + content)
            todo = TodoItem(
                id=generate_id("t"),
                content=item_text,
                assignee=assignee or u.speaker if u.speaker != "Unknown" else assignee,
                due_date=due_date,
                status="pending",
                priority="medium",
                created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                meeting_id=meeting_id,
            )
            todos.append(todo)
    return todos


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


def _extract_assignee(text: str) -> str:
    for pat in ASSIGNEE_PATTERNS:
        m = re.search(pat, text)
        if m:
            return m.group(1).strip()
    return ""


def _extract_date(text: str) -> str:
    for pat in DATE_PATTERNS:
        m = re.search(pat, text)
        if m:
            raw = m.group(1)
            normalized = _normalize_date(raw)
            if normalized:
                return normalized
    return ""


def _normalize_date(raw: str) -> str:
    raw = raw.strip()
    raw = raw.replace("年", "-").replace("月", "-").replace("日", "").replace("/", "-")
    try:
        if re.match(r"^\d{4}-\d{1,2}-\d{1,2}$", raw):
            parts = raw.split("-")
            return f"{int(parts[0]):04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"
    except ValueError:
        pass
    return raw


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


def generate_weekly_report_snippet(meetings) -> str:
    lines = []
    lines.append("## 本周会议总结")
    lines.append("")
    lines.append(f"共 {len(meetings)} 场会议：")
    for m in meetings:
        lines.append(f"- {m.date} {m.title}（{m.project}）")
    lines.append("")

    all_todos = []
    all_decisions = []
    for m in meetings:
        all_todos.extend(m.todos)
        all_decisions.extend(m.decisions)

    if all_decisions:
        lines.append("### 重要决策")
        for d in all_decisions:
            lines.append(f"- {d.content}")
        lines.append("")

    if all_todos:
        lines.append("### 进行中的任务")
        for t in all_todos:
            if t.status != "done":
                who = f"（{t.assignee}）" if t.assignee else ""
                when = f" [截止 {t.due_date}]" if t.due_date else ""
                lines.append(f"- {t.content}{who}{when}")
        lines.append("")

        done = [t for t in all_todos if t.status == "done"]
        if done:
            lines.append("### 已完成任务")
            for t in done:
                lines.append(f"- ✅ {t.content}")
            lines.append("")

    return "\n".join(lines)
