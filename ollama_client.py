"""Ollama REST API client for local structured JSON extraction."""

from __future__ import annotations

import json
import re
from typing import Any

import requests

from config import settings
from utils import get_logger

logger = get_logger(__name__)


class OllamaError(RuntimeError):
    """Raised when Ollama communication or JSON parsing fails."""


class OllamaClient:
    """Client for interacting with the local Ollama server."""

    def __init__(
        self,
        base_url: str | None = None,
        primary_model: str | None = None,
        secondary_model: str | None = None,
        timeout: int | None = None,
    ) -> None:
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.primary_model = primary_model or settings.ollama_primary_model
        self.secondary_model = secondary_model or settings.ollama_secondary_model
        self.timeout = timeout if timeout is not None else settings.ollama_timeout

    def check_connection(self, timeout: int = 5) -> tuple[bool, str]:
        """Verify that the Ollama server responds to GET /api/tags."""
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=timeout)
            response.raise_for_status()
            return True, "Connected"
        except requests.RequestException as exc:
            return False, f"Ollama connection failed: {exc}"

    def list_models(self, timeout: int = 5) -> list[str]:
        """Return installed model names from GET /api/tags."""
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=timeout)
            response.raise_for_status()
            payload = response.json()
            models = payload.get("models", [])
            return [m.get("name", "") for m in models if m.get("name")]
        except requests.RequestException as exc:
            raise OllamaError(f"Failed to query Ollama models: {exc}") from exc

    def is_model_available(self, model_name: str | None = None) -> bool:
        """Check whether a specific model is available on the Ollama server."""
        target = model_name or self.primary_model
        try:
            models = self.list_models()
        except OllamaError:
            return False
        if target in models:
            return True
        # Match without explicit :latest tag if applicable
        target_base = target.split(":")[0]
        return any(m == target or (":" not in target and m.split(":")[0] == target_base) for m in models)

    def get_status(self) -> dict[str, Any]:
        """Return detailed connectivity and model availability status."""
        connected, message = self.check_connection()
        if not connected:
            return {
                "connected": False,
                "message": message,
                "base_url": self.base_url,
                "primary_model": self.primary_model,
                "primary_available": False,
                "secondary_model": self.secondary_model,
                "secondary_available": False,
                "available_models": [],
            }
        try:
            models = self.list_models()
        except OllamaError as exc:
            return {
                "connected": False,
                "message": str(exc),
                "base_url": self.base_url,
                "primary_model": self.primary_model,
                "primary_available": False,
                "secondary_model": self.secondary_model,
                "secondary_available": False,
                "available_models": [],
            }

        return {
            "connected": True,
            "message": "Connected",
            "base_url": self.base_url,
            "primary_model": self.primary_model,
            "primary_available": self.primary_model in models,
            "secondary_model": self.secondary_model,
            "secondary_available": self.secondary_model in models,
            "available_models": models,
        }

    @staticmethod
    def parse_json_response(raw_text: str) -> dict[str, Any]:
        """Parse a JSON object from an LLM response, stripping fences if present."""
        if not raw_text or not raw_text.strip():
            raise OllamaError("Ollama returned an empty response.")

        text = raw_text.strip()
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

        # Strip markdown code fences if any
        fenced = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE | re.DOTALL).strip()
        try:
            parsed = json.loads(fenced)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

        # Locate the first balanced JSON object
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            candidate = text[start : end + 1]
            try:
                parsed = json.loads(candidate)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError as exc:
                raise OllamaError(f"Invalid JSON returned by Ollama: {exc}") from exc

        raise OllamaError("Could not locate valid JSON object in Ollama response.")

    def _chat_json(
        self,
        model: str,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.0,
    ) -> tuple[dict[str, Any], str]:
        """Send a /api/chat request requesting JSON output."""
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        dynamic_ctx = min(4096, max(2048, (len(prompt) // 2) + 1024))
        payload = {
            "model": model,
            "messages": messages,
            "format": "json",
            "stream": False,
            "keep_alive": "15m",
            "options": {
                "temperature": temperature,
                "num_ctx": dynamic_ctx,
                "num_predict": 512,
            },
        }
        try:
            response = requests.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=self.timeout,
            )
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as exc:
            raise OllamaError(f"Ollama request failed for model '{model}': {exc}") from exc
        except ValueError as exc:
            raise OllamaError(f"Invalid HTTP JSON envelope from Ollama: {exc}") from exc

        content = (data.get("message") or {}).get("content", "")
        parsed = self.parse_json_response(content)
        return parsed, model

    def generate_json(
        self,
        prompt: str,
        system_prompt: str | None = None,
        model: str | None = None,
        temperature: float = 0.0,
        fallback_to_secondary: bool = True,
    ) -> tuple[dict[str, Any], str]:
        """Generate structured JSON using primary model, with optional secondary fallback."""
        chosen_model = model or self.primary_model
        try:
            return self._chat_json(
                model=chosen_model,
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=temperature,
            )
        except OllamaError as primary_exc:
            if (
                fallback_to_secondary
                and model is None
                and self.secondary_model
                and self.secondary_model != chosen_model
                and self.is_model_available(self.secondary_model)
            ):
                logger.warning(
                    "Primary model '%s' failed (%s); falling back to '%s'.",
                    chosen_model,
                    primary_exc,
                    self.secondary_model,
                )
                return self._chat_json(
                    model=self.secondary_model,
                    prompt=prompt,
                    system_prompt=system_prompt,
                    temperature=temperature,
                )
            raise
