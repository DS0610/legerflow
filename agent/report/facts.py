"""Server-authored evidence for category changes and hypothetical spending reductions."""

from typing import Any


def won(value: str) -> str:
    return f"{int(value):,}원"


def category_sentence(category: dict[str, Any]) -> str:
    change = int(category["change_amount"])
    direction = "증가" if change > 0 else "감소" if change < 0 else "변동 없음"
    result = (
        f"같은 비교 기간의 {category['category']} 소비는 "
        f"전월 {won(category['previous_amount'])}에서 {won(category['current_amount'])}으로 "
        f"{abs(change):,}원 차이({direction})입니다."
    )
    if category["change_percent"] is not None:
        result += f" 전월 대비 증감률은 {category['change_percent']}%입니다."
    elif int(category["previous_amount"]) == 0:
        result += " 전월 해당 분류의 소비가 없어 증감률은 계산하지 않았습니다."
    return result


def report_facts(report: dict[str, Any], savings: dict[str, Any]) -> dict[str, str]:
    facts = {
        "total": (
            f"{report['month']} 기록된 소비는 {won(report['total'])}, {report['count']}건입니다."
        ),
    }
    if report["comparison_basis"] == "unavailable":
        facts["comparison"] = "아직 시작되지 않은 월이므로 전월과 소비를 비교할 수 없습니다."
    elif report["change_amount"] is None:
        facts["comparison"] = (
            f"{report['previous_month']}의 비교 기록이 부족하여 "
            "전월 대비 증감액과 증감률을 판단하지 않았습니다."
        )
    else:
        basis = (
            f"두 달의 첫 {report['comparison_days']}일"
            if report["comparison_basis"] == "same_days"
            else "각 달 전체 기간"
        )
        change = int(report["change_amount"])
        direction = "증가" if change > 0 else "감소" if change < 0 else "변동 없음"
        facts["comparison"] = (
            f"{basis} 기준 소비는 {won(report['comparison_total'])}이며, "
            f"전월({report['previous_month']}) {won(report['previous_total'])} 대비 "
            f"{abs(change):,}원 차이({report['change_percent']}%, {direction})입니다."
        )
    facts["overview"] = facts["total"] + " " + facts["comparison"]
    for index, category in enumerate(report["categories"][:5]):
        facts[f"category_{index}"] = (
            f"{category['category']} 소비는 {won(category['amount'])}, "
            f"전체 관측 소비의 {category['share_percent']}%입니다."
        )
    comparisons = report.get("category_comparisons", [])
    for index, category in enumerate(comparisons[:5]):
        if category["change_amount"] is not None:
            facts[f"category_change_{index}"] = category_sentence(category)
    drivers = report.get("change_drivers", {})
    primary = drivers.get("primary_driver")
    if not drivers.get("available"):
        facts["driver"] = (
            "전월과 비교할 기록이 부족해 소비 변화에 영향을 준 카테고리를 판단하지 않았습니다."
            if report["comparison_basis"] != "unavailable"
            else "아직 시작되지 않은 기간이므로 카테고리별 소비 변화를 판단하지 않았습니다."
        )
    elif primary is None:
        facts["driver"] = "같은 비교 기간에서 카테고리별 소비 금액의 변동이 없습니다."
    else:
        prefix = (
            "전체 소비 증가에 가장 크게 영향을 준 카테고리입니다. "
            if drivers["direction"] == "increase"
            else "전체 소비 감소에 가장 크게 영향을 준 카테고리입니다. "
            if drivers["direction"] == "decrease"
            else "전체 소비는 같지만 카테고리별 증감이 서로 상쇄됐습니다. "
        )
        facts["driver"] = prefix + category_sentence(primary)
        if int(primary["change_amount"]) > 0:
            facts["driver"] += (
                f" 증가한 분류들의 증액 합계 {won(drivers['gross_increase'])} 중 "
                f"{primary['increase_share_percent']}%를 차지합니다."
            )
    daily = sorted(report["daily"], key=lambda item: -int(item["amount"]))
    facts["daily"] = (
        f"관측된 일별 소비 중 {daily[0]['label']}의 소비가 "
        f"{won(daily[0]['amount'])}으로 가장 컸습니다."
        if daily and int(daily[0]["amount"])
        else "선택한 기간에는 기록된 소비가 없어 일별 소비 흐름을 판단할 수 없습니다."
    )
    scenarios = savings["scenarios"]
    for index, scenario in enumerate(scenarios[:6]):
        facts[f"saving_{index}"] = (
            f"{scenario['category']} 소비 {won(scenario['current_amount'])}을 "
            f"{scenario['reduction_percent']}% 줄인다고 가정하면 "
            f"{won(scenario['saving'])}을 절약하고 "
            f"소비는 {won(scenario['reduced_amount'])}이 됩니다. 선택 가능한 가정입니다."
        )
    if scenarios:
        selected = scenarios[0]
        options = [item for item in scenarios if item["category"] == selected["category"]]
        days = savings.get("observed_days", report["elapsed_days"])
        facts["saving_options"] = (
            f"선택 월의 관측 {days}일 동안 {selected['category']}에 쓴 "
            f"{won(selected['current_amount'])}을 기준으로, "
            + " / ".join(
                f"{item['reduction_percent']}% 줄이면 {won(item['saving'])} 절약"
                f"(줄인 뒤 소비 {won(item['reduced_amount'])})"
                for item in options
            )
            + "입니다. 각각 독립적인 가정이며 실제 조정 가능성은 필수 지출 여부에 따라 다릅니다."
        )
    else:
        facts["saving_options"] = (
            "현재 기록에서는 조정 후보의 절약 금액을 제시하지 않았습니다. "
            "필수 지출 여부와 실제로 줄일 수 있는 항목부터 확인해 보세요."
        )
    opposite = drivers.get(
        "increases" if drivers.get("direction") == "decrease" else "decreases", []
    )
    facts["detail"] = category_sentence(opposite[0]) if opposite else facts["daily"]
    facts["category_focus"] = facts.get("category_0", facts["daily"])
    facts["guidance"] = "지출 조정은 필수 생활비 여부와 본인의 상황을 확인한 뒤 선택해 보세요."
    facts["basis"] = "이체·가상 충전·기초 잔액을 제외한 소비 기록을 바탕으로 작성했습니다."
    return facts
