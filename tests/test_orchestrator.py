"""API integration-ish tests for orchestrator tools and domain services (no live AWS)."""

from __future__ import annotations

import pytest

from app.ai.orchestrator import Orchestrator
from app.providers.mock import MockLLMProvider, MockImageProvider
from app.providers.registry import ProviderRegistry


def test_mock_llm_returns_text():
    result = MockLLMProvider().generate_text("system", "Make a dark fantasy story")
    assert result.text
    assert result.model == "mock-llm"


def test_mock_image_returns_bytes():
    img = MockImageProvider().generate_image("dark palace at night")
    assert img.data
    assert img.mime_type == "image/png"


def test_provider_registry_defaults_to_mock(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("PREFER_LIVE_PROVIDERS", "false")
    # clear cache
    from app.providers import registry

    registry.get_providers.cache_clear()
    providers = registry.get_providers()
    assert providers.llm.name.startswith("mock")
    assert providers.image.name.startswith("mock")


def test_intent_detection():
    orch = Orchestrator.__new__(Orchestrator)
    assert orch._detect_intent("Create a character named Aria") == "character"
    assert orch._detect_intent("Improve my story premise") == "story"
    assert orch._detect_intent("Add a wide establishing shot") == "cinematography"
    assert orch._detect_intent("Make this cinematic: John walks into the house") == "direct"
    assert orch._detect_intent("Run Story Doctor on this project") == "doctor"
    assert orch._detect_intent("Check continuity") == "continuity"


def test_parse_tools_block():
    orch = Orchestrator.__new__(Orchestrator)
    text = 'Hello\n```tools\n[{"name":"create_character","args":{"name":"Aria"}}]\n```\n'
    clean, calls = orch._parse_tools(text)
    assert "Hello" in clean
    assert calls[0]["name"] == "create_character"
    assert calls[0]["args"]["name"] == "Aria"
