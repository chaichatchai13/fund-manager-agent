"""
Multi-provider LLM client for the agent tool-use loop.

Supports:
  - claude (Anthropic Messages API) — DEFAULT
  - grok   (xAI, OpenAI-compatible)
  - gpt    (OpenAI Chat Completions)

Tool definitions are stored in Anthropic format (name, description, input_schema)
and converted to OpenAI function-calling format when needed.
"""
from __future__ import annotations

import json
from typing import Any

import structlog

from app.config import settings

logger = structlog.get_logger(__name__)

MAX_TOKENS = 4096
MAX_TOOL_ROUNDS = 10

# Models used for agent chat (tool-capable)
AGENT_MODELS = {
    "grok": "grok-3",
    "claude": "claude-sonnet-4-6",
    "gpt": "gpt-4o",
}


def anthropic_tools_to_openai(tools: list[dict]) -> list[dict]:
    """Convert Anthropic tool defs → OpenAI tools format."""
    out = []
    for t in tools:
        out.append({
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t.get("input_schema") or {"type": "object", "properties": {}},
            },
        })
    return out


def _serialize_result(result: Any) -> str:
    try:
        return json.dumps(result, default=str)
    except Exception:
        return str(result)


async def run_tool_loop(
    *,
    system: str,
    tools: list[dict],
    messages: list[dict[str, Any]],
    handle_tool_call,
    provider: str | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """
    Run the multi-turn tool-use loop for the given provider.
    Returns (final_text, updated_messages) in Anthropic-compatible message format
    so the frontend conversation history stays stable.
    """
    if provider is None:
        from app.services.ai_provider import get_agent_model
        provider = await get_agent_model()

    if provider == "claude":
        return await _claude_loop(system, tools, messages, handle_tool_call)
    # grok + gpt share OpenAI-compatible API
    return await _openai_compatible_loop(provider, system, tools, messages, handle_tool_call)


async def _claude_loop(system, tools, messages, handle_tool_call):
    import anthropic

    client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
    current = list(messages)
    final_text = ""
    model = AGENT_MODELS["claude"]

    for _ in range(MAX_TOOL_ROUNDS):
        response = await client.messages.create(
            model=model,
            max_tokens=MAX_TOKENS,
            system=system,
            tools=tools,
            messages=current,
        )
        content_dicts = [block.model_dump() for block in response.content]
        current.append({"role": "assistant", "content": content_dicts})

        if response.stop_reason == "end_turn":
            for block in response.content:
                if hasattr(block, "text"):
                    final_text = block.text
            break

        if response.stop_reason == "tool_use":
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    logger.info("Tool call", provider="claude", tool=block.name, input=block.input)
                    result = await handle_tool_call(block.name, dict(block.input))
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": _serialize_result(result),
                    })
            current.append({"role": "user", "content": tool_results})
        else:
            break

    return final_text, current


def _anthropic_history_to_openai(messages: list[dict]) -> list[dict]:
    """
    Convert Anthropic-style conversation (with content blocks / tool_use / tool_result)
    into OpenAI chat messages.
    """
    openai_msgs: list[dict] = []
    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")

        if isinstance(content, str):
            openai_msgs.append({"role": role, "content": content})
            continue

        if not isinstance(content, list):
            openai_msgs.append({"role": role, "content": str(content)})
            continue

        # Assistant with possible tool_use blocks
        if role == "assistant":
            text_parts = []
            tool_calls = []
            for block in content:
                btype = block.get("type") if isinstance(block, dict) else getattr(block, "type", None)
                if btype == "text":
                    text = block.get("text") if isinstance(block, dict) else getattr(block, "text", "")
                    text_parts.append(text or "")
                elif btype == "tool_use":
                    tid = block.get("id") if isinstance(block, dict) else getattr(block, "id", "")
                    name = block.get("name") if isinstance(block, dict) else getattr(block, "name", "")
                    inp = block.get("input") if isinstance(block, dict) else getattr(block, "input", {})
                    tool_calls.append({
                        "id": tid,
                        "type": "function",
                        "function": {
                            "name": name,
                            "arguments": json.dumps(inp or {}),
                        },
                    })
            amsg: dict[str, Any] = {"role": "assistant", "content": "\n".join(text_parts) or None}
            if tool_calls:
                amsg["tool_calls"] = tool_calls
            openai_msgs.append(amsg)
            continue

        # User with possible tool_result blocks
        if role == "user":
            tool_results = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_result"]
            text_parts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
            plain = [b for b in content if isinstance(b, str)]
            if tool_results:
                for tr in tool_results:
                    openai_msgs.append({
                        "role": "tool",
                        "tool_call_id": tr.get("tool_use_id"),
                        "content": tr.get("content", ""),
                    })
            else:
                text = "\n".join([*text_parts, *plain]) or json.dumps(content, default=str)
                openai_msgs.append({"role": "user", "content": text})
            continue

        openai_msgs.append({"role": role or "user", "content": json.dumps(content, default=str)})

    return openai_msgs


async def _openai_compatible_loop(provider, system, tools, messages, handle_tool_call):
    from openai import AsyncOpenAI

    if provider == "grok":
        if not settings.xai_api_key:
            raise RuntimeError("XAI_API_KEY not configured")
        client = AsyncOpenAI(api_key=settings.xai_api_key, base_url="https://api.x.ai/v1")
        model = AGENT_MODELS["grok"]
    else:
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY not configured")
        client = AsyncOpenAI(api_key=settings.openai_api_key)
        model = AGENT_MODELS["gpt"]

    openai_tools = anthropic_tools_to_openai(tools)
    # Keep Anthropic-format history for the frontend
    current_anthropic = list(messages)
    final_text = ""

    for _ in range(MAX_TOOL_ROUNDS):
        oai_msgs = [{"role": "system", "content": system}] + _anthropic_history_to_openai(current_anthropic)
        resp = await client.chat.completions.create(
            model=model,
            max_tokens=MAX_TOKENS,
            messages=oai_msgs,
            tools=openai_tools,
            tool_choice="auto",
        )
        choice = resp.choices[0]
        msg = choice.message

        # Build Anthropic-style assistant content blocks
        content_blocks: list[dict] = []
        if msg.content:
            content_blocks.append({"type": "text", "text": msg.content})
        tool_calls = msg.tool_calls or []
        for tc in tool_calls:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            content_blocks.append({
                "type": "tool_use",
                "id": tc.id,
                "name": tc.function.name,
                "input": args,
            })
        current_anthropic.append({"role": "assistant", "content": content_blocks or [{"type": "text", "text": ""}]})

        if choice.finish_reason == "stop" or not tool_calls:
            final_text = msg.content or ""
            # If model returned text alongside tools we already handled tools; if no tools, done
            if not tool_calls:
                break
            # fall through if somehow both — but usually tool_calls implies continue

        if tool_calls:
            tool_results = []
            for tc in tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                logger.info("Tool call", provider=provider, tool=tc.function.name, input=args)
                result = await handle_tool_call(tc.function.name, args)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tc.id,
                    "content": _serialize_result(result),
                })
            current_anthropic.append({"role": "user", "content": tool_results})
        else:
            break

    return final_text, current_anthropic
