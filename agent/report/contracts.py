"""Bound the model's generated text before evidence sentences are expanded."""

from typing import Annotated

from pydantic import Field

from agent.runtime import GroundedText

REPORT_FACT_KEYS = (
    "overview",
    "driver",
    "saving_options",
    "daily",
    "detail",
    "category_focus",
    "basis",
)
EVIDENCE_PATTERN = r"^\{\{(" + "|".join(REPORT_FACT_KEYS) + r")\}\}[^{}0-9\r\n<>]*$"


class ReportText(GroundedText):
    paragraphs: list[Annotated[str, Field(max_length=64, pattern=EVIDENCE_PATTERN)]] = Field(
        min_length=3, max_length=6
    )
