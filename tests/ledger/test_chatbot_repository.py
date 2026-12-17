"""Owner and account scope is applied before facts can be returned to chat."""

from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from agent.chatbot.data.models import QuestionPlan
from backend.database.models import Account, User
from backend.database.repositories.chatbot import ChatbotAccountNotFound, load_personal_facts


@pytest.mark.asyncio
async def test_balance_load_is_owner_scoped_and_exact():
    user = User(id=uuid4())
    account = Account(
        id=uuid4(),
        owner_id=user.id,
        kind="CUSTOMER",
        account_number="100000000001",
        display_name="생활비",
        balance=Decimal("9007199254740993"),
        status="ACTIVE",
    )
    session = AsyncMock(spec=AsyncSession)
    session.scalars.return_value = MagicMock()
    session.scalars.return_value.all.return_value = [account]
    plan, facts = await load_personal_facts(
        session, user, QuestionPlan("balance", "2026-11"), "생활비 잔액", date(2026, 12, 3)
    )
    sql = session.scalars.call_args.args[0].compile(dialect=postgresql.dialect())
    assert "accounts.owner_id =" in str(sql) and user.id in sql.params.values()
    assert "CUSTOMER" in sql.params.values()
    assert plan.account_id == str(account.id) and facts.total_balance == "9007199254740993"
    assert facts.accounts[0].name == "생활비"
    session.execute.assert_not_awaited()
    session.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["page", "context", "number"])
async def test_missing_and_foreign_accounts_never_fall_back_to_all_accounts(source):
    user = User(id=uuid4())
    foreign = uuid4()
    session = AsyncMock(spec=AsyncSession)
    session.scalars.return_value = MagicMock()
    session.scalars.return_value.all.return_value = []
    plan = QuestionPlan(
        "expense", "2026-11", account_id=str(foreign) if source == "context" else None
    )
    with pytest.raises(ChatbotAccountNotFound):
        await load_personal_facts(
            session,
            user,
            plan,
            "100000000001 계좌 소비" if source == "number" else "이 계좌 소비",
            date(2026, 12, 3),
            foreign if source == "page" else None,
        )
    session.execute.assert_not_awaited()
    session.get.assert_not_awaited()
