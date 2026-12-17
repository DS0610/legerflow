"""Translate supported Korean questions into bounded, read-only query plans."""

import calendar
import re
from datetime import date
from decimal import Decimal
from typing import Literal

from agent.chatbot.data.models import QuestionPlan, Topic
from agent.spending import offset_month

CATEGORIES: dict[str, tuple[str, ...]] = {
    "카페": ("카페", "커피"),
    "식비": ("식비", "식당", "점심", "밥값", "외식"),
    "장보기": ("장보기", "마트", "식료품"),
    "주거": ("주거", "월세", "공과금"),
    "교통": ("교통", "버스", "지하철", "택시"),
    "쇼핑": ("쇼핑", "옷값"),
    "통신": ("통신", "휴대폰", "전화요금"),
    "구독": ("구독", "정기결제"),
    "건강": ("건강", "병원", "의원", "약값"),
    "여가": ("여가", "문화", "영화"),
}


def normalize(value: str) -> str:
    return re.sub(r"[^\w]", "", value.casefold())


def validate_month(value: str) -> str:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        raise ValueError("조회 월을 YYYY-MM 형식으로 알려주세요.")
    year, month = map(int, value.split("-"))
    if not 1970 <= year <= 9998 or not 1 <= month <= 12:
        raise ValueError("조회할 수 있는 월이 아닙니다.")
    return value


def plan_question(
    question: str, today: date, *, month: str | None = None, context: QuestionPlan | None = None
) -> QuestionPlan:
    query = normalize(question)
    current = today.strftime("%Y-%m")
    selected = (
        validate_month(month if month is not None else context.month if context else current)
        if month or context
        else offset_month(current, -1)
    )
    explicit = re.search(r"([0-9]{4})\s*(?:년\s*|[-./])([0-9]{1,2})\s*월?", question)
    if explicit:
        selected = validate_month(f"{int(explicit[1]):04d}-{int(explicit[2]):02d}")
    elif any(word in query for word in ("이번달", "이달", "이번월")):
        selected = current
    elif any(word in query for word in ("지난달", "저번달", "전월")) and not any(
        word in query for word in ("대비", "비교", "보다")
    ):
        selected = offset_month(current, -1)
    else:
        short = re.search(r"(?<![0-9])([0-9]{1,2})\s*월", question)
        if short:
            candidate = int(short[1])
            if not 1 <= candidate <= 12:
                raise ValueError("1월부터 12월 사이로 알려주세요.")
            year = today.year - (candidate > today.month)
            selected = f"{year:04d}-{candidate:02d}"
    if any(term in query for term in ("지난주", "이번주", "올해", "작년", "전체기간")) or re.search(
        r"최근[0-9]+일", query
    ):
        raise ValueError(
            "현재는 월별 또는 특정 날짜의 데이터를 조회합니다. "
            "예: '2026년 11월 소비', '11월 3일 내역'."
        )
    if (
        context is None
        and explicit is None
        and any(word in query for word in ("지난달보다", "전월대비", "지난달과비교"))
    ):
        selected = current
    requested_months = re.findall(r"(?<![0-9])([0-9]{1,2})\s*월", question)
    if re.search(r"[0-9]{4}년", question) and not requested_months:
        raise ValueError("연간 합계 대신 조회할 월을 함께 알려주세요. 예: 2026년 11월 소비.")
    if len(requested_months) > 1 or re.search(r"[0-9]{1,2}일\s*(?:부터|~|까지|-)", question):
        raise ValueError(
            "한 번에 한 달 또는 하루를 알려주세요. 월 비교는 선택 월과 전월을 비교합니다."
        )
    matched_categories = [
        name for name, aliases in CATEGORIES.items() if any(alias in query for alias in aliases)
    ]
    if len(matched_categories) > 1:
        raise ValueError(
            "한 번에 하나의 소비 분류를 알려주세요. 전체 분류는 '카테고리별 소비'로 조회하세요."
        )
    category = next(
        (name for name, aliases in CATEGORIES.items() if any(alias in query for alias in aliases)),
        None,
    )
    quoted = re.search(r'["“\']([^"”\']{1,80})["”\']', question)
    merchant = quoted[1].strip() if quoted else None
    if merchant is not None and not normalize(merchant):
        raise ValueError("조회할 소비처 이름을 글자나 숫자로 알려주세요.")
    if merchant is None and "에서" in query:
        prefix = re.sub(
            r"^(그럼|그러면|내가|나는|내|지난달|저번달|이번달|전월|[0-9]{4}년[0-9]{1,2}월|[0-9]{1,2}월)+",
            "",
            query.split("에서", 1)[0],
        )
        if (
            prefix
            and len(prefix) <= 80
            and prefix not in {alias for aliases in CATEGORIES.values() for alias in aliases}
        ):
            merchant = prefix
    if any(
        word in query
        for word in ("다른사용자", "다른사람", "타인", "남의", "다른계정", "전체사용자", "다른회원")
    ) and any(
        word in query for word in ("잔액", "내역", "소비", "정보", "계좌번호", "보여", "조회")
    ):
        return QuestionPlan("refusal", selected)
    if any(
        word in query
        for word in (
            "이체해줘",
            "송금해줘",
            "돈보내줘",
            "충전해줘",
            "출금해줘",
            "삭제해줘",
            "계좌명바꿔",
            "비밀번호바꿔",
            "자동이체해",
        )
    ):
        return QuestionPlan("action", selected)
    if any(
        word in query
        for word in (
            "새대화",
            "대화기록",
            "이전대화",
            "대화저장",
            "대화내역",
            "계좌명",
            "로그인",
            "비밀번호",
            "비번",
            "세션",
            "개설",
            "재시도",
            "응답",
            "취소",
            "방법",
        )
    ) or (
        any(word in query for word in ("이체", "충전"))
        and any(word in query for word in ("어떻게", "어디서", "할수", "안돼", "실패"))
    ):
        return QuestionPlan("faq", selected)
    topic: Topic
    if any(
        word in query for word in ("내정보", "내프로필", "가입일", "내이메일", "내이름", "직업")
    ):
        topic = "profile"
    elif "잔액" in query or "잔고" in query:
        topic = "balance"
    elif any(
        word in query
        for word in ("내역", "거래목록", "입출금", "최근거래", "최근이체", "최근출금", "최근입금")
    ):
        topic = "transactions"
    elif any(word in query for word in ("계좌번호", "내계좌", "내통장", "보유계좌", "통장목록")):
        topic = "accounts"
    elif any(word in query for word in ("전월대비", "지난달보다", "비교", "늘었", "줄었", "증감")):
        topic = "comparison"
    elif any(word in query for word in ("월별", "6개월", "육개월", "최근몇달", "추이")):
        topic = "monthly"
    elif any(
        word in query
        for word in ("순수입", "수입소비차이", "수입지출차이", "수입에서소비", "남은수입")
    ):
        topic = "net_income"
    elif "충전" in query or "가상자금" in query:
        topic = "funding"
    elif any(word in query for word in ("수입", "급여", "월급")):
        topic = "income"
    elif any(
        word in query for word in ("일별", "어느날", "언제제일", "어떤날", "하루평균", "일평균")
    ) or re.search(r"[0-9]{1,2}일", query):
        topic = "daily"
    elif any(word in query for word in ("소비처", "가맹점", "어디에", "어디서", "가장많이쓴곳")):
        topic = "merchants"
    elif any(word in query for word in ("카테고리", "분류별", "비중", "항목별")):
        topic = "categories"
    elif any(word in query for word in ("요약", "마이데이터", "분석", "내돈")) and not (
        category or merchant
    ):
        topic = "summary"
    elif (
        category
        or merchant
        or any(
            word in query
            for word in ("소비", "지출", "썼", "쓴돈", "사용금액", "건당평균", "가장큰", "최대결제")
        )
    ):
        topic = "expense"
    elif any(word in query for word in ("요약", "마이데이터", "분석", "내돈")):
        topic = "summary"
    elif context and (explicit or re.search(r"이번달|지난달|저번달|[0-9]{1,2}월", query)):
        topic = context.topic
        category = context.category
        merchant = context.merchant
    else:
        topic = "faq"
    full_date = re.search(
        r"(?<![0-9])([0-9]{4})[-./]([0-9]{1,2})[-./]([0-9]{1,2})(?![0-9])", question
    )
    relative_day = (
        today
        if "오늘" in query
        else date.fromordinal(today.toordinal() - 1)
        if "어제" in query
        else None
    )
    if relative_day is not None:
        selected = relative_day.strftime("%Y-%m")
    day_match = re.search(r"(?<![0-9])([0-9]{1,2})\s*일", question)
    day = int(day_match[1]) if day_match else None
    if full_date:
        try:
            parsed_date = date(int(full_date[1]), int(full_date[2]), int(full_date[3]))
        except ValueError:
            raise ValueError("존재하는 날짜로 알려주세요.") from None
        selected, day = validate_month(parsed_date.strftime("%Y-%m")), parsed_date.day
    if relative_day is not None:
        day = relative_day.day
    if day is not None and not 1 <= day <= calendar.monthrange(*map(int, selected.split("-")))[1]:
        raise ValueError("해당 월에 있는 날짜로 알려주세요.")
    direction: Literal["all", "in", "out"] = (
        "out" if "출금" in query else "in" if "입금" in query else "all"
    )
    minimum = maximum = None
    for value, unit, operator in re.findall(
        r"([0-9][0-9,]*(?:\.[0-9]+)?)\s*(만|천)?\s*원\s*(이상|초과|이하|미만)", question
    ):
        money = Decimal(value.replace(",", "")) * (
            10000 if unit == "만" else 1000 if unit == "천" else 1
        )
        if money != money.to_integral_value() or not 0 <= money <= Decimal("99999999999999999999"):
            raise ValueError("조회 금액은 0 이상의 정수 원으로 알려주세요.")
        if operator in ("이상", "초과"):
            minimum = str(int(money) + (operator == "초과"))
        else:
            maximum = str(int(money) - (operator == "미만"))
    if maximum is not None and int(maximum) < 0:
        raise ValueError("0원 미만인 거래 금액은 조회할 수 없습니다.")
    if minimum is not None and maximum is not None and int(minimum) > int(maximum):
        raise ValueError("최소 금액은 최대 금액보다 클 수 없습니다.")
    if (minimum is not None or maximum is not None) and topic != "transactions":
        raise ValueError(
            "금액 조건은 거래 내역 검색에서 사용할 수 있습니다. 예: 11월 1만 원 이상 출금 내역."
        )
    limit_match = re.search(r"최근\s*([0-9]+)\s*건", question)
    limit = int(limit_match[1]) if limit_match else 10
    if not 1 <= limit <= 20:
        raise ValueError("거래 내역은 한 번에 1~20건을 조회할 수 있습니다.")
    followup = (
        context is not None
        and topic == context.topic
        and not any(
            word in query for word in ("소비", "내역", "잔액", "수입", "계좌", "분류", "소비처")
        )
    )
    if followup and context is not None:
        if minimum is None and maximum is None:
            minimum, maximum = context.minimum, context.maximum
        if not any(word in query for word in ("입금", "출금")):
            direction = context.direction
        if limit_match is None:
            limit = context.limit
        if day is None:
            day = context.day
    if day is not None and not 1 <= day <= calendar.monthrange(*map(int, selected.split("-")))[1]:
        raise ValueError("해당 월에 있는 날짜로 알려주세요.")
    if minimum is not None and int(minimum) > 99999999999999999999:
        raise ValueError("조회 금액이 지원 범위를 초과합니다.")
    if minimum is not None and maximum is not None and int(minimum) > int(maximum):
        raise ValueError("최소 금액은 최대 금액보다 클 수 없습니다.")
    if (category or merchant) and topic in ("income", "funding", "net_income"):
        raise ValueError(
            "수입·충전·순수입은 월별 또는 날짜별 전체 금액을 조회합니다. "
            "소비 분류 조건을 빼 주세요."
        )
    if day and topic in ("comparison", "monthly", "summary"):
        raise ValueError("요약·월별 추이·전월 비교는 월 단위입니다. 날짜를 빼고 조회해 주세요.")
    return QuestionPlan(
        topic,
        selected,
        category,
        merchant,
        day,
        direction,
        minimum,
        maximum,
        limit,
        context.account_id if followup and context else None,
    )
