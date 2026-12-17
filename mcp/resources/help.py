"""Read the project's published service FAQ."""

from typing import Any

from agent.chatbot.data.faq import answer_faq
from mcp.contracts import HelpArguments
from mcp.resources.context import ToolContext


async def search_help(arguments: HelpArguments, context: ToolContext) -> dict[str, Any]:
    """Read the project's FAQ, without making database changes."""
    paragraphs, link = answer_faq(context.question)
    return {"paragraphs": paragraphs, "link": link}
