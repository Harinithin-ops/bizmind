from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import get_settings


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Record:
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Company(Record, Base):
    __tablename__ = "companies"
    name: Mapped[str] = mapped_column(String(160))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    industry: Mapped[str] = mapped_column(String(100))
    profile: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)
    review_note: Mapped[str] = mapped_column(Text, default="")
    llm_enabled: Mapped[bool] = mapped_column(Boolean, default=False)


class CompanyDocument(Record, Base):
    __tablename__ = "company_documents"
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(40))


class User(Record, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(Text, default="")
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)


class Member(Record, Base):
    __tablename__ = "company_users"
    __table_args__ = (UniqueConstraint("company_id", "user_id"),)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), unique=True)
    role: Mapped[str] = mapped_column(String(24))


class Token(Record, Base):
    __tablename__ = "auth_tokens"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    purpose: Mapped[str] = mapped_column(String(20))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Audit(Record, Base):
    __tablename__ = "audit_logs"
    company_id: Mapped[UUID | None] = mapped_column(ForeignKey("companies.id"), index=True)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(80), index=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class Category(Record, Base):
    __tablename__ = "dataset_categories"
    __table_args__ = (UniqueConstraint("company_id", "name"),)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))


class Dataset(Record, Base):
    __tablename__ = "datasets"
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    category_id: Mapped[UUID | None] = mapped_column(ForeignKey("dataset_categories.id"))
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(Text, default="")


class Version(Record, Base):
    __tablename__ = "dataset_versions"
    __table_args__ = (Index("ix_versions_dataset_created", "dataset_id", "created_at"),)
    dataset_id: Mapped[UUID] = mapped_column(ForeignKey("datasets.id"))
    original_name: Mapped[str] = mapped_column(String(255))
    original_key: Mapped[str] = mapped_column(String(255))
    processed_key: Mapped[str] = mapped_column(String(255), default="")
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    schema_info: Mapped[list] = mapped_column(JSON, default=list)
    mappings: Mapped[dict] = mapped_column(JSON, default=dict)
    quality: Mapped[dict] = mapped_column(JSON, default=dict)
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")


class Relationship(Record, Base):
    __tablename__ = "dataset_relationships"
    __table_args__ = (UniqueConstraint("left_id", "right_id", "left_column", "right_column"),)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    left_id: Mapped[UUID] = mapped_column(ForeignKey("dataset_versions.id"))
    right_id: Mapped[UUID] = mapped_column(ForeignKey("dataset_versions.id"))
    left_column: Mapped[str] = mapped_column(String(128))
    right_column: Mapped[str] = mapped_column(String(128))


class Analysis(Record, Base):
    __tablename__ = "analytics_runs"
    version_id: Mapped[UUID] = mapped_column(ForeignKey("dataset_versions.id"), unique=True)
    result: Mapped[dict] = mapped_column(JSON)


class Report(Record, Base):
    __tablename__ = "reports"
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    version_id: Mapped[UUID] = mapped_column(ForeignKey("dataset_versions.id"))
    format: Mapped[str] = mapped_column(String(8))
    filters: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    storage_key: Mapped[str] = mapped_column(String(255), default="")


class Notification(Record, Base):
    __tablename__ = "notifications"
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    title: Mapped[str] = mapped_column(String(150))
    message: Mapped[str] = mapped_column(Text)
    level: Mapped[str] = mapped_column(String(16), default="info")


class NotificationRead(Base):
    __tablename__ = "notification_reads"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    notification_id: Mapped[UUID] = mapped_column(ForeignKey("notifications.id"), primary_key=True)


class ChatMessage(Record, Base):
    __tablename__ = "chat_messages"
    __table_args__ = (Index("ix_chat_user_version_created", "user_id", "version_id", "created_at"),)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    version_id: Mapped[UUID] = mapped_column(ForeignKey("dataset_versions.id"))
    role: Mapped[str] = mapped_column(String(12))
    content: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)


engine = create_engine(get_settings().database_url, pool_pre_ping=True)


if engine.dialect.name == "sqlite":
    @event.listens_for(engine, "connect")
    def sqlite_config(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")


SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db():
    with SessionLocal() as session:
        yield session
