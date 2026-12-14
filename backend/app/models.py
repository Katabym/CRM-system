"""Модели БД."""
from __future__ import annotations

import enum
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base
from .timeutil import now_msk


class Role(str, enum.Enum):
    worker = "worker"        # Работник
    lawyer = "lawyer"        # Юрист (как работник)
    accountant = "accountant"  # Бухгалтер (как работник)
    boss = "boss"            # Руководитель
    manager = "manager"      # Управляющий (шире руководителя по функциям, см. deps)
    admin = "admin"          # Админ


# Группы ролей. Сравнение ролей идёт по этим наборам, а не по «уровням».
ROLE_LABELS_RU: dict[Role, str] = {
    Role.worker: "Работник",
    Role.lawyer: "Юрист",
    Role.accountant: "Бухгалтер",
    Role.boss: "Руководитель",
    Role.manager: "Управляющий",
    Role.admin: "Админ",
}

# Руководство: видит все задачи, сотрудников, выгрузку и статистику.
MANAGEMENT_ROLES: frozenset[Role] = frozenset({Role.boss, Role.manager, Role.admin})
# Администрирование: роли, импорт, создание сотрудников.
ADMIN_ROLES: frozenset[Role] = frozenset({Role.admin})
# Кто может удалять справочники (контрагенты, документы, шаблоны): все, кроме работника.
REFERENCE_DELETE_ROLES: frozenset[Role] = frozenset(
    {Role.lawyer, Role.accountant, Role.boss, Role.manager, Role.admin}
)


class UserStatus(str, enum.Enum):
    pending = "pending"    # зарегистрирован, ждёт подтверждения
    active = "active"      # подтверждён, может входить
    reserve = "reserve"    # в резерве, доступ отключён


class TaskStatus(str, enum.Enum):
    assigned = "assigned"       # назначено (дата постановки = created_at)
    in_progress = "in_progress" # в работе
    done = "done"               # завершена
    cancelled = "cancelled"     # задача снята


# Закрытые задачи: не просрочены, не напоминают о себе, не идут в активную работу.
CLOSED_TASK_STATUSES: frozenset[TaskStatus] = frozenset(
    {TaskStatus.done, TaskStatus.cancelled}
)


class TaskTag(str, enum.Enum):
    urgent = "urgent"    # срочная
    normal = "normal"    # обычная
    regular = "regular"  # регулярная


class Recurrence(str, enum.Enum):
    """Периодичность повторения задачи."""

    none = "none"
    weekly = "weekly"      # еженедельно
    monthly = "monthly"    # ежемесячно
    interval = "interval"  # каждые N дней


class TaskKind(str, enum.Enum):
    normal = "normal"    # обычная задача
    mailing = "mailing"  # задача-рассылка


class TemplateChannel(str, enum.Enum):
    email = "email"
    telegram = "telegram"
    sms = "sms"


class MessageStatus(str, enum.Enum):
    sent = "sent"
    logged = "logged"
    error = "error"
    missing_data = "missing_data"


STATUS_LABELS_RU: dict[TaskStatus, str] = {
    TaskStatus.assigned: "Назначено",
    TaskStatus.in_progress: "В работе",
    TaskStatus.done: "Завершена",
    TaskStatus.cancelled: "Задача снята",
}

TAG_LABELS_RU: dict[TaskTag, str] = {
    TaskTag.urgent: "Срочная",
    TaskTag.normal: "Обычная",
    TaskTag.regular: "Регулярная",
}

RECURRENCE_LABELS_RU: dict[Recurrence, str] = {
    Recurrence.none: "Не повторяется",
    Recurrence.weekly: "Еженедельно",
    Recurrence.monthly: "Ежемесячно",
    Recurrence.interval: "Каждые N дней",
}

# Подписи полей в истории изменений задачи
REVISION_LABELS_RU: dict[str, str] = {
    "title": "Название задачи",
    "description": "Суть задачи",
    "stages": "Реализация задачи",
    "initiator_comment": "Комментарий инициатора",
    "status": "Статус",
    "tag": "Периодичность",
    "deadline": "Дедлайн",
    "assignees": "Ответственные",
    "contractors": "Контрагенты",
    "recurrence": "Повтор задачи",
}


class NotificationType(str, enum.Enum):
    deadline_soon = "deadline_soon"
    overdue = "overdue"
    task_assigned = "task_assigned"    # вам назначили задачу
    task_changed = "task_changed"      # задача изменена
    task_cancelled = "task_cancelled"  # задача снята
    mailing_result = "mailing_result"  # результат рассылки
    ai_missing_data = "ai_missing_data"  # ИИ не смог заполнить поля письма
    project_changed = "project_changed"  # проект переименован/удалён
    agent_report = "agent_report"        # агент подготовил отчёт


# Связь многие-ко-многим: ответственные за задачу
class TaskAssignee(Base):
    __tablename__ = "task_assignees"
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(200))          # Фамилия ИО
    position: Mapped[str] = mapped_column(String(200), default="")  # должность
    birth_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    role: Mapped[Role] = mapped_column(Enum(Role), default=Role.worker)
    status: Mapped[UserStatus] = mapped_column(Enum(UserStatus), default=UserStatus.pending)
    telegram_chat_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    telegram_link_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)  # для SMS
    # выбранная пользователем модель ИИ (см. llm_models)
    llm_model_id: Mapped[int | None] = mapped_column(
        ForeignKey("llm_models.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk)

    created_tasks: Mapped[list["Task"]] = relationship(
        back_populates="creator", foreign_keys="Task.creator_id"
    )


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk)

    tasks: Mapped[list["Task"]] = relationship(back_populates="project")


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(Text)                    # название задачи
    description: Mapped[str] = mapped_column(Text, default="")   # задача (описание)
    stages: Mapped[str] = mapped_column(Text, default="")        # реализация задачи
    tag: Mapped[TaskTag] = mapped_column(Enum(TaskTag), default=TaskTag.normal)
    status: Mapped[TaskStatus] = mapped_column(Enum(TaskStatus), default=TaskStatus.assigned)
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    initiator_comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # ---- Регулярные задачи ----
    recurrence: Mapped[Recurrence] = mapped_column(Enum(Recurrence), default=Recurrence.none)
    recurrence_days: Mapped[int | None] = mapped_column(Integer, nullable=True)  # N для interval
    series_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    next_run_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    recurrence_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # ---- Рассылки ----
    kind: Mapped[TaskKind] = mapped_column(Enum(TaskKind), default=TaskKind.normal)
    mailing_template_id: Mapped[int | None] = mapped_column(
        ForeignKey("message_templates.id"), nullable=True
    )
    mailing_channel: Mapped[str] = mapped_column(String(20), default="")     # email|telegram|sms
    mailing_source: Mapped[str] = mapped_column(String(20), default="contractors")
    mailing_recipients: Mapped[str] = mapped_column(Text, default="")        # ручные адреса
    mailing_vars: Mapped[str] = mapped_column(Text, default="")              # JSON значений
    # защита от повторных уведомлений
    last_notified_day: Mapped[date | None] = mapped_column(Date, nullable=True)

    project: Mapped["Project"] = relationship(back_populates="tasks")
    creator: Mapped["User"] = relationship(back_populates="created_tasks", foreign_keys=[creator_id])
    assignees: Mapped[list["User"]] = relationship(
        secondary="task_assignees", lazy="selectin"
    )
    comments: Mapped[list["Comment"]] = relationship(
        back_populates="task", cascade="all, delete-orphan", lazy="selectin"
    )
    revisions: Mapped[list["TaskRevision"]] = relationship(
        back_populates="task", cascade="all, delete-orphan", lazy="selectin"
    )
    attachments: Mapped[list["Attachment"]] = relationship(
        back_populates="task", cascade="all, delete-orphan", lazy="selectin"
    )
    documents: Mapped[list["Document"]] = relationship(
        secondary="task_documents", lazy="selectin", order_by="Document.id"
    )
    contractors: Mapped[list["Contractor"]] = relationship(
        secondary="task_contractors", lazy="selectin", order_by="Contractor.name"
    )
    mailing_template: Mapped["MessageTemplate | None"] = relationship(
        foreign_keys=[mailing_template_id]
    )


class Comment(Base):
    __tablename__ = "comments"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk)

    task: Mapped["Task"] = relationship(back_populates="comments")
    author: Mapped["User"] = relationship()


class TaskRevision(Base):
    """История изменений задачи: кто, когда и что поменял."""

    __tablename__ = "task_revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(
        ForeignKey("tasks.id", ondelete="CASCADE"), index=True
    )
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    field: Mapped[str] = mapped_column(String(50))
    old_value: Mapped[str] = mapped_column(Text, default="")
    new_value: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk)

    task: Mapped["Task"] = relationship(back_populates="revisions")
    author: Mapped["User"] = relationship()

    @property
    def label(self) -> str:
        return REVISION_LABELS_RU.get(self.field, self.field)


class Attachment(Base):
    __tablename__ = "attachments"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(300))
    path: Mapped[str] = mapped_column(String(500))
    size: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk)

    task: Mapped["Task"] = relationship(back_populates="attachments")


# ---------------------------------------------------------------------------
# Хранилище документов
# ---------------------------------------------------------------------------

class Folder(Base):
    """Папка хранилища. Вложенность через parent_id."""

    __tablename__ = "folders"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("folders.id"), nullable=True, index=True)
    # корневая папка объекта проекта (создаётся автоматически по проекту)
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id"), nullable=True, index=True
    )
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk)


class Document(Base):
    """Документ хранилища. Файл лежит на диске в data/storage/ГГГГ/ММ/uuid.ext."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    folder_id: Mapped[int | None] = mapped_column(ForeignKey("folders.id"), nullable=True, index=True)
    filename: Mapped[str] = mapped_column(String(300))       # как видит пользователь
    stored_name: Mapped[str] = mapped_column(String(400))    # относительный путь на диске
    size: Mapped[int] = mapped_column(Integer, default=0)
    mime: Mapped[str] = mapped_column(String(150), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"), nullable=True, index=True)
    contractor_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk)

    folder: Mapped["Folder | None"] = relationship()
    uploader: Mapped["User | None"] = relationship()


class TaskDocument(Base):
    """Связь задача ↔ документ."""

    __tablename__ = "task_documents"

    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )


# ---------------------------------------------------------------------------
# Контрагенты
# ---------------------------------------------------------------------------

class ContractorStatus(str, enum.Enum):
    active = "active"    # Активен
    waiting = "waiting"  # Ожидает


class Contractor(Base):
    __tablename__ = "contractors"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(300))
    identifiers: Mapped[str] = mapped_column(Text, default="")  # ИНН/ОГРН/ОГРНИП/паспорт
    contacts: Mapped[str] = mapped_column(Text, default="")     # контактные лица
    address: Mapped[str] = mapped_column(Text, default="")
    phone: Mapped[str] = mapped_column(String(100), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    comments: Mapped[str] = mapped_column(Text, default="")
    obligations: Mapped[str] = mapped_column(Text, default="")  # информация об обязательствах
    status: Mapped[ContractorStatus] = mapped_column(
        Enum(ContractorStatus), default=ContractorStatus.active
    )
    telegram_chat_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    telegram_link_code: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    folder_id: Mapped[int | None] = mapped_column(ForeignKey("folders.id"), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk, onupdate=now_msk)

    directions: Mapped[list["ContractorDirection"]] = relationship(
        back_populates="contractor", cascade="all, delete-orphan", lazy="selectin"
    )


class ContractorDirection(Base):
    """Направление деятельности контрагента (может быть несколько)."""

    __tablename__ = "contractor_directions"

    contractor_id: Mapped[int] = mapped_column(
        ForeignKey("contractors.id", ondelete="CASCADE"), primary_key=True
    )
    direction: Mapped[str] = mapped_column(String(50), primary_key=True)

    contractor: Mapped["Contractor"] = relationship(back_populates="directions")


class TaskContractor(Base):
    """Связь задача ↔ контрагент."""

    __tablename__ = "task_contractors"

    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True)
    contractor_id: Mapped[int] = mapped_column(
        ForeignKey("contractors.id", ondelete="CASCADE"), primary_key=True
    )


# ---------------------------------------------------------------------------
# Карточка объекта (один к одному с проектом)
# ---------------------------------------------------------------------------

class ProjectObject(Base):
    __tablename__ = "project_objects"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), unique=True, index=True
    )

    # --- общая информация ---
    address: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(100), default="")          # Жилое / Нежилое / Иное
    area: Mapped[float | None] = mapped_column(Float, nullable=True)     # м²
    purchase_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    purchase_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    market_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    cadastral_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    cadastral_number: Mapped[str] = mapped_column(String(100), default="")
    condition: Mapped[str] = mapped_column(String(100), default="")      # Стройвариант / С отделкой / Меблирован
    status_list: Mapped[str] = mapped_column(Text, default="")           # несколько через ";"
    management: Mapped[str] = mapped_column(String(100), default="")     # Лично / Через посредника
    owner: Mapped[str] = mapped_column(Text, default="")

    # --- аренда ---
    tenant_contractor_id: Mapped[int | None] = mapped_column(
        ForeignKey("contractors.id"), nullable=True
    )
    contract_details: Mapped[str] = mapped_column(Text, default="")       # № и дата
    contract_folder_id: Mapped[int | None] = mapped_column(ForeignKey("folders.id"), nullable=True)
    contract_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    handover_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    contract_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    op_size: Mapped[str] = mapped_column(Text, default="")
    ap_size: Mapped[str] = mapped_column(Text, default="")
    ap_payment_term: Mapped[str] = mapped_column(Text, default="")
    ap_indexation: Mapped[str] = mapped_column(Text, default="")
    maintenance: Mapped[str] = mapped_column(Text, default="")            # ТО
    utilities: Mapped[str] = mapped_column(Text, default="")              # коммунальные услуги
    insurance: Mapped[str] = mapped_column(Text, default="")
    inspection_conditions: Mapped[str] = mapped_column(Text, default="")

    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk, onupdate=now_msk)


# ---------------------------------------------------------------------------
# Письма и шаблоны
# ---------------------------------------------------------------------------

class MessageTemplate(Base):
    __tablename__ = "message_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    channel: Mapped[TemplateChannel] = mapped_column(
        Enum(TemplateChannel), default=TemplateChannel.email
    )
    subject: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk, onupdate=now_msk)


class Message(Base):
    """Журнал отправленных сообщений (вкладка «Письма»)."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id"), nullable=True, index=True)
    template_id: Mapped[int | None] = mapped_column(
        ForeignKey("message_templates.id"), nullable=True
    )
    channel: Mapped[str] = mapped_column(String(20), default="")
    recipient: Mapped[str] = mapped_column(String(300), default="")
    contractor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    subject: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[MessageStatus] = mapped_column(
        Enum(MessageStatus), default=MessageStatus.logged
    )
    error: Mapped[str] = mapped_column(Text, default="")
    sent_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk, index=True)

    task: Mapped["Task | None"] = relationship()
    template: Mapped["MessageTemplate | None"] = relationship()


class AiExtraction(Base):
    """Кэш значений, извлечённых ИИ из документов контрагента.

    Ключ — (контрагент, поле, отпечаток документов): пока документы не менялись,
    модель повторно не вызывается.
    """

    __tablename__ = "ai_extractions"

    id: Mapped[int] = mapped_column(primary_key=True)
    contractor_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    field: Mapped[str] = mapped_column(String(200))
    docs_hash: Mapped[str] = mapped_column(String(64))
    value: Mapped[str] = mapped_column(Text, default="")  # пусто = модель не нашла
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk)

    __table_args__ = (
        UniqueConstraint("contractor_id", "field", "docs_hash", name="uq_ai_extraction"),
    )


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), nullable=True)
    type: Mapped[NotificationType] = mapped_column(Enum(NotificationType))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    sent_email: Mapped[bool] = mapped_column(Boolean, default=False)
    sent_telegram: Mapped[bool] = mapped_column(Boolean, default=False)
    sent_sms: Mapped[bool] = mapped_column(Boolean, default=False)

    # Уникального индекса больше нет: уведомления об изменениях задачи могут
    # совпадать по тексту. Защита от дублей дедлайновых напоминаний — в notifier.


class ExportRecord(Base):
    __tablename__ = "exports"

    id: Mapped[int] = mapped_column(primary_key=True)
    requested_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(20))  # month | period
    period_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    filename: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk)

    user: Mapped["User"] = relationship()


# ---------------------------------------------------------------------------
# Подключённые модели ИИ
# ---------------------------------------------------------------------------

class LlmModel(Base):
    """Модель ИИ, доступная для выбора в чате «Агент»."""

    __tablename__ = "llm_models"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[str] = mapped_column(String(200), unique=True, index=True)  # ID у провайдера
    title: Mapped[str] = mapped_column(String(200))                               # как показывать
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)               # по умолчанию
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk)


# ---------------------------------------------------------------------------
# Задания агента (регулярные отчёты по расписанию)
# ---------------------------------------------------------------------------

class AgentJob(Base):
    """Задание агенту: собрать/проанализировать информацию и отправить отчёт."""

    __tablename__ = "agent_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    prompt: Mapped[str] = mapped_column(Text, default="")
    # ID модели (пусто — модель из настроек)
    model: Mapped[str] = mapped_column(String(200), default="")
    use_web: Mapped[bool] = mapped_column(Boolean, default=True)
    save_to_storage: Mapped[bool] = mapped_column(Boolean, default=False)

    # расписание: monthly | weekly | interval | once
    schedule: Mapped[str] = mapped_column(String(20), default="monthly")
    day_of_month: Mapped[int | None] = mapped_column(Integer, nullable=True)   # 1..28
    day_of_week: Mapped[int | None] = mapped_column(Integer, nullable=True)    # 1=Пн..7=Вс
    interval_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    run_date: Mapped[date | None] = mapped_column(Date, nullable=True)          # для once
    next_run_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)

    # получатели
    recipient_user_ids: Mapped[str] = mapped_column(Text, default="")   # JSON [id, ...]
    recipient_emails: Mapped[str] = mapped_column(Text, default="")     # по одному в строке

    # контекст
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"), nullable=True)
    contractor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    fail_count: Mapped[int] = mapped_column(Integer, default=0)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_status: Mapped[str] = mapped_column(String(30), default="")
    last_error: Mapped[str] = mapped_column(Text, default="")


class AgentRun(Base):
    """Один запуск задания агента."""

    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("agent_jobs.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(20), default="ok")  # ok | error
    report: Mapped[str] = mapped_column(Text, default="")
    sources: Mapped[str] = mapped_column(Text, default="")         # JSON [{url, title}]
    cost: Mapped[float] = mapped_column(Float, default=0.0)        # рубли
    web_searches: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_msk, index=True)
