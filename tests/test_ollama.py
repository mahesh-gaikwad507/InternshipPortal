"""Tests for Ollama connectivity, model availability, and JSON parsing."""

from __future__ import annotations

import pytest

from config import settings
from ollama_client import OllamaClient, OllamaError


def test_ollama_connectivity_and_models():
    client = OllamaClient()
    connected, message = client.check_connection()
    assert connected is True, f"Ollama must be reachable at {settings.ollama_base_url}: {message}"

    models = client.list_models()
    assert settings.ollama_primary_model in models, (
        f"Expected primary model {settings.ollama_primary_model} in {models}"
    )
    assert client.is_model_available(settings.ollama_primary_model) is True
    assert client.is_model_available(settings.ollama_secondary_model) is True


def test_parse_json_response_variants():
    clean = '{"student_name": "Alice", "skills": {"explicit": ["Python"], "inferred": []}}'
    assert OllamaClient.parse_json_response(clean)["student_name"] == "Alice"

    fenced = '```json\n{"student_name": "Bob"}\n```'
    assert OllamaClient.parse_json_response(fenced)["student_name"] == "Bob"

    wrapped = 'Here is the result:\n{"student_name": "Carol"}\nThank you.'
    assert OllamaClient.parse_json_response(wrapped)["student_name"] == "Carol"

    with pytest.raises(OllamaError):
        OllamaClient.parse_json_response("no json here")

    with pytest.raises(OllamaError):
        OllamaClient.parse_json_response("")
