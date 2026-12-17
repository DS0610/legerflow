"""Explain computed spending facts without guessing causes or user budgets."""

from agent.spending.models import CategoryPoint, Insight, MerchantPoint


def build_insights(
    *,
    count: int,
    change: int | None,
    change_percent: str | None,
    categories: list[CategoryPoint],
    merchants: list[MerchantPoint],
    partial: bool,
) -> list[Insight]:
    if count == 0:
        return [
            Insight(
                "소비 기록이 없어요",
                "선택한 기간에 기록된 소비가 없습니다. 다른 달을 선택해 보세요.",
            )
        ]
    results: list[Insight] = []
    comparison = "전월 같은 기간" if partial else "전월"
    if change is None:
        results.append(
            Insight(
                "이전 달과 비교할 기록이 부족해요",
                "이전 비교 기간의 소비 기록이 없어 증감률을 계산하지 않았습니다.",
            )
        )
    elif change == 0:
        results.append(Insight("소비 금액이 같아요", f"{comparison}과 총 소비 금액이 같습니다."))
    else:
        trend = "늘었어요" if change > 0 else "줄었어요"
        percent = f" ({change_percent.lstrip('-')}%)" if change_percent is not None else ""
        results.append(
            Insight(
                f"소비가 {trend}",
                f"{comparison}보다 {abs(change):,}원{percent} "
                f"{'많이' if change > 0 else '적게'} 사용했습니다.",
                "increase" if change > 0 else "decrease",
            )
        )
    if categories:
        top = categories[0]
        results.append(
            Insight(
                f"가장 큰 비중은 {top.category}",
                f"{top.category}에 {int(top.amount):,}원을 사용해 "
                f"전체 소비의 {top.share_percent}%를 차지합니다.",
            )
        )
    if merchants:
        merchant = merchants[0]
        results.append(
            Insight(
                "가장 많이 지출한 소비처",
                f"{merchant.merchant}에서 {merchant.count}건, "
                f"총 {int(merchant.amount):,}원을 사용했습니다.",
            )
        )
    return results
