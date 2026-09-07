"""
ConversationalAgent: stateless multi-turn tool-use loop.
Conversation history is passed in from the frontend on each request.
Provider (Grok / Claude / OpenAI) is selected via Settings → AI Model.
"""
from typing import Any

import structlog

from app.agent.prompts import SYSTEM_PROMPT
from app.agent.skills import ALL_TOOLS as TOOL_DEFINITIONS, handle_tool_call
from app.agent.model_client import run_tool_loop

logger = structlog.get_logger(__name__)


async def chat(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """
    Run the agent tool-use loop with the configured LLM provider.

    Args:
        messages: Full conversation history in Anthropic message format.

    Returns:
        (final_text_response, updated_messages_list)
    """
    return await run_tool_loop(
        system=SYSTEM_PROMPT,
        tools=TOOL_DEFINITIONS,
        messages=messages,
        handle_tool_call=handle_tool_call,
    )
