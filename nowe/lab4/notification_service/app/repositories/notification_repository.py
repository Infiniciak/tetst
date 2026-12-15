from datetime import datetime, timezone
import threading

from app.schemas.notification import (
    EVENT_PRIORITY,
    NotificationEventIn,
    NotificationRecord,
)


class InMemoryNotificationRepository:
    def __init__(self) -> None:
        self._items: list[NotificationRecord] = []
        self._seen_event_ids: set[str] = set()
        self._next_id = 1
        self._lock = threading.Lock()

    def all(
        self,
        department_id: int | None = None,
        report_id: int | None = None,
        unread_only: bool = False,
    ) -> list[NotificationRecord]:
        with self._lock:
            results = list(self._items)
        if department_id is not None:
            results = [n for n in results if n.department_id == department_id]
        if report_id is not None:
            results = [n for n in results if n.report_id == report_id]
        if unread_only:
            results = [n for n in results if not n.is_read]
        return results

    def add(self, payload: NotificationEventIn) -> NotificationRecord:
        event_id = str(payload.event_id)
        with self._lock:
            if event_id in self._seen_event_ids:
                for existing in self._items:
                    if existing.event_id == event_id:
                        return existing

            record = NotificationRecord(
                id=self._next_id,
                event_id=event_id,
                received_at=datetime.now(timezone.utc),
                occurred_at=payload.occurred_at,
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
            self._items.append(record)
            self._seen_event_ids.add(event_id)
            self._next_id += 1
            return record

    def mark_as_read(
        self, notification_id: int, actor: str
    ) -> NotificationRecord | None:
        with self._lock:
            for idx, item in enumerate(self._items):
                if item.id == notification_id:
                    if item.is_read:
                        return item
                    updated = item.model_copy(
                        update={
                            "is_read": True,
                            "acknowledged_by": actor,
                            "acknowledged_at": datetime.now(timezone.utc),
                        }
                    )
                    self._items[idx] = updated
                    return updated
        return None
