"""Pydantic-схемы запросов и ответов."""
from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from .models import (
    ContractorStatus,
    MessageStatus,
    NotificationType,
    Recurrence,
    Role,
    TaskKind,
    TaskStatus,
    TaskTag,
    TemplateChannel,
    UserStatus,
)


# ---------- Auth / Users ----------
class RegisterIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    position: str = ""
    birth_date: date | None = None
    email: EmailStr
    password: str = Field(min_length=4, max_length=128)
    phone: str | None = None


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserOut"


class UserShort(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    full_name: str
    position: str = ""


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    full_name: str
    position: str = ""
    birth_date: date | None = None
    email: EmailStr
    role: Role
    status: UserStatus
    telegram_chat_id: str | None = None
    phone: str | None = None
    llm_model_id: int | None = None
    created_at: datetime


class UserWithStats(UserOut):
    total_tasks: int = 0
    closed_this_month: int = 0
    overdue_count: int = 0        # открытые задачи с прошедшим дедлайном
    late_done_count: int = 0      # завершённые позже дедлайна


class UserCreateByAdmin(BaseModel):
    full_name: str
    position: str = ""
    birth_date: date | None = None
    email: EmailStr
    password: str = Field(min_length=4, max_length=128)
    phone: str | None = None
    role: Role = Role.worker


class RoleUpdate(BaseModel):
    role: Role


class UserUpdate(BaseModel):
    """Изменение профиля сотрудника (руководство)."""

    full_name: str | None = None
    position: str | None = None
    birth_date: date | None = None
    phone: str | None = None
    email: EmailStr | None = None


# ---------- Projects ----------
class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    is_default: bool


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class ProjectUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


# ---------- Tasks ----------
class CommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    text: str
    created_at: datetime
    author: UserShort


class TaskRevisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    field: str
    label: str = ""
    old_value: str = ""
    new_value: str = ""
    created_at: datetime
    author: UserShort


class AttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    filename: str
    size: int


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    filename: str
    size: int
    mime: str = ""
    description: str = ""
    folder_id: int | None = None
    project_id: int | None = None
    contractor_id: int | None = None
    uploaded_by: int | None = None
    uploader: UserShort | None = None
    created_at: datetime


class DocumentPage(BaseModel):
    items: list[DocumentOut]
    total: int
    page: int
    size: int


class FolderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    parent_id: int | None = None
    project_id: int | None = None
    documents_count: int = 0
    children_count: int = 0


class FolderCreate(BaseModel):
    name: str = Field(min_length=1)
    parent_id: int | None = None


class FolderUpdate(BaseModel):
    name: str | None = None
    parent_id: int | None = None


class DocumentUpdate(BaseModel):
    filename: str | None = None
    description: str | None = None
    folder_id: int | None = None
    project_id: int | None = None
    contractor_id: int | None = None


# ---------- Контрагенты ----------
class ContractorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    identifiers: str = ""
    contacts: str = ""
    address: str = ""
    phone: str = ""
    email: str = ""
    comments: str = ""
    obligations: str = ""
    status: ContractorStatus = ContractorStatus.active
    telegram_chat_id: str | None = None
    folder_id: int | None = None
    directions: list[str] = []
    documents_count: int = 0
    tasks_count: int = 0
    created_at: datetime


class ContractorShort(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    status: ContractorStatus = ContractorStatus.active


class ContractorCreate(BaseModel):
    name: str = Field(min_length=1)
    identifiers: str = ""
    contacts: str = ""
    address: str = ""
    phone: str = ""
    email: str = ""
    comments: str = ""
    obligations: str = ""
    status: ContractorStatus = ContractorStatus.active
    directions: list[str] = []


class ContractorUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    identifiers: str | None = None
    contacts: str | None = None
    address: str | None = None
    phone: str | None = None
    email: str | None = None
    comments: str | None = None
    obligations: str | None = None
    status: ContractorStatus | None = None
    directions: list[str] | None = None


# ---------- Карточка объекта ----------
class ProjectObjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int | None = None
    project_id: int
    address: str = ""
    kind: str = ""
    area: float | None = None
    purchase_date: date | None = None
    purchase_price: float | None = None
    market_price: float | None = None
    cadastral_price: float | None = None
    cadastral_number: str = ""
    condition: str = ""
    statuses: list[str] = []
    management: str = ""
    owner: str = ""
    tenant_contractor_id: int | None = None
    tenant: ContractorShort | None = None
    contract_details: str = ""
    contract_folder_id: int | None = None
    contract_date: date | None = None
    handover_date: date | None = None
    contract_end_date: date | None = None
    op_size: str = ""
    ap_size: str = ""
    ap_payment_term: str = ""
    ap_indexation: str = ""
    maintenance: str = ""
    utilities: str = ""
    insurance: str = ""
    inspection_conditions: str = ""


class ProjectObjectIn(BaseModel):
    address: str | None = None
    kind: str | None = None
    area: float | None = None
    purchase_date: date | None = None
    purchase_price: float | None = None
    market_price: float | None = None
    cadastral_price: float | None = None
    cadastral_number: str | None = None
    condition: str | None = None
    statuses: list[str] | None = None
    management: str | None = None
    owner: str | None = None
    tenant_contractor_id: int | None = None
    contract_details: str | None = None
    contract_folder_id: int | None = None
    contract_date: date | None = None
    handover_date: date | None = None
    contract_end_date: date | None = None
    op_size: str | None = None
    ap_size: str | None = None
    ap_payment_term: str | None = None
    ap_indexation: str | None = None
    maintenance: str | None = None
    utilities: str | None = None
    insurance: str | None = None
    inspection_conditions: str | None = None


class TaskListItem(BaseModel):
    """Строка в таблице задач."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    project: ProjectOut | None = None
    title: str
    tag: TaskTag
    status: TaskStatus
    deadline: date | None = None
    created_at: datetime
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    creator: UserShort
    assignees: list[UserShort] = []
    recurrence: Recurrence = Recurrence.none
    recurrence_days: int | None = None
    series_id: int | None = None
    next_run_date: date | None = None
    recurrence_active: bool = True
    kind: TaskKind = TaskKind.normal


class TaskDetail(TaskListItem):
    description: str = ""
    stages: str = ""
    initiator_comment: str = ""
    completed_at: datetime | None = None
    comments: list[CommentOut] = []
    revisions: list[TaskRevisionOut] = []
    attachments: list[AttachmentOut] = []
    documents: list[DocumentOut] = []
    contractors: list[ContractorShort] = []
    days_left: int | None = None  # оставшийся срок до дедлайна (может быть < 0)
    # права текущего пользователя (считает сервер)
    can_edit: bool = False
    can_comment: bool = False
    can_delete: bool = False
    kind: TaskKind = TaskKind.normal
    mailing_template_id: int | None = None
    mailing_template_name: str | None = None
    mailing_channel: str = ""
    mailing_source: str = "contractors"
    mailing_recipients: str = ""
    mailing_vars: dict = {}


class TaskCreate(BaseModel):
    project_id: int
    title: str = Field(min_length=1)   # без ограничения длины
    description: str = ""
    stages: str = ""
    tag: TaskTag = TaskTag.normal
    deadline: date | None = None
    initiator_comment: str = ""
    assignee_ids: list[int] = []
    contractor_ids: list[int] = []
    recurrence: Recurrence = Recurrence.none
    recurrence_days: int | None = Field(default=None, ge=1, le=3650)
    kind: TaskKind = TaskKind.normal
    mailing_template_id: int | None = None
    mailing_channel: str = ""
    mailing_source: str = "contractors"
    mailing_recipients: str = ""
    mailing_vars: dict | None = None


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1)
    description: str | None = None
    stages: str | None = None
    tag: TaskTag | None = None
    status: TaskStatus | None = None
    deadline: date | None = None
    initiator_comment: str | None = None
    assignee_ids: list[int] | None = None
    contractor_ids: list[int] | None = None
    recurrence: Recurrence | None = None
    recurrence_days: int | None = Field(default=None, ge=1, le=3650)
    recurrence_active: bool | None = None
    kind: TaskKind | None = None
    mailing_template_id: int | None = None
    mailing_channel: str | None = None
    mailing_source: str | None = None
    mailing_recipients: str | None = None
    mailing_vars: dict | None = None


class CommentCreate(BaseModel):
    text: str = Field(min_length=1)


# ---------- Шаблоны писем ----------
class TemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    channel: TemplateChannel
    subject: str = ""
    body: str = ""
    updated_at: datetime
    used_in_tasks: int = 0


class TemplateCreate(BaseModel):
    name: str = Field(min_length=1)
    channel: TemplateChannel = TemplateChannel.email
    subject: str = ""
    body: str = ""


class TemplateUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    channel: TemplateChannel | None = None
    subject: str | None = None
    body: str | None = None


# ---------- Журнал писем ----------
class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    task_id: int | None = None
    template_id: int | None = None
    channel: str = ""
    recipient: str = ""
    contractor_id: int | None = None
    subject: str = ""
    body: str = ""
    status: MessageStatus = MessageStatus.logged
    error: str = ""
    sent_by: int | None = None
    created_at: datetime


class MessagePage(BaseModel):
    items: list[MessageOut]
    total: int
    page: int
    size: int


# ---------- Notifications ----------
class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    type: NotificationType
    message: str
    created_at: datetime
    is_read: bool
    task_id: int | None = None


class TelegramLinkOut(BaseModel):
    code: str
    bot_username: str | None = None
    instructions: str


# ---------- Exports ----------
class ExportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    period_from: date | None = None
    period_to: date | None = None
    filename: str
    created_at: datetime


class PeriodIn(BaseModel):
    date_from: date
    date_to: date


# ---------- Stats ----------
class StatsOut(BaseModel):
    total: int
    assigned: int
    in_progress: int
    done: int
    done_this_month: int
    overdue: int
    due_soon: int  # дедлайн в ближайшие 2 дня
    by_project: list[dict]


# ---------- Задания агента ----------
class AgentJobOut(BaseModel):
    id: int
    title: str
    prompt: str = ""
    model: str = ""
    use_web: bool = True
    save_to_storage: bool = False
    schedule: str = "monthly"
    day_of_month: int | None = None
    day_of_week: int | None = None
    interval_days: int | None = None
    run_date: date | None = None
    next_run_date: date | None = None
    recipient_user_ids: list[int] = []
    recipient_emails: str = ""
    project_id: int | None = None
    contractor_id: int | None = None
    is_active: bool = True
    created_by: int | None = None
    created_at: datetime
    last_run_at: datetime | None = None
    last_status: str = ""
    last_error: str = ""
    project_name: str | None = None
    contractor_name: str | None = None


class AgentJobIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    prompt: str = ""
    model: str = ""
    use_web: bool = True
    save_to_storage: bool = False
    schedule: str = "monthly"
    day_of_month: int | None = Field(default=None, ge=1, le=28)
    day_of_week: int | None = Field(default=None, ge=1, le=7)
    interval_days: int | None = Field(default=None, ge=1, le=365)
    run_date: date | None = None
    recipient_user_ids: list[int] = []
    recipient_emails: str = ""
    project_id: int | None = None
    contractor_id: int | None = None
    is_active: bool = True


class AgentJobUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    prompt: str | None = None
    model: str | None = None
    use_web: bool | None = None
    save_to_storage: bool | None = None
    schedule: str | None = None
    day_of_month: int | None = Field(default=None, ge=1, le=28)
    day_of_week: int | None = Field(default=None, ge=1, le=7)
    interval_days: int | None = Field(default=None, ge=1, le=365)
    run_date: date | None = None
    recipient_user_ids: list[int] | None = None
    recipient_emails: str | None = None
    project_id: int | None = None
    contractor_id: int | None = None
    is_active: bool | None = None


class AgentRunOut(BaseModel):
    id: int
    job_id: int
    status: str = "ok"
    report: str = ""
    sources: list[dict] = []
    cost: float = 0.0
    web_searches: int = 0
    error: str = ""
    created_at: datetime


# ---------- Модели ИИ ----------
class LlmModelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    model_id: str
    title: str
    is_active: bool = False
    created_at: datetime


class LlmModelIn(BaseModel):
    model_id: str = Field(min_length=1, max_length=200)
    title: str = Field(default="", max_length=200)


class LlmModelUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    is_active: bool | None = None


class LlmSelectIn(BaseModel):
    id: int | None = None


TokenOut.model_rebuild()
