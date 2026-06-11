import json
import os
from datetime import datetime, date
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict, Any


@dataclass
class Speaker:
    name: str
    role: str = ""


@dataclass
class Utterance:
    speaker: str
    content: str
    timestamp: str = ""


@dataclass
class TodoItem:
    id: str
    content: str
    assignee: str = ""
    due_date: str = ""
    status: str = "pending"
    priority: str = "medium"
    created_at: str = ""
    meeting_id: str = ""

    def is_overdue(self) -> bool:
        if not self.due_date or self.status == "done":
            return False
        try:
            due = datetime.strptime(self.due_date, "%Y-%m-%d").date()
            return date.today() > due
        except ValueError:
            return False


@dataclass
class Decision:
    id: str
    content: str
    made_by: str = ""
    meeting_id: str = ""


@dataclass
class PendingItem:
    id: str
    content: str
    question_for: str = ""
    meeting_id: str = ""


@dataclass
class Meeting:
    id: str
    title: str
    project: str
    date: str
    time: str = ""
    location: str = ""
    attendees: List[str] = field(default_factory=list)
    utterances: List[Utterance] = field(default_factory=list)
    todos: List[TodoItem] = field(default_factory=list)
    decisions: List[Decision] = field(default_factory=list)
    pendings: List[PendingItem] = field(default_factory=list)
    summary: str = ""
    raw_text: str = ""


@dataclass
class ProjectConfig:
    name: str
    members: List[str] = field(default_factory=list)
    default_location: str = ""


class Storage:
    DATA_DIR = ".meeting_minutes"
    MEETINGS_DIR = "meetings"
    CONFIG_FILE = "config.json"
    INDEX_FILE = "index.json"

    def __init__(self, base_path: str = "."):
        self.base_path = os.path.abspath(base_path)
        self.data_dir = os.path.join(self.base_path, self.DATA_DIR)
        self.meetings_dir = os.path.join(self.data_dir, self.MEETINGS_DIR)
        self.config_path = os.path.join(self.data_dir, self.CONFIG_FILE)
        self.index_path = os.path.join(self.data_dir, self.INDEX_FILE)

    def is_initialized(self) -> bool:
        return os.path.exists(self.data_dir) and os.path.exists(self.config_path)

    def init_project(self, project_name: str, members: List[str] = None) -> ProjectConfig:
        os.makedirs(self.data_dir, exist_ok=True)
        os.makedirs(self.meetings_dir, exist_ok=True)
        config = ProjectConfig(name=project_name, members=members or [])
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(asdict(config), f, ensure_ascii=False, indent=2)
        with open(self.index_path, "w", encoding="utf-8") as f:
            json.dump({"meetings": []}, f, ensure_ascii=False, indent=2)
        return config

    def get_config(self) -> Optional[ProjectConfig]:
        if not os.path.exists(self.config_path):
            return None
        with open(self.config_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return ProjectConfig(**data)

    def save_config(self, config: ProjectConfig) -> None:
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(asdict(config), f, ensure_ascii=False, indent=2)

    def _meeting_path(self, meeting_id: str) -> str:
        return os.path.join(self.meetings_dir, f"{meeting_id}.json")

    def list_meeting_ids(self) -> List[str]:
        if not os.path.exists(self.index_path):
            return []
        with open(self.index_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [m["id"] for m in data.get("meetings", [])]

    def save_meeting(self, meeting: Meeting) -> None:
        os.makedirs(self.meetings_dir, exist_ok=True)
        with open(self._meeting_path(meeting.id), "w", encoding="utf-8") as f:
            json.dump(asdict(meeting), f, ensure_ascii=False, indent=2)
        self._update_index(meeting.id, meeting.title, meeting.project, meeting.date)

    def _update_index(self, meeting_id: str, title: str, project: str, date_str: str) -> None:
        if not os.path.exists(self.index_path):
            data = {"meetings": []}
        else:
            with open(self.index_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        meetings = data.get("meetings", [])
        found = False
        for m in meetings:
            if m["id"] == meeting_id:
                m["title"] = title
                m["project"] = project
                m["date"] = date_str
                found = True
                break
        if not found:
            meetings.append({
                "id": meeting_id,
                "title": title,
                "project": project,
                "date": date_str,
            })
        data["meetings"] = meetings
        with open(self.index_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def load_meeting(self, meeting_id: str) -> Optional[Meeting]:
        path = self._meeting_path(meeting_id)
        if not os.path.exists(path):
            return None
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return self._dict_to_meeting(data)

    def _dict_to_meeting(self, data: Dict[str, Any]) -> Meeting:
        utterances = [Utterance(**u) for u in data.get("utterances", [])]
        todos = [TodoItem(**t) for t in data.get("todos", [])]
        decisions = [Decision(**d) for d in data.get("decisions", [])]
        pendings = [PendingItem(**p) for p in data.get("pendings", [])]
        return Meeting(
            id=data["id"],
            title=data["title"],
            project=data["project"],
            date=data["date"],
            time=data.get("time", ""),
            location=data.get("location", ""),
            attendees=data.get("attendees", []),
            utterances=utterances,
            todos=todos,
            decisions=decisions,
            pendings=pendings,
            summary=data.get("summary", ""),
            raw_text=data.get("raw_text", ""),
        )

    def list_meetings(self, project: Optional[str] = None) -> List[Meeting]:
        ids = self.list_meeting_ids()
        meetings = []
        for mid in ids:
            m = self.load_meeting(mid)
            if m:
                if project is None or m.project == project:
                    meetings.append(m)
        meetings.sort(key=lambda x: x.date, reverse=True)
        return meetings

    def delete_meeting(self, meeting_id: str) -> bool:
        path = self._meeting_path(meeting_id)
        if os.path.exists(path):
            os.remove(path)
        if os.path.exists(self.index_path):
            with open(self.index_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            data["meetings"] = [m for m in data.get("meetings", []) if m["id"] != meeting_id]
            with open(self.index_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        return True


def generate_id(prefix: str = "m") -> str:
    now = datetime.now()
    return f"{prefix}_{now.strftime('%Y%m%d_%H%M%S')}_{now.microsecond % 1000:03d}"
