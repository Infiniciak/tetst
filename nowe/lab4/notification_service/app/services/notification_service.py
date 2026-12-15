from typing import Any, Protocol

from app.schemas.notification import NotificationEventIn, NotificationRecord


class NotificationNotFoundError(Exception):
    pass


class NotificationRepository(Protocol):
    def all(
        self,
        department_id: int | None = None,
        report_id: int | None = None,
        unread_only: bool = False,
    ) -> list[NotificationRecord]: ...

    def add(self, payload: NotificationEventIn) -> NotificationRecord: ...

    def mark_as_read(
        self, notification_id: int, actor: str
    ) -> NotificationRecord | None: ...


class NotificationService:
    def __init__(self, repository: NotificationRepository) -> None:
        self._repository = repository

    def list_notifications(
        self,
        department_id: int | None = None,
        report_id: int | None = None,
        unread_only: bool = False,
    ) -> list[NotificationRecord]:
        return self._repository.all(
            department_id=department_id,
            report_id=report_id,
            unread_only=unread_only,
        )

    def create_notification(
        self, payload: NotificationEventIn
    ) -> NotificationRecord:
        return self._repository.add(payload)

    def handle_broker_event(self, raw_event: dict[str, Any]) -> NotificationRecord:
        parsed = NotificationEventIn.model_validate(raw_event)
        return self._repository.add(parsed)

    def mark_as_read(
        self, notification_id: int, actor: str
    ) -> NotificationRecord:
        cleaned_actor = actor.strip()
        if not cleaned_actor:
            raise ValueError("Potwierdzenie odczytu wymaga identyfikatora użytkownika.")

        updated = self._repository.mark_as_read(notification_id, actor=cleaned_actor)
        if updated is None:
            raise NotificationNotFoundError(
                f"Powiadomienie o id {notification_id} nie zostało znalezione."
            )
        return updated
