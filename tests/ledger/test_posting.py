"""Posting policy and exact arithmetic without replacing the PostgreSQL integration tests."""

from copy import deepcopy
from decimal import Decimal
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database.models import Account, LedgerRequest, Posting
from backend.database.repositories.accounts import IdempotencyConflict
from backend.database.repositories.ledger import post_movement

pytestmark = pytest.mark.asyncio


def context():
    owner, key = uuid4(), uuid4()
    source = Account(
        id=uuid4(),
        owner_id=owner,
        kind="CUSTOMER",
        currency="KRW",
        status="ACTIVE",
        balance=Decimal(100),
    )
    destination = Account(
        id=uuid4(), kind="SYSTEM", currency="KRW", status="ACTIVE", balance=Decimal(-100)
    )
    session = AsyncMock(spec=AsyncSession)
    session.scalar.return_value = key
    session.scalars.return_value = Mock(all=Mock(return_value=[source, destination]))
    kwargs = dict(
        actor_id=owner,
        request_key=key,
        source_id=source.id,
        destination_id=destination.id,
        amount="80",
        kind="EXPENSE",
        merchant="가상 상점",
        category="식비",
    )
    return session, source, destination, kwargs


async def test_success_creates_balanced_postings_and_precise_balance_snapshots():
    session, source, destination, kwargs = context()
    status, body, replayed = await post_movement(session, **kwargs)
    assert status == 201 and not replayed and body["amount"] == "80"
    assert source.balance == 20 and destination.balance == -20
    postings = session.add_all.call_args.args[0]
    assert all(isinstance(row, Posting) for row in postings)
    assert sum(row.signed_amount for row in postings) == 0
    assert [(row.signed_amount, row.balance_after) for row in postings] == [(-80, 20), (80, -20)]
    session.commit.assert_not_awaited()


@pytest.mark.parametrize("reason", ["insufficient", "frozen", "foreign", "overflow"])
async def test_business_rejections_do_not_mutate_balances_or_create_journals(reason):
    session, source, destination, kwargs = context()
    expected = 409
    if reason == "insufficient":
        source.balance = Decimal(79)
    elif reason == "frozen":
        source.status = "FROZEN"
    elif reason == "foreign":
        source.owner_id = uuid4()
        expected = 404
    else:
        destination.balance = Decimal("99999999999999999999")
    before = (source.balance, destination.balance)
    status, _, replayed = await post_movement(session, **kwargs)
    assert status == expected and not replayed
    assert before == (source.balance, destination.balance)
    session.add.assert_not_called()
    session.add_all.assert_not_called()
    # The rejection is still persisted as the response of this request key.
    assert session.execute.call_args.args[0].compile().params["response_status"] == expected


async def test_same_key_replays_original_result_and_changed_amount_conflicts():
    session, source, _, kwargs = context()
    status, body, _ = await post_movement(session, **kwargs)
    fingerprint = session.scalar.call_args.args[0].compile().params["request_hash"]
    previous = LedgerRequest(
        request_hash=fingerprint, response_status=status, response_body=deepcopy(body)
    )
    session.scalar.return_value = None
    session.scalars.return_value = Mock(one=Mock(return_value=previous))
    session.add_all.reset_mock()
    source.balance = Decimal(999)
    assert await post_movement(session, **kwargs) == (status, body, True)
    assert source.balance == 999
    session.add_all.assert_not_called()
    with pytest.raises(IdempotencyConflict):
        await post_movement(session, **{**kwargs, "amount": "81"})


async def test_transfer_moves_precise_money_between_owned_accounts_and_returns_both_balances():
    session, source, destination, kwargs = context()
    source.account_number, destination.account_number = "100000000001", "100000000002"
    destination.kind, destination.owner_id, destination.balance = (
        "CUSTOMER",
        source.owner_id,
        Decimal(5),
    )
    source.balance = Decimal("99999999999999999999")
    status, body, replayed = await post_movement(
        session, **{**kwargs, "kind": "TRANSFER", "amount": "9007199254740993"}
    )
    assert status == 201 and not replayed
    assert body["operation"] == "TRANSFER"
    assert body["source_balance"] == "99990992800745259006"
    assert body["destination_balance"] == "9007199254740998"
    assert body["source_account_number"] == "100000000001"
    assert body["destination_account_number"] == "100000000002"
    assert source.balance + destination.balance == Decimal("100000000000000000004")
    assert sum(row.signed_amount for row in session.add_all.call_args.args[0]) == 0


@pytest.mark.parametrize("side", ["source", "destination"])
async def test_transfer_requires_both_accounts_to_belong_to_the_actor(side):
    session, source, destination, kwargs = context()
    destination.kind, destination.owner_id, destination.balance = (
        "CUSTOMER",
        source.owner_id,
        Decimal(0),
    )
    if side == "source":
        source.owner_id = uuid4()
    else:
        destination.owner_id = uuid4()
    status, body, _ = await post_movement(session, **{**kwargs, "kind": "TRANSFER"})
    assert status == 404 and body["code"] == "ACCOUNT_NOT_FOUND"
    session.add_all.assert_not_called()


async def test_same_account_number_is_a_durable_rejection():
    session, source, _, kwargs = context()
    session.scalar.side_effect = [kwargs["request_key"], source.id]
    status, body, _ = await post_movement(
        session, **{**kwargs, "kind": "TRANSFER", "destination_account_number": "100000000001"}
    )
    assert status == 422 and body["code"] == "SAME_ACCOUNT"
    session.add_all.assert_not_called()
    assert session.execute.call_args.args[0].compile().params["response_status"] == 422
