"""Create factual answers exclusively from supplied owner-scoped facts."""

from typing import Literal

from agent.chatbot.data.models import DataAnswer, PersonalFacts, QuestionPlan

STATUS_NAMES = {"ACTIVE": "정상", "FROZEN": "거래 정지", "CLOSED": "해지"}
ROLE_NAMES = {"CUSTOMER": "일반 회원", "OPERATOR": "운영자", "AUDITOR": "감사자"}


def won(value: str) -> str:
    return f"{int(value):,}원"


def render_answer(plan: QuestionPlan, facts: PersonalFacts | None, *, as_of: str) -> DataAnswer:
    period = f"{plan.month}-{plan.day:02d}" if plan.day is not None else plan.month
    subject = (
        f"{plan.category} " if plan.category else f"'{plan.merchant}' " if plan.merchant else ""
    )
    link = {"to": "/my-data", "label": "마이데이터에서 확인"}
    kind: Literal["data", "faq", "notice"] = "data"
    paragraphs: list[str] = []
    if plan.topic == "refusal":
        kind = "notice"
        paragraphs = [
            "로그인한 본인의 계좌·거래·소비 정보만 조회할 수 있습니다. "
            "다른 사용자의 정보는 제공하지 않습니다."
        ]
        link = {"to": "/accounts", "label": "내 계좌 보기"}
    elif plan.topic == "action":
        kind = "notice"
        paragraphs = [
            "챗봇에서는 데이터 조회와 안내만 제공합니다. "
            "이체·충전·정보 변경은 해당 화면에서 내용을 확인한 뒤 직접 진행해 주세요."
        ]
        link = {"to": "/transfers/new", "label": "이체 화면으로"}
    elif plan.topic == "faq":
        kind = "faq"
        paragraphs = [
            "계좌 잔액, 월별 수입·소비, 카테고리, 주요 소비처, "
            "일별·월별 추이와 거래 내역을 물어보세요."
        ]
        link = {"to": "/help", "label": "이용안내 보기"}
    elif facts is None:
        raise ValueError("Personal facts are required for data answers")
    elif plan.topic in ("balance", "accounts"):
        paragraphs = [
            f"조회한 내 계좌는 {len(facts.accounts)}개이고, "
            f"현재 잔액 합계는 {won(facts.total_balance)}입니다. "
            "선택 월의 말일 잔액이 아닌 현재 잔액입니다."
        ]
        paragraphs += [
            f"{account.name} · {account.number}: {won(account.balance)} "
            f"({STATUS_NAMES.get(account.status, account.status)})"
            for account in facts.accounts[:10]
        ]
        if len(facts.accounts) > 10:
            paragraphs.append("최대 10개를 표시했습니다. 내 계좌에서 전체 목록을 확인해 주세요.")
        link = {"to": "/accounts", "label": "내 계좌 전체 보기"}
    elif plan.topic == "profile":
        role = ROLE_NAMES.get(facts.role, facts.role)
        paragraphs = [
            f"회원 이메일은 {facts.email or '미등록'}, 회원 구분은 {role}입니다. "
            f"가입일은 {facts.member_since}입니다."
        ]
        if facts.profile_name:
            paragraphs.append(
                f"프로필: {facts.profile_name} · {facts.occupation or ''}. "
                f"{facts.profile_description or ''}"
            )
        if facts.synthetic_profile:
            paragraphs.append("합성 사용자로 표시된 가상 프로필입니다.")
        link = {"to": "/profile", "label": "내 정보 보기"}
    elif plan.topic == "income":
        paragraphs = [
            f"{period}에 기록된 수입은 {won(facts.income)}입니다. "
            "가상 충전과 내 통장 간 이체는 수입에서 제외합니다."
        ]
    elif plan.topic == "funding":
        paragraphs = [
            f"{period}에 기록된 개발용 가상 충전은 {won(facts.funding)}입니다. "
            "실제 입금이 아니며 수입·소비 합계에서 제외합니다."
        ]
    elif plan.topic == "net_income":
        paragraphs = [
            f"{period} 수입 {won(facts.income)}에서 소비 {won(facts.expense)}를 뺀 금액은 "
            f"{won(facts.net_income)}입니다. 현재 잔액이나 저축액과는 다른 값입니다."
        ]
    elif plan.topic == "transactions":
        paragraphs = [
            f"{period}의 {subject}계좌별 거래 내역은 {facts.transaction_count}건입니다. "
            f"최근 {len(facts.transactions)}건을 표시합니다."
        ]
        paragraphs += [
            f"{item.day.isoformat()} · {item.account_name} · {item.merchant} · "
            f"{'+' if int(item.amount) > 0 else ''}{won(item.amount)}"
            for item in facts.transactions
        ]
        if not facts.transactions:
            paragraphs.append("해당 조건에 맞는 거래 기록이 없습니다.")
        if plan.direction != "all":
            paragraphs.append(
                "입금 내역만 조회했습니다."
                if plan.direction == "in"
                else "출금 내역만 조회했습니다."
            )
        if plan.minimum is not None or plan.maximum is not None:
            lower = won(plan.minimum) if plan.minimum is not None else "하한 없음"
            upper = won(plan.maximum) if plan.maximum is not None else "상한 없음"
            paragraphs.append(f"부호를 제외한 금액 기준: {lower} ~ {upper}.")
        paragraphs.append("내 통장 간 이체는 출금·입금 통장에 각각 기록됩니다.")
        link = {"to": "/accounts", "label": "계좌별 거래 내역 보기"}
    else:
        report = facts.report
        if report is None:
            raise ValueError("Spending report is required")
        if plan.topic == "summary":
            paragraphs = [
                f"{period} 수입은 {won(facts.income)}, 소비는 {won(facts.expense)}입니다. "
                f"현재 내 계좌 총 잔액은 {won(facts.total_balance)}입니다."
            ]
            paragraphs += [insight.description for insight in report.insights]
        elif plan.topic == "expense":
            if not report.count:
                paragraphs = [
                    f"{period}의 {subject}소비 기록이 없습니다. "
                    "데이터가 없는 경우 금액이나 원인을 추측하지 않습니다."
                ]
            else:
                paragraphs = [
                    f"{period} {subject}소비는 {report.count}건, 총 {won(report.total)}입니다. "
                    f"건당 평균은 {won(report.average_transaction)}, "
                    f"가장 큰 단일 소비는 {won(report.largest_transaction)}입니다."
                ]
        elif plan.topic == "categories":
            paragraphs = [f"{period} 소비 분류별 금액입니다. 총 {won(report.total)}입니다."]
            paragraphs += [
                f"{item.category}: {won(item.amount)} · {item.share_percent}%"
                for item in report.categories
            ]
            if not report.categories:
                paragraphs.append("기록된 소비가 없어 분류 비중을 계산하지 않았습니다.")
        elif plan.topic == "merchants":
            paragraphs = [f"{period} {subject}소비처 중 지출 금액순 최대 5곳입니다."]
            paragraphs += [
                f"{index + 1}. {item.merchant}: {won(item.amount)} · {item.count}건"
                for index, item in enumerate(report.merchants)
            ]
            if not report.merchants:
                paragraphs.append("해당 기간에 기록된 소비처가 없습니다.")
        elif plan.topic == "monthly":
            paragraphs = [
                f"{report.month}까지 최근 6개월의 {subject}소비입니다. "
                "진행 중인 달은 현재까지의 기록만 포함합니다."
            ]
            paragraphs += [
                f"{item.label}: {won(item.amount)} · {item.count}건" for item in report.monthly
            ]
        elif plan.topic == "daily":
            points = [
                point
                for point in report.daily
                if plan.day is None or int(point.label[-2:]) == plan.day
            ]
            if plan.day is not None:
                point = next(iter(points), None)
                paragraphs = [
                    f"{period} {subject}소비는 {won(point.amount)} · {point.count}건입니다."
                    if point
                    else "아직 관측되지 않은 날짜이므로 소비 금액을 답할 수 없습니다."
                ]
            else:
                highest = sorted(points, key=lambda point: (-int(point.amount), point.label))[:5]
                paragraphs = [
                    f"{period} {subject}하루 평균 소비는 {won(report.daily_average)}입니다. "
                    f"소비가 없는 날을 포함한 {report.elapsed_days}일 기준입니다."
                ]
                paragraphs += [
                    f"{point.label}: {won(point.amount)} · {point.count}건"
                    for point in highest
                    if point.count
                ]
        elif plan.topic == "comparison":
            if report.change_amount is None:
                paragraphs = [
                    f"{period}과 {report.previous_month}의 비교 기록이 부족해 "
                    "증감률을 계산하지 않았습니다."
                ]
            else:
                basis = (
                    f"두 달 첫 {report.comparison_days}일"
                    if report.comparison_basis == "same_days"
                    else "각 달 전체"
                )
                paragraphs = [
                    f"{basis} 기준 {report.month} {subject}소비는 {won(report.comparison_total)}, "
                    f"{report.previous_month} 소비는 {won(report.previous_total)}입니다.",
                    f"차이는 {won(report.change_amount)}이고 "
                    f"증감률은 {report.change_percent}%입니다.",
                ]
                if plan.category or plan.merchant:
                    paragraphs.append("질문한 분류·소비처에 해당하는 기록만 비교했습니다.")
        paragraphs.append("소비 집계에서 이체·가상 충전·기초 잔액은 제외했습니다.")
    if kind == "data" and facts is not None and plan.account_id:
        paragraphs.insert(0, f"조회 계좌: {facts.accounts[0].name} · {facts.accounts[0].number}")
    return DataAnswer(
        kind,
        paragraphs,
        link,
        plan.month,
        plan.topic,
        plan.category,
        plan.merchant,
        "본인 계좌·원장 및 마이데이터" if kind == "data" else "이용 범위 안내",
        as_of,
    )
