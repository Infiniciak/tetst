import threading

from app.schemas.report import Report, ReportCreate, ReportStatus, assert_transition


class InMemoryReportRepository:
    def __init__(self) -> None:
        self._items: list[Report] = []
        self._next_id = 1
        self._lock = threading.Lock()

    def all(self) -> list[Report]:
        with self._lock:
            return list(self._items)

    def get(self, report_id: int) -> Report | None:
        with self._lock:
            for item in self._items:
                if item.id == report_id:
                    return item
        return None

    def find_by_desc(self, description: str) -> Report | None:
        needle = description.strip().lower()
        with self._lock:
            for item in self._items:
                if item.description.strip().lower() == needle:
                    return item
        return None

    def add(self, data: ReportCreate) -> Report:
        with self._lock:
            created = Report(
                id=self._next_id,
                department_id=data.department_id,
                reported_by=data.reported_by,
                report_type=data.report_type,
                description=data.description,
                status="unsolved",
                assigned_to=None,
            )
            self._items.append(created)
            self._next_id += 1
            return created

    def update_status(
        self,
        report_id: int,
        status: ReportStatus,
        actor: str | None = None,
    ) -> Report | None:
        with self._lock:
            for idx, item in enumerate(self._items):
                if item.id != report_id:
                    continue

                if item.status == status:
                    raise ValueError("Nowy status musi różnić się od poprzedniego.")
                assert_transition(item.status, status)

                assigned_to = item.assigned_to
                if status == "during":
                    cleaned_actor = (actor or "").strip()
                    if not cleaned_actor:
                        raise ValueError("Przejście w 'during' wymaga przypisanego technika.")
                    assigned_to = cleaned_actor
                elif status == "unsolved":
                    assigned_to = None

                updated = item.model_copy(
                    update={"status": status, "assigned_to": assigned_to}
                )
                self._items[idx] = updated
                return updated
        return None

    def delete(self, report_id: int) -> bool:
        with self._lock:
            for idx, item in enumerate(self._items):
                if item.id == report_id:
                    self._items.pop(idx)
                    return True
        return False
