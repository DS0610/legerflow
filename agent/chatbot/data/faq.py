"""Server-side FAQ selection uses the same published articles as the frontend."""

import json
from functools import lru_cache
from pathlib import Path
from typing import cast

from agent.chatbot.data.planner import normalize


@lru_cache(maxsize=1)
def articles() -> list[dict[str, object]]:
    return cast(
        list[dict[str, object]],
        json.loads(
            (Path(__file__).resolve().parents[1] / "knowledge/articles.json").read_text(
                encoding="utf-8"
            )
        ),
    )


def answer_faq(question: str) -> tuple[list[str], dict[str, str]]:
    query = normalize(question)
    ranked: list[tuple[float, dict[str, object]]] = []
    funding = "충전" in query
    opening = any(word in query for word in ("계좌개설", "통장개설", "계좌만들", "통장만들"))
    pending = (
        not funding
        and not opening
        and any(
            word in query
            for word in (
                "응답",
                "결과확인",
                "결과를확인하지",
                "결과가안",
                "재시도",
                "중복",
                "다시보내",
                "확인중",
            )
        )
    )
    real_money = any(
        word in query
        for word in ("실제돈", "진짜돈", "실제인가", "진짜인가", "실제은행", "더미", "가짜")
    )
    for article in articles():
        keywords = cast(list[str], article["keywords"])
        matches = [normalize(keyword) for keyword in keywords if normalize(keyword) in query]
        score = (
            1000
            if normalize(str(article["question"])) == query
            else max([0, *map(len, matches)]) + (min(len(matches), 3) * 0.1 if matches else 0)
        )
        article_id = article["id"]
        score += 20 if article_id == "transfer-pending" and pending else 0
        score += 10 if article_id == "funding" and funding else 0
        score += 10 if article_id == "account-open" and opening else 0
        score += 20 if article_id == "demo-data" and real_money else 0
        ranked.append((score, article))
    ranked.sort(key=lambda item: item[0], reverse=True)
    if query in ("안녕", "안녕하세요", "하이", "hello", "도움", "도와줘"):
        return [
            "안녕하세요! FLOW 금융 도우미예요. "
            "'지난달 소비', '내 잔액', '주요 소비처'를 물어보세요. "
            "계좌명 변경이나 이체 결과 확인 같은 이용 방법도 안내합니다."
        ], {"to": "/help", "label": "전체 이용안내 보기"}
    if not query or not ranked or ranked[0][0] == 0:
        return [
            "질문에 맞는 안내를 찾지 못했어요. '지난달 소비', '내 잔액', '11월 카테고리별 소비', "
            "'계좌명 변경'처럼 기간과 조회 항목 또는 기능을 알려주세요."
        ], {"to": "/help", "label": "전체 이용안내에서 찾아보기"}
    selected = ranked[0][1]
    return cast(list[str], selected["paragraphs"]), cast(dict[str, str], selected["link"])
