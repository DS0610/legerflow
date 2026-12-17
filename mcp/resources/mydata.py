"""Read the authenticated owner's financial data and spending aggregates."""

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from agent.chatbot.data.responder import render_answer
from agent.spending import ExpenseGroup, analyze_spending, offset_month
from agent.spending.comparison import compare_categories, reduction_scenarios
from backend.database.repositories.chatbot import load_personal_facts
from backend.database.repositories.spending import expense_groups
from mcp.contracts import MonthArguments, QueryArguments
from mcp.resources.context import ToolContext


async def query_mydata(arguments: QueryArguments, context: ToolContext) -> dict[str, Any]:
    """Read authenticated-owner facts using bounded, parameterized query plans."""
    plan = arguments.plan(context.previous_account_id)
    plan, facts = await load_personal_facts(
        context.session, context.user, plan, context.question, context.today, context.account_id
    )
    answer = render_answer(plan, facts, as_of=datetime.now(UTC).isoformat())
    return {"answer": asdict(answer), "context": asdict(plan)}


async def read_expenses(month: str, context: ToolContext) -> list[ExpenseGroup]:
    start = (
        datetime.strptime(offset_month(month, -5), "%Y-%m")
        .replace(tzinfo=ZoneInfo("Asia/Seoul"))
        .astimezone(UTC)
    )
    end = (
        datetime.strptime(offset_month(month, 1), "%Y-%m")
        .replace(tzinfo=ZoneInfo("Asia/Seoul"))
        .astimezone(UTC)
    )
    return await expense_groups(context.session, context.user.id, start, end, context.today)


async def get_monthly_spending(arguments: MonthArguments, context: ToolContext) -> dict[str, Any]:
    """Read the same monthly/daily/category aggregates as the dashboard."""
    groups = await read_expenses(arguments.month, context)
    analysis = analyze_spending(groups, arguments.month, today=context.today)
    report = asdict(analysis)
    # Reports need aggregates, not merchant names or original transactions.
    report.pop("merchants")
    changes = asdict(compare_categories(groups, analysis, today=context.today))
    report["category_comparisons"] = changes.pop("categories")
    report["change_drivers"] = changes
    return report


async def get_category_savings(arguments: MonthArguments, context: ToolContext) -> dict[str, Any]:
    """Read actual spending and compute optional 10/20% reductions without a budget."""
    groups = await read_expenses(arguments.month, context)
    report = analyze_spending(groups, arguments.month, today=context.today)
    changes = compare_categories(groups, report, today=context.today)
    return {
        "month": report.month,
        "basis": "observed_month",
        "observed_days": report.elapsed_days,
        "scenarios": [asdict(item) for item in reduction_scenarios(report, changes)],
        "optional": True,
    }
