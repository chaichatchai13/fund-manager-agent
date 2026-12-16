"""AI provider defaults — Claude is the default and the agent fallback."""
import app.services.ai_provider as ai
from app.config import Settings


def test_settings_default_is_claude():
    assert Settings.model_fields["default_ai_model"].default == "claude"


async def test_agent_falls_back_to_claude_for_gemini(monkeypatch):
    async def gemini():
        return "gemini"

    monkeypatch.setattr(ai, "get_active_model", gemini)
    assert await ai.get_agent_model() == "claude"


async def test_agent_keeps_supported_provider(monkeypatch):
    async def grok():
        return "grok"

    monkeypatch.setattr(ai, "get_active_model", grok)
    assert await ai.get_agent_model() == "grok"
