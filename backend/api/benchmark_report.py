"""Measure the real report agent with synthetic evidence, without Redis or DB access."""

import argparse
import asyncio
import logging
from dataclasses import asdict
from datetime import UTC, date, datetime
from decimal import Decimal
from time import perf_counter
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from agent.report.agent import ReportInputs, create_report
from agent.spending import ExpenseGroup, analyze_spending
from agent.spending.comparison import compare_categories, reduction_scenarios
from backend.api.integrations.llm import LLMSettings, OllamaClient
from backend.database.models import User
from mcp.tools import ToolContext


def sample_inputs(owner_id: UUID) -> ReportInputs:
    """Use fixed synthetic spending; never load the developer's financial records."""
    groups = [
        ExpenseGroup(date(2026, month, 3), category, "합성", Decimal(amount), 2, Decimal(amount))
        for month, category, amount in (
            (10, "카페", "100000"),
            (11, "카페", "150000"),
            (10, "식비", "300000"),
            (11, "식비", "280000"),
            (10, "쇼핑", "80000"),
            (11, "쇼핑", "120000"),
        )
    ]
    today = date(2026, 12, 4)
    analysis = analyze_spending(groups, "2026-11", today=today)
    changes = compare_categories(groups, analysis, today=today)
    report = asdict(analysis)
    report.pop("merchants")
    drivers = asdict(changes)
    report["category_comparisons"] = drivers.pop("categories")
    report["change_drivers"] = drivers
    savings = {
        "month": analysis.month,
        "basis": "observed_month",
        "observed_days": analysis.elapsed_days,
        "scenarios": [asdict(item) for item in reduction_scenarios(analysis, changes)],
        "optional": True,
    }
    return ReportInputs(owner_id, analysis.month, report, savings, datetime.now(UTC))


async def benchmark(runs: int) -> int:
    settings = LLMSettings()
    if not settings.enabled:
        print("LLM_ENABLED=false입니다. LLM을 활성화한 뒤 실행하세요.", flush=True)
        return 2
    # Enable only the safe timing logger; do not enable HTTP request/body logging.
    timing_logger = logging.getLogger("backend.api.integrations.llm")
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    previous_level, previous_propagate = timing_logger.level, timing_logger.propagate
    timing_logger.addHandler(handler)
    timing_logger.setLevel(logging.INFO)
    timing_logger.propagate = False
    client = OllamaClient(settings)
    owner = User(id=uuid4(), role="CUSTOMER", status="ACTIVE")
    inputs = sample_inputs(owner.id)
    print(f"합성 소비 리포트 측정: model={settings.model}, runs={runs}", flush=True)
    print("DB·Redis·저장 캐시를 사용하지 않습니다. 기존 모델을 강제로 내리지 않습니다.", flush=True)
    try:
        # No engine is bound and no DB method is called: supply the complete inputs.
        async with AsyncSession() as session:
            context = ToolContext(session, owner, date(2026, 12, 4))
            for run in range(1, runs + 1):
                print(f"실행 {run}/{runs}", flush=True)
                started = perf_counter()
                result = await create_report(client, context, inputs.month, inputs=inputs)
                print(
                    f"total_seconds={perf_counter() - started:.3f} "
                    f"status={result['status']} paragraphs={result['line_count']}",
                    flush=True,
                )
                if result["status"] != "generated":
                    print(
                        "정상 LLM 리포트가 아니므로 속도 개선의 근거로 사용하지 마세요.", flush=True
                    )
                    return 2
    finally:
        await client.close()
        timing_logger.removeHandler(handler)
        handler.close()
        timing_logger.setLevel(previous_level)
        timing_logger.propagate = previous_propagate
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, choices=range(1, 6), default=2)
    args = parser.parse_args()
    raise SystemExit(asyncio.run(benchmark(args.runs)))


if __name__ == "__main__":
    main()
