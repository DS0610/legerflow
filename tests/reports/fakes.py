"""In-memory repository contract; PostgreSQL claim semantics have separate opt-in tests."""

from copy import deepcopy
from uuid import uuid4

from backend.database.repositories.spending_reports import ReportRepository, StoredReport


class MemoryReports(ReportRepository):
    def __init__(self):
        self.records = []
        self.claims = {}
        self.fail_save = False

    async def find_matching(self, owner, month, fingerprint):
        matches = [
            record
            for record in self.records
            if record.user_id == owner
            and record.month == month
            and record.fingerprint == fingerprint
        ]
        return matches[-1] if matches else None

    async def claim(self, owner, month, variant, token, now, lease_until):
        key = (owner, month, variant)
        existing = self.claims.get(key)
        if existing and existing[1] > now:
            return False
        self.claims[key] = (token, lease_until)
        return True

    async def save(
        self, owner, month, variant, token, fingerprint, prompt_version, snapshot, payload, now
    ):
        if self.fail_save:
            raise OSError("synthetic persistence failure")
        key = (owner, month, variant)
        if self.claims.get(key, (None,))[0] != token:
            return None
        record = StoredReport(uuid4(), owner, month, fingerprint, deepcopy(payload), now)
        self.records.append(record)
        self.claims.pop(key, None)
        return record

    async def release(self, owner, month, variant, token):
        key = (owner, month, variant)
        if self.claims.get(key, (None,))[0] == token:
            self.claims.pop(key)

    async def history(self, owner, month, limit=10):
        return [
            {
                "id": str(record.id),
                "month": record.month,
                "status": record.payload["status"],
                "model": record.payload["model"],
                "generated_at": record.generated_at.isoformat(),
            }
            for record in reversed(self.records)
            if record.user_id == owner and (month is None or record.month == month)
        ][:limit]

    async def find_id(self, owner, report_id):
        return next(
            (
                record
                for record in self.records
                if record.user_id == owner and record.id == report_id
            ),
            None,
        )
