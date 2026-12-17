"""Development-only fictional MyData persona; every balance change has two postings."""

import asyncio
import calendar
import getpass
import os
from dataclasses import dataclass
from datetime import UTC, date, datetime
from random import Random
from uuid import NAMESPACE_URL, UUID, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.auth.passwords import hash_password
from backend.database.config import DatabaseSettings
from backend.database.models import Account, FinancialProfile, User
from backend.database.repositories.ledger import ensure_clearing_account, post_movement
from backend.database.seed import DEMO_ISSUER, SeedSettings
from backend.database.session import Database

EMAIL = "seoyeon.demo@example.invalid"
SUBJECT = "mydata-seoyeon-v1"
SEOUL = ZoneInfo("Asia/Seoul")


def identifier(name: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"{DEMO_ISSUER}/{SUBJECT}/{name}")


@dataclass(frozen=True)
class DemoEvent:
    key: str
    occurred_at: datetime
    amount: str
    merchant: str
    category: str
    income: bool = False
    saving: bool = False


def demo_events(
    today: date,
    months: int = 3,
    *,
    include_current: bool = False,
    as_of: datetime | None = None,
) -> list[DemoEvent]:
    """Stable complete months, optionally followed by the observed current month."""
    if not 1 <= months <= 12:
        raise ValueError("Demo month count must be between 1 and 12")
    events = []
    first_month = today.year * 12 + today.month - 1 - months
    if as_of is not None and (as_of.tzinfo is None or as_of.astimezone(SEOUL).date() != today):
        raise ValueError("Demo timestamp must be timezone-aware and match the selected date")
    for index in range(first_month, first_month + months + int(include_current)):
        year, month_index = divmod(index, 12)
        month = month_index + 1
        rng = Random(index)

        def event(
            day: int,
            suffix: str,
            amount: int,
            merchant: str,
            category: str,
            *,
            income: bool = False,
            saving: bool = False,
            year: int = year,
            month: int = month,
        ) -> None:
            hour = {"salary": 9, "lunch": 12, "coffee": 15, "groceries": 18}.get(suffix, 10)
            timestamp = datetime(year, month, day, hour, tzinfo=SEOUL).astimezone(UTC)
            events.append(
                DemoEvent(
                    f"{year}-{month:02d}/{day}/{suffix}",
                    timestamp,
                    str(amount),
                    merchant,
                    category,
                    income,
                    saving,
                )
            )

        event(1, "salary", 3_400_000, "가상 디자인 스튜디오 급여", "급여", income=True)
        event(2, "rent", 650_000, "가상 임대인 월세", "주거")
        event(3, "saving", 800_000, "저축 통장으로 모으기", "저축", saving=True)
        event(5, "transport", 65_000, "가상 교통패스", "교통")
        event(8, "utilities", 95_000, "가상 공과금", "주거")
        event(10, "phone", 49_000, "가상 모바일", "통신")
        event(15, "subscription", 24_900, "가상 콘텐츠 구독", "구독")
        event(20, "shopping", rng.choice([89_000, 129_000, 159_000]), "가상 라이프숍", "쇼핑")
        event(22, "health", 35_000, "가상 건강의원", "건강")
        event(24, "leisure", 48_000, "가상 문화공간", "여가")
        for day in range(1, calendar.monthrange(year, month)[1] + 1):
            weekday = date(year, month, day).weekday()
            if weekday < 5:
                event(
                    day,
                    "lunch",
                    rng.choice([9_000, 11_000, 12_000, 13_000]),
                    "가상 오피스식당",
                    "식비",
                )
            if weekday in (0, 1, 3, 5):
                event(day, "coffee", rng.choice([4_500, 5_000, 5_500]), "가상 동네카페", "카페")
            if weekday == 6:
                event(
                    day,
                    "groceries",
                    rng.choice([38_000, 46_000, 52_000]),
                    "가상 동네마트",
                    "장보기",
                )
    return sorted(
        (
            item
            for item in events
            if item.occurred_at.astimezone(SEOUL).date() <= today
            and (as_of is None or item.occurred_at <= as_of)
        ),
        key=lambda item: (item.occurred_at, 0 if item.income else 1, item.key),
    )


async def seed_persona(session: AsyncSession, password: str, today: date) -> dict[str, int]:
    if len(password) < 6 or len(password) > 128:
        raise ValueError("Demo password must contain 6 to 128 characters")
    user_id = identifier("user")
    # This claim is our ownership marker; never adopt or reset an existing email account.
    await session.execute(
        insert(User)
        .values(
            id=user_id,
            email=EMAIL,
            password_hash=hash_password(password),
            auth_issuer=DEMO_ISSUER,
            auth_subject=SUBJECT,
        )
        .on_conflict_do_nothing()
    )
    user = await session.get(User, user_id)
    if (
        user is None
        or user.email != EMAIL
        or user.auth_subject != SUBJECT
        or user.auth_issuer != DEMO_ISSUER
    ):
        raise RuntimeError("Persona identity conflicts with existing data")
    if user.status != "ACTIVE" or user.role != "CUSTOMER":
        raise RuntimeError("Persona account must be an active customer")
    await session.execute(
        insert(FinancialProfile)
        .values(
            user_id=user_id,
            display_name="김서연 · 29세",
            occupation="서울 거주 UX 디자이너",
            description=(
                "월급 340만 원. 생활비를 관리하며 매달 80만 원을 저축하고, 비상금을 따로 모읍니다."
            ),
            synthetic=True,
        )
        .on_conflict_do_nothing(index_elements=[FinancialProfile.user_id])
    )
    account_ids = {}
    for name, label in [
        ("living", "생활비 통장"),
        ("saving", "저축 통장"),
        ("emergency", "비상금 통장"),
    ]:
        account_id = identifier(f"account/{name}")
        await session.execute(
            insert(Account)
            .values(
                id=account_id,
                owner_id=user_id,
                display_name=label,
            )
            .on_conflict_do_nothing(index_elements=[Account.id])
        )
        account = await session.get(Account, account_id)
        if account is None or account.owner_id != user_id or account.kind != "CUSTOMER":
            raise RuntimeError("Persona account identifier conflicts with existing data")
        account_ids[name] = account_id
    clearing = await ensure_clearing_account(session)
    created = 0
    replayed_count = 0
    events = demo_events(today)
    # Stable initial capital is recorded as development funding, excluded from income metrics.
    for name, amount in [("living", "900000"), ("saving", "1500000"), ("emergency", "600000")]:
        status, _, replayed = await post_movement(
            session,
            actor_id=user_id,
            request_key=identifier(f"opening/{name}"),
            source_id=clearing,
            destination_id=account_ids[name],
            amount=amount,
            kind="FUNDING",
            merchant="페르소나 초기 가상 자금",
            category="개발용충전",
            occurred_at=datetime(2020, 1, 1, tzinfo=UTC),
        )
        if status != 201:
            raise RuntimeError("Persona opening funding was rejected")
        created += not replayed
        replayed_count += replayed
    for event in events:
        source = clearing if event.income else account_ids["living"]
        destination = (
            account_ids["living"]
            if event.income
            else (account_ids["saving"] if event.saving else clearing)
        )
        status, _, replayed = await post_movement(
            session,
            actor_id=user_id,
            request_key=identifier(f"event/{event.key}"),
            source_id=source,
            destination_id=destination,
            amount=event.amount,
            kind="INCOME" if event.income else "TRANSFER" if event.saving else "EXPENSE",
            merchant=event.merchant,
            category=event.category,
            occurred_at=event.occurred_at,
        )
        if status != 201:
            raise RuntimeError("Persona transaction was rejected; seed was rolled back")
        created += not replayed
        replayed_count += replayed
    return {"created": created, "replayed": replayed_count}


async def main() -> None:
    if SeedSettings().environment != "development":
        raise RuntimeError("Persona creation is allowed only in development")
    password = os.environ.get("DEMO_PASSWORD") or getpass.getpass(
        "가상 사용자 초기 비밀번호 (기존 비밀번호 유지): "
    )
    database = Database(DatabaseSettings())
    try:
        async with database.session() as session:
            # Transaction-scoped lock prevents interleaved seed timelines.
            await session.execute(text("SET LOCAL lock_timeout = '5s'"))
            await session.execute(select(func.pg_advisory_xact_lock(743_621_905)))
            result = await seed_persona(session, password, datetime.now(SEOUL).date())
            await session.commit()
        print(
            f"Synthetic persona ready: {EMAIL}; new={result['created']}, "
            f"existing={result['replayed']}"
        )
    finally:
        await database.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except SQLAlchemyError, OSError, TimeoutError, RuntimeError, ValueError:
        raise SystemExit(
            "Persona seed failed. Check development mode, password, DB access "
            "and alembic upgrade head. No partial data was committed."
        ) from None
