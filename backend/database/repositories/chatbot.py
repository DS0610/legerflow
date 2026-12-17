"""Load only the authenticated owner's facts; question text never becomes SQL."""

import re
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from agent.chatbot.data.models import AccountFact, PersonalFacts, QuestionPlan, TransactionFact
from agent.chatbot.data.planner import normalize
from agent.spending import analyze_spending, offset_month
from backend.database.models import Account, FinancialProfile, JournalEntry, Posting, User
from backend.database.repositories.history import HistoryFilter, history_statement
from backend.database.repositories.spending import expense_groups

SEOUL = ZoneInfo("Asia/Seoul")


class ChatbotAccountNotFound(Exception):
    """Missing and foreign accounts deliberately have the same public outcome."""


async def load_personal_facts(
    session: AsyncSession,
    user: User,
    plan: QuestionPlan,
    question: str,
    today: date,
    current_account_id: UUID | None = None,
) -> tuple[QuestionPlan, PersonalFacts]:
    accounts = list(
        (
            await session.scalars(
                select(Account)
                .where(Account.owner_id == user.id, Account.kind == "CUSTOMER")
                .order_by(Account.created_at.desc(), Account.id.desc())
            )
        ).all()
    )
    owned = {account.id: account for account in accounts}
    if current_account_id is not None and current_account_id not in owned:
        raise ChatbotAccountNotFound
    selected_id = UUID(plan.account_id) if plan.account_id else None
    if selected_id is not None and selected_id not in owned:
        raise ChatbotAccountNotFound
    compact = normalize(question)
    number = re.search(r"(?<![0-9])([0-9]{12})(?![0-9])", question)
    if number and any(word in compact for word in ("계좌", "통장", "잔액", "잔고")):
        matched = next(
            (account for account in accounts if account.account_number == number[1]), None
        )
        if matched is None:
            raise ChatbotAccountNotFound
        selected_id = matched.id
    else:
        matches = [
            account
            for account in accounts
            if account.display_name
            and len(normalize(account.display_name)) >= 2
            and (
                normalize(account.display_name) in compact
                or (
                    len(normalize(account.display_name).removeprefix("샘플")) >= 2
                    and normalize(account.display_name).removeprefix("샘플") in compact
                )
            )
        ]
        if len(matches) == 1:
            selected_id = matches[0].id
        elif len(matches) > 1:
            raise ValueError("같은 이름의 통장이 여러 개입니다. 계좌번호를 함께 알려주세요.")
        elif current_account_id and any(
            word in compact for word in ("이통장", "이계좌", "현재계좌")
        ):
            selected_id = current_account_id
        elif any(word in compact for word in ("전체", "총잔액", "모든계좌")):
            selected_id = None
    if selected_id is not None:
        accounts = [owned[selected_id]]
    plan = replace(plan, account_id=str(selected_id) if selected_id else None)
    facts_accounts = [
        AccountFact(
            str(account.id),
            account.display_name or "내 통장",
            account.account_number,
            str(account.balance),
            account.status,
        )
        for account in accounts
    ]
    total_balance = str(sum(int(account.balance) for account in accounts))
    start = datetime.strptime(plan.month, "%Y-%m").replace(tzinfo=SEOUL)
    end = datetime.strptime(offset_month(plan.month, 1), "%Y-%m").replace(tzinfo=SEOUL)
    if plan.day:
        start = start.replace(day=plan.day)
        end = start + timedelta(days=1)
    profile = await session.get(FinancialProfile, user.id) if plan.topic == "profile" else None
    if plan.topic in ("balance", "accounts", "profile"):
        return plan, PersonalFacts(
            accounts=facts_accounts,
            total_balance=total_balance,
            profile_name=profile.display_name if profile else None,
            occupation=profile.occupation if profile else None,
            profile_description=profile.description if profile else None,
            synthetic_profile=profile.synthetic if profile else False,
            email=user.email,
            role=user.role,
            member_since=user.created_at.astimezone(SEOUL).date().isoformat()
            if user.created_at
            else "미등록",
        )
    grouped = (
        await session.execute(
            select(JournalEntry.kind, func.sum(Posting.signed_amount))
            .select_from(Posting)
            .join(Account, Posting.account_id == Account.id)
            .join(JournalEntry, Posting.journal_id == JournalEntry.id)
            .where(
                Account.owner_id == user.id,
                Account.kind == "CUSTOMER",
                JournalEntry.occurred_at >= start,
                JournalEntry.occurred_at < end,
                *([Account.id == selected_id] if selected_id else []),
            )
            .group_by(JournalEntry.kind)
        )
    ).all()
    totals = {kind: int(amount) for kind, amount in grouped}
    income, expense, funding = (
        totals.get("INCOME", 0),
        -totals.get("EXPENSE", 0),
        totals.get("FUNDING", 0),
    )
    if plan.topic == "transactions":
        filters = HistoryFilter(
            start=start.astimezone(UTC),
            end=end.astimezone(UTC),
            direction=plan.direction,
            minimum=Decimal(plan.minimum) if plan.minimum is not None else None,
            maximum=Decimal(plan.maximum) if plan.maximum is not None else None,
            merchant=plan.merchant or "",
        )
        query = history_statement(user.id, filters, selected_id)
        if plan.category:
            query = query.where(JournalEntry.category == plan.category)
        if "이체" in compact or "송금" in compact:
            query = query.where(JournalEntry.kind == "TRANSFER")
        count = await session.scalar(
            select(func.count()).select_from(query.order_by(None).subquery())
        )
        rows = (await session.execute(query.limit(plan.limit))).all()
        transactions = [
            TransactionFact(
                journal.occurred_at.astimezone(SEOUL).date(),
                journal.merchant,
                journal.category,
                str(posting.signed_amount),
                journal.kind,
                account.display_name or account.account_number,
            )
            for journal, posting, account in rows
        ]
        return plan, PersonalFacts(
            facts_accounts,
            total_balance,
            str(income),
            str(expense),
            str(funding),
            str(income - expense),
            transactions=transactions,
            transaction_count=int(count or 0),
        )
    report = None
    if plan.topic not in ("income", "funding", "net_income"):
        window = (
            datetime.strptime(offset_month(plan.month, -5), "%Y-%m")
            .replace(tzinfo=SEOUL)
            .astimezone(UTC)
        )
        month_end = (
            datetime.strptime(offset_month(plan.month, 1), "%Y-%m")
            .replace(tzinfo=SEOUL)
            .astimezone(UTC)
        )
        groups = await expense_groups(
            session, user.id, window, month_end, today, account_id=selected_id
        )
        if plan.category:
            groups = [group for group in groups if group.category == plan.category]
        if plan.merchant:
            groups = [
                group for group in groups if normalize(plan.merchant) in normalize(group.merchant)
            ]
        if plan.day:
            groups = [group for group in groups if group.day.day == plan.day]
        report = analyze_spending(groups, plan.month, today=today)
    return plan, PersonalFacts(
        facts_accounts,
        total_balance,
        str(income),
        str(expense),
        str(funding),
        str(income - expense),
        report=report,
    )
