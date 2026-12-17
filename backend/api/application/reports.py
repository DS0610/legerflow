"""Reuse reports for identical evidence; generate and persist only on a cache miss."""

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, TypeGuard
from uuid import UUID, uuid4

from agent.report.agent import (
    REPORT_MAX_PARAGRAPHS,
    REPORT_MIN_PARAGRAPHS,
    REPORT_PROMPT_VERSION,
    REPORT_REQUIRED_FACTS,
    SPEC,
    ReportInputs,
    create_report,
    load_report_inputs,
    report_question,
)
from agent.report.contracts import REPORT_FACT_KEYS, ReportText
from agent.report.facts import report_facts
from agent.runtime import (
    WRITING_PROMPT_VERSION,
    tool_selection_prompt,
    writing_system_prompt,
)
from backend.api.integrations.llm import GENERATION_OPTIONS, OllamaClient
from backend.database.repositories.spending_reports import ReportRepository, StoredReport
from mcp.contracts import ToolPlan
from mcp.tools import ToolContext, tool_definitions

logger = logging.getLogger(__name__)
FALLBACK_RETRY_SECONDS = 60


class ReportInProgress(Exception):
    """Another request owns generation; callers may poll without duplicating inference."""

    def __init__(self, previous_id: UUID | None = None) -> None:
        self.previous_id = previous_id
        super().__init__("Report generation is in progress")


def utc_now() -> datetime:
    return datetime.now(UTC)


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()


@dataclass(frozen=True)
class ReportIdentity:
    variant: str
    fingerprint: str
    prompt_version: str
    snapshot: dict[str, Any]


def report_identity(
    inputs: ReportInputs, client: OllamaClient | None, line_count: int | None = None
) -> ReportIdentity:
    prompt_version = digest(
        {
            "report_version": REPORT_PROMPT_VERSION,
            "writing_version": WRITING_PROMPT_VERSION,
            "selection_prompt": tool_selection_prompt(SPEC),
            "writing_prompt": writing_system_prompt(
                SPEC, line_count, REPORT_MIN_PARAGRAPHS, REPORT_MAX_PARAGRAPHS
            ),
            "required_facts": REPORT_REQUIRED_FACTS,
            "question_template": report_question("{month}"),
            "output_schema": ReportText.model_json_schema(),
            "writing_fact_keys": REPORT_FACT_KEYS,
            "tool_plan_schema": ToolPlan.model_json_schema(),
            "tools": tool_definitions(SPEC.use_tool),
        }
    )
    variant = digest(
        {
            "prompt_version": prompt_version,
            "line_count": line_count,
            "model": client.settings.model if client is not None else None,
            "revision": client.settings.model_revision if client is not None else None,
            "endpoint": str(client.settings.base_url) if client is not None else None,
            "options": GENERATION_OPTIONS,
            "think": False,
        }
    )
    report = dict(inputs.report)
    # A completed month's report must remain reusable as the calendar advances.
    # Partial months retain the observation date as well as elapsed/comparison days.
    if report["comparison_basis"] == "full_month":
        report.pop("as_of_date", None)
    snapshot = {
        "report": report,
        "savings": inputs.savings,
        "facts": report_facts(inputs.report, inputs.savings),
    }
    return ReportIdentity(
        variant, digest({"variant": variant, "snapshot": snapshot}), prompt_version, snapshot
    )


def reusable(record: StoredReport | None, now: datetime) -> TypeGuard[StoredReport]:
    return record is not None and (
        record.payload["status"] != "fallback"
        or now < record.generated_at + timedelta(seconds=FALLBACK_RETRY_SECONDS)
    )


def public_report(
    record: StoredReport, cache_status: str, *, checked_at: datetime | None = None
) -> dict[str, Any]:
    return {
        **record.payload,
        "id": str(record.id),
        "cache_status": cache_status,
        "generated_at": record.generated_at.isoformat(),
        "checked_at": checked_at.isoformat() if checked_at is not None else None,
    }


async def get_or_create_report(
    client: OllamaClient | None,
    context: ToolContext,
    repository: ReportRepository,
    month: str,
    line_count: int | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    inputs = await load_report_inputs(context, month)
    owner = inputs.owner_id
    identity = report_identity(inputs, client, line_count)
    now = utc_now()
    previous = await repository.find_matching(owner, month, identity.fingerprint)
    if not force and reusable(previous, now):
        assert previous is not None
        return public_report(previous, "cached", checked_at=now)
    token = uuid4()
    lease_until = now + timedelta(
        seconds=(client.settings.timeout_seconds * 2 if client else 0) + 30
    )
    if not await repository.claim(owner, month, identity.variant, token, now, lease_until):
        latest = await repository.find_matching(owner, month, identity.fingerprint)
        if reusable(latest, utc_now()) and (
            not force or previous is None or latest.id != previous.id
        ):
            assert latest is not None
            return public_report(latest, "cached", checked_at=utc_now())
        raise ReportInProgress(previous.id if force and previous is not None else None)
    try:
        # Another writer may have completed between the first read and acquiring a claim.
        latest = await repository.find_matching(owner, month, identity.fingerprint)
        if reusable(latest, utc_now()) and (
            not force or previous is None or latest.id != previous.id
        ):
            assert latest is not None
            return public_report(latest, "cached", checked_at=utc_now())
        payload = await create_report(client, context, month, line_count, inputs=inputs)
        saved = await repository.save(
            owner,
            month,
            identity.variant,
            token,
            identity.fingerprint,
            identity.prompt_version,
            {**identity.snapshot, "observed_at": inputs.observed_at.isoformat()},
            payload,
            utc_now(),
        )
        if saved is None:
            raise ReportInProgress(previous.id if force and previous is not None else None)
        return public_report(saved, "created", checked_at=utc_now())
    finally:
        # Matching the token prevents an expired worker from releasing its successor's claim.
        try:
            await repository.release(owner, month, identity.variant, token)
        except Exception:
            logger.warning("Report generation claim could not be released; lease will expire")
