"""Owner-scoped report versions and transactional generation leases."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database.models import ReportGenerationClaim, SpendingReportRecord


@dataclass(frozen=True)
class StoredReport:
    id: UUID
    user_id: UUID
    month: str
    fingerprint: str
    payload: dict[str, Any]
    generated_at: datetime


def stored(record: SpendingReportRecord) -> StoredReport:
    return StoredReport(
        record.id,
        record.user_id,
        record.month,
        record.fingerprint,
        record.payload,
        record.generated_at,
    )


class ReportRepository:
    """Each operation ends its transaction before inference or response delivery."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def find_matching(self, owner: UUID, month: str, fingerprint: str) -> StoredReport | None:
        record = await self.session.scalar(
            select(SpendingReportRecord)
            .where(
                SpendingReportRecord.user_id == owner,
                SpendingReportRecord.month == month,
                SpendingReportRecord.fingerprint == fingerprint,
            )
            .order_by(SpendingReportRecord.generated_at.desc(), SpendingReportRecord.id.desc())
            .limit(1)
        )
        result = stored(record) if record is not None else None
        await self.session.rollback()
        return result

    async def claim(
        self,
        owner: UUID,
        month: str,
        variant: str,
        token: UUID,
        now: datetime,
        lease_until: datetime,
    ) -> bool:
        statement = (
            insert(ReportGenerationClaim)
            .values(
                user_id=owner,
                month=month,
                variant=variant,
                token=token,
                lease_until=lease_until,
            )
            .on_conflict_do_update(
                index_elements=["user_id", "month", "variant"],
                set_={"token": token, "lease_until": lease_until},
                where=ReportGenerationClaim.lease_until <= now,
            )
            .returning(ReportGenerationClaim.token)
        )
        result = await self.session.scalar(statement)
        await self.session.commit()
        return result == token

    async def save(
        self,
        owner: UUID,
        month: str,
        variant: str,
        token: UUID,
        fingerprint: str,
        prompt_version: str,
        snapshot: dict[str, Any],
        payload: dict[str, Any],
        now: datetime,
    ) -> StoredReport | None:
        claim = await self.session.scalar(
            select(ReportGenerationClaim)
            .where(
                ReportGenerationClaim.user_id == owner,
                ReportGenerationClaim.month == month,
                ReportGenerationClaim.variant == variant,
            )
            .with_for_update()
        )
        if claim is None or claim.token != token:
            await self.session.rollback()
            return None
        record = SpendingReportRecord(
            id=uuid4(),
            user_id=owner,
            month=month,
            fingerprint=fingerprint,
            prompt_version=prompt_version,
            input_snapshot=snapshot,
            payload=payload,
            status=payload["status"],
            model=payload["model"],
            generated_at=now,
        )
        self.session.add(record)
        await self.session.execute(
            delete(ReportGenerationClaim).where(
                ReportGenerationClaim.user_id == owner,
                ReportGenerationClaim.month == month,
                ReportGenerationClaim.variant == variant,
                ReportGenerationClaim.token == token,
            )
        )
        result = stored(record)
        await self.session.commit()
        return result

    async def release(self, owner: UUID, month: str, variant: str, token: UUID) -> None:
        await self.session.rollback()
        await self.session.execute(
            delete(ReportGenerationClaim).where(
                ReportGenerationClaim.user_id == owner,
                ReportGenerationClaim.month == month,
                ReportGenerationClaim.variant == variant,
                ReportGenerationClaim.token == token,
            )
        )
        await self.session.commit()

    async def history(
        self, owner: UUID, month: str | None, limit: int = 10
    ) -> list[dict[str, Any]]:
        query = select(
            SpendingReportRecord.id,
            SpendingReportRecord.month,
            SpendingReportRecord.status,
            SpendingReportRecord.model,
            SpendingReportRecord.generated_at,
        ).where(SpendingReportRecord.user_id == owner)
        if month is not None:
            query = query.where(SpendingReportRecord.month == month)
        rows = (
            await self.session.execute(
                query.order_by(
                    SpendingReportRecord.generated_at.desc(),
                    SpendingReportRecord.id.desc(),
                ).limit(limit)
            )
        ).all()
        result = [
            {
                "id": str(row.id),
                "month": row.month,
                "status": row.status,
                "model": row.model,
                "generated_at": row.generated_at.isoformat(),
            }
            for row in rows
        ]
        await self.session.rollback()
        return result

    async def find_id(self, owner: UUID, report_id: UUID) -> StoredReport | None:
        record = await self.session.scalar(
            select(SpendingReportRecord).where(
                SpendingReportRecord.user_id == owner,
                SpendingReportRecord.id == report_id,
            )
        )
        result = stored(record) if record is not None else None
        await self.session.rollback()
        return result
