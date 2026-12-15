from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Integer, String, select, create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.schemas.notification import (
    EVENT_PRIORITY,
    NotificationEventIn,
    NotificationRecord,
)


class Base(DeclarativeBase):
    pass


class NotificationRow(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False, index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="normal")
    report_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    department_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    previous_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    message: Mapped[str] = mapped_column(String(1000), nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    acknowledged_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _to_record(row: NotificationRow) -> NotificationRecord:
    return NotificationRecord.model_validate(
        {
            "id": row.id,
            "event_id": row.event_id,
            "received_at": _as_utc(row.received_at),
            "occurred_at": _as_utc(row.occurred_at),
            "event_type": row.event_type,
            "priority": row.priority,
            "report_id": row.report_id,
            "department_id": row.department_id,
            "previous_status": row.previous_status,
            "status": row.status,
            "message": row.message,
            "is_read": row.is_read,
            "acknowledged_by": row.acknowledged_by,
            "acknowledged_at": _as_utc(row.acknowledged_at),
        }
    )


class SqliteNotificationRepository:
    def __init__(
        self,
        sessions: sessionmaker | None = None,
        *,
        database_url: str | None = None,
    ) -> None:
        if sessions is not None:
            self.sessions = sessions
            return

        url = database_url or "sqlite:///./notifications.db"
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        engine = create_engine(url, connect_args=connect_args)
        Base.metadata.create_all(bind=engine)
        self.sessions = sessionmaker(bind=engine, expire_on_commit=False)

    def all(
        self,
        department_id: int | None = None,
        report_id: int | None = None,
        unread_only: bool = False,
    ) -> list[NotificationRecord]:
        stmt = select(NotificationRow)
        if department_id is not None:
            stmt = stmt.where(NotificationRow.department_id == department_id)
        if report_id is not None:
            stmt = stmt.where(NotificationRow.report_id == report_id)
        if unread_only:
            stmt = stmt.where(NotificationRow.is_read.is_(False))
        stmt = stmt.order_by(NotificationRow.id.asc())

        with self.sessions() as session:
            rows = session.scalars(stmt).all()
            return [_to_record(row) for row in rows]

    def add(self, payload: NotificationEventIn) -> NotificationRecord:
        event_id = str(payload.event_id)
        try:
            with self.sessions.begin() as session:
                existing = session.scalars(
                    select(NotificationRow).where(NotificationRow.event_id == event_id)
                ).first()
                if existing is not None:
                    return _to_record(existing)

                row = NotificationRow(
                    event_id=event_id,
                    received_at=datetime.now(timezone.utc),
                    occurred_at=_as_utc(payload.occurred_at),
                    event_type=payload.event_type,
                    priority=EVENT_PRIORITY[payload.event_type],
                    report_id=payload.report_id,
                    department_id=payload.department_id,
                    previous_status=payload.previous_status,
                    status=payload.status,
                    message=payload.message,
                    is_read=False,
                    acknowledged_by=None,
                    acknowledged_at=None,
                )
                session.add(row)
                session.flush()
                return _to_record(row)
        except IntegrityError:
            with self.sessions() as session:
                existing = session.scalars(
                    select(NotificationRow).where(NotificationRow.event_id == event_id)
                ).one()
                return _to_record(existing)

    def mark_as_read(
        self, notification_id: int, actor: str
    ) -> NotificationRecord | None:
        with self.sessions.begin() as session:
            row = session.get(NotificationRow, notification_id)
            if row is None:
                return None
            if row.is_read:
                return _to_record(row)

            row.is_read = True
            row.acknowledged_by = actor
            row.acknowledged_at = datetime.now(timezone.utc)
            session.flush()
            return _to_record(row)
