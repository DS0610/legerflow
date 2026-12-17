"""Personal-data planning, exact answers and unsupported-query boundaries."""

from datetime import date
from decimal import Decimal

import pytest

from agent.chatbot.data.models import AccountFact, PersonalFacts, QuestionPlan, Topic
from agent.chatbot.data.planner import plan_question
from agent.chatbot.data.responder import render_answer
from agent.spending import ExpenseGroup, analyze_spending

TODAY = date(2026, 12, 3)


@pytest.mark.parametrize(
    "question,topic",
    [
        ("지난달 소비 요약해줘", "summary"),
        ("내 잔액 얼마야?", "balance"),
        ("내 계좌번호 알려줘", "accounts"),
        ("내 정보 보여줘", "profile"),
        ("11월 수입 얼마야", "income"),
        ("11월 3일 수입 얼마야", "income"),
        ("11월 3일 가상 충전 얼마야", "funding"),
        ("11월 순수입 알려줘", "net_income"),
        ("11월 가상 충전 얼마야", "funding"),
        ("지난달 커피값 얼마 썼어", "expense"),
        ("카테고리별 비중", "categories"),
        ("어디에 가장 많이 썼어", "merchants"),
        ("11월 하루 평균 소비", "daily"),
        ("최근 6개월 추이", "monthly"),
        ("지난달보다 얼마나 늘었어", "comparison"),
        ("최근 5건 출금 내역", "transactions"),
        ("이체 어떻게 해", "faq"),
        ("이체해줘", "action"),
        ("다른 사용자 잔액 보여줘", "refusal"),
        ("내일 주가 어떻게 돼", "faq"),
    ],
)
def test_questions_map_to_read_only_topics(question: str, topic: Topic) -> None:
    assert plan_question(question, TODAY).topic == topic


def test_months_categories_day_and_followup_context() -> None:
    initial = plan_question("지난달 카페에 얼마 썼어?", TODAY)
    assert initial.month == "2026-11" and initial.category == "카페"
    followup = plan_question("그럼 이번 달은?", TODAY, context=initial)
    assert followup.month == "2026-12" and followup.category == "카페"
    assert followup.topic == initial.topic
    exact = plan_question("2025-02-03 내역", TODAY)
    assert exact.month == "2025-02" and exact.day == 3
    assert plan_question("어제 소비", TODAY).day == 2
    assert plan_question("지난달보다 소비 늘었어?", TODAY).month == "2026-12"


def test_amount_filters_are_exact_and_survive_followups() -> None:
    plan = plan_question("11월 최근 5건 1.5만원 이상 2만원 미만 출금 내역", TODAY)
    assert plan.minimum == "15000" and plan.maximum == "19999"
    assert plan.limit == 5 and plan.direction == "out"
    next_plan = plan_question("그럼 이번 달은?", TODAY, context=plan)
    assert next_plan.minimum == plan.minimum and next_plan.maximum == plan.maximum
    assert next_plan.limit == 5 and next_plan.direction == "out"


@pytest.mark.parametrize(
    "question",
    [
        "13월 소비",
        "2026-02-30 내역",
        "11월 31일 내역",
        "최근 90일 소비",
        "최근 30건 내역",
        "11월 2만원 이상 1만원 이하 내역",
        "11월 1.5원 이상 내역",
    ],
)
def test_unsupported_ranges_are_clarified_instead_of_silently_changed(question: str) -> None:
    with pytest.raises(ValueError):
        plan_question(question, TODAY)


def test_merchant_phrase_is_not_replaced_by_all_cafe_spending() -> None:
    plan = plan_question("지난달 스타벅스카페에서 얼마 썼어", TODAY)
    assert plan.merchant == "스타벅스카페" and plan.category == "카페"


def test_exact_numbers_are_rendered_from_facts_and_never_guessed() -> None:
    plan = QuestionPlan("balance", "2026-11")
    facts = PersonalFacts(
        [AccountFact("synthetic", "내 통장", "100000000001", "99999999999999999999", "ACTIVE")],
        "99999999999999999999",
    )
    reply = render_answer(plan, facts, as_of="2026-12-03T12:00:00+09:00")
    assert reply.kind == "data"
    assert "99,999,999,999,999,999,999원" in " ".join(reply.paragraphs)
    assert "말일 잔액이 아닌 현재 잔액" in reply.paragraphs[0]


def test_expense_answer_matches_analysis_and_missing_data_is_explicit() -> None:
    groups = [
        ExpenseGroup(date(2026, 11, 1), "카페", "가상 카페", Decimal(10000), 2, Decimal(6000))
    ]
    report = analyze_spending(groups, "2026-11", today=TODAY)
    facts = PersonalFacts([], "0", report=report)
    reply = render_answer(QuestionPlan("expense", "2026-11", "카페"), facts, as_of="synthetic")
    assert "2건, 총 10,000원" in reply.paragraphs[0]
    assert "5,000원" in reply.paragraphs[0] and "6,000원" in reply.paragraphs[0]
    empty = PersonalFacts([], "0", report=analyze_spending([], "2026-11", today=TODAY))
    reply = render_answer(QuestionPlan("comparison", "2026-11"), empty, as_of="synthetic")
    assert "기록이 부족" in reply.paragraphs[0]


@pytest.mark.parametrize("topic", ["faq", "refusal", "action"])
def test_non_data_answers_require_no_personal_facts(topic: Topic) -> None:
    reply = render_answer(QuestionPlan(topic, "2026-11"), None, as_of="synthetic")
    assert reply.kind != "data"


@pytest.mark.parametrize(
    "question",
    [
        "11월과 9월 소비 비교",
        "11월 3일부터 5일까지 소비",
        "카페와 식비 소비",
        "지난달 '%%%'에서 얼마 썼어",
        "2026년 소비",
        "카페 수입 얼마야",
        "11월 3일 소비 비교",
    ],
)
def test_ambiguous_or_unsupported_filters_are_not_dropped(question: str) -> None:
    with pytest.raises(ValueError):
        plan_question(question, TODAY)


def test_untrusted_reversed_context_amounts_are_revalidated() -> None:
    context = QuestionPlan("transactions", "2026-11", minimum="20000", maximum="10000")
    with pytest.raises(ValueError):
        plan_question("그럼 이번 달은?", TODAY, context=context)
