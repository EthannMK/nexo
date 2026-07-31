from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from sqlmodel import SQLModel, Field


DEFAULT_CATEGORIES = ["meeting", "hackathon", "course_deadline", "exam", "interview", "other"]


class Category(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(unique=True, index=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Priority(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class TaskStatus(str, Enum):
    pending = "pending"
    done = "done"
    # Landed here from an external sync (calendar/etc); excluded from normal
    # views until the user approves or discards it. Unused until sync exists.
    review = "review"


PRIORITY_WEIGHT = {
    Priority.low: 1.0,
    Priority.medium: 2.0,
    Priority.high: 3.5,
    Priority.critical: 5.0,
}


class Recurrence(str, Enum):
    daily = "daily"
    weekdays = "weekdays"
    weekly = "weekly"


class TaskBase(SQLModel):
    title: str
    type: str = Field(default="other", index=True)  # references Category.name
    due_date: datetime
    priority: Priority = Priority.medium
    notes: Optional[str] = None
    status: TaskStatus = TaskStatus.pending
    # Local folder the AI summary is generated from (backend reads it directly).
    folder_path: Optional[str] = None
    recurrence: Optional[Recurrence] = None


class Task(TaskBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    # Populated once calendar sync (Google/Teams) is wired up; unused until then.
    external_source: Optional[str] = Field(default=None, index=True)  # "google_calendar" | "ms_teams"
    external_id: Optional[str] = Field(default=None, index=True)
    synced_at: Optional[datetime] = None
    ai_summary: Optional[str] = None
    ai_summary_updated_at: Optional[datetime] = None
    # All occurrences spawned from the same routine share this key, so
    # streaks can be computed without relying on title matching.
    routine_key: Optional[str] = Field(default=None, index=True)
    completed_at: Optional[datetime] = None


class TaskCreate(TaskBase):
    pass


class TaskUpdate(SQLModel):
    title: Optional[str] = None
    type: Optional[str] = None
    due_date: Optional[datetime] = None
    priority: Optional[Priority] = None
    notes: Optional[str] = None
    status: Optional[TaskStatus] = None
    folder_path: Optional[str] = None
    recurrence: Optional[Recurrence] = None


class CategoryCreate(SQLModel):
    name: str


class Attachment(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="task.id", index=True)
    filename: str
    stored_path: str
    content_type: Optional[str] = None
    size: int = 0
    uploaded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ChatMessage(SQLModel):
    message: str


class BulkPromptRequest(SQLModel):
    prompt: str
    local_now: Optional[str] = None


class Setting(SQLModel, table=True):
    key: str = Field(primary_key=True)
    value: str


class SettingUpdate(SQLModel):
    value: str


class LocationUpdate(SQLModel):
    lat: float
    lon: float


def urgency_score(due_date: datetime, priority: Priority, now: Optional[datetime] = None) -> float:
    """Higher = more urgent. Combines time-to-deadline with priority weight."""
    now = now or datetime.now(timezone.utc)
    if due_date.tzinfo is None:
        due_date = due_date.replace(tzinfo=timezone.utc)
    hours_left = (due_date - now).total_seconds() / 3600
    weight = PRIORITY_WEIGHT[priority]

    if hours_left <= 0:
        return 1000.0 * weight  # overdue: always top, scaled by priority
    # Decay: closer deadlines score higher. +1 avoids div-by-zero, sqrt softens the curve.
    time_score = 100.0 / ((hours_left / 24) + 1) ** 0.5
    return time_score * weight
