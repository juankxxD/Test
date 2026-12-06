from __future__ import annotations

import asyncio
from typing import Any

import httpx


class AssistantProviderError(Exception):
    """Base error for the local generative model provider."""


class AssistantModelUnavailableError(AssistantProviderError):
    """Ollama or the configured model is not available locally."""


class AssistantModelTimeoutError(AssistantProviderError):
    """The local model did not respond before the configured timeout."""


class AssistantGenerationError(AssistantProviderError):
    """Ollama returned an invalid response or a generation error."""


class OllamaLocalProvider:
    def __init__(
        self,
        base_url: str,
        model: str,
        timeout_seconds: float,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._generation_semaphore = asyncio.Semaphore(1)

    async def status(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = await client.get(f"{self._base_url}/api/tags")
                response.raise_for_status()
            payload = response.json()
        except httpx.TimeoutException:
            return self._status(False, "timeout", "Ollama agotó el tiempo de espera.")
        except httpx.RequestError:
            return self._status(
                False,
                "service_unreachable",
                "No se pudo conectar con Ollama en la dirección local configurada.",
            )
        except httpx.HTTPStatusError:
            return self._status(
                False,
                "service_error",
                "Ollama respondió con un error al consultar sus modelos.",
            )
        except (ValueError, TypeError):
            return self._status(
                False,
                "invalid_response",
                "Ollama devolvió una respuesta de estado no válida.",
            )

        models = payload.get("models") if isinstance(payload, dict) else None
        if not isinstance(models, list):
            return self._status(
                False,
                "invalid_response",
                "Ollama no devolvió una lista de modelos instalada.",
            )
        available_models = {
            entry.get("name")
            for entry in models
            if isinstance(entry, dict) and isinstance(entry.get("name"), str)
        }
        if self._model not in available_models:
            return {
                **self._status(
                    False,
                    "model_not_downloaded",
                    f"El modelo local {self._model} no está descargado.",
                ),
                "ollama_available": True,
            }
        return {
            **self._status(True, "ready", "Ollama y el modelo están disponibles."),
            "ollama_available": True,
        }

    async def generate(self, system_prompt: str, prompt: str) -> str:
        try:
            async with asyncio.timeout(self._timeout_seconds):
                async with self._generation_semaphore:
                    return await self._generate_once(system_prompt, prompt)
        except TimeoutError as error:
            raise AssistantModelTimeoutError(
                "La generación local excedió el timeout configurado."
            ) from error

    async def _generate_once(self, system_prompt: str, prompt: str) -> str:
        status = await self.status()
        if status["state"] == "timeout":
            raise AssistantModelTimeoutError(status["message"])
        if not status["available"]:
            raise AssistantModelUnavailableError(status["message"])

        last_generation_error: AssistantGenerationError | None = None
        for attempt in range(2):
            current_prompt = prompt
            if attempt == 1:
                current_prompt = (
                    prompt
                    + "\n\nTu intento anterior no produjo texto utilizable. "
                    "Devuelve ahora únicamente un objeto JSON válido con "
                    "answer, used_source_ids e insufficient_evidence."
                )
            try:
                async with httpx.AsyncClient(
                    timeout=self._timeout_seconds,
                    follow_redirects=False,
                    trust_env=False,
                ) as client:
                    response = await client.post(
                        f"{self._base_url}/api/generate",
                        json={
                            "model": self._model,
                            "system": system_prompt,
                            "prompt": current_prompt,
                            "stream": False,
                            "format": "json",
                            "options": {
                                "temperature": 0.1,
                                "num_predict": 500,
                            },
                        },
                    )
                    response.raise_for_status()
                payload = response.json()
            except httpx.TimeoutException as error:
                raise AssistantModelTimeoutError(
                    "Ollama no generó una respuesta antes del timeout configurado."
                ) from error
            except httpx.RequestError as error:
                raise AssistantModelUnavailableError(
                    "No se pudo conectar con Ollama en la dirección local configurada."
                ) from error
            except httpx.HTTPStatusError as error:
                if error.response.status_code == 404:
                    raise AssistantModelUnavailableError(
                        f"El modelo local {self._model} ya no está disponible."
                    ) from error
                raise AssistantGenerationError(
                    f"Ollama respondió con HTTP {error.response.status_code}."
                ) from error
            except (ValueError, TypeError) as error:
                last_generation_error = AssistantGenerationError(
                    "Ollama devolvió una respuesta de generación no válida."
                )
                continue

            generated = (
                payload.get("response") if isinstance(payload, dict) else None
            )
            if isinstance(generated, str) and generated.strip():
                cleaned = generated.strip()
                if cleaned.startswith("```"):
                    lines = cleaned.splitlines()
                    if lines and lines[0].strip().startswith("```"):
                        lines = lines[1:]
                    if lines and lines[-1].strip() == "```":
                        lines = lines[:-1]
                    cleaned = "\n".join(lines).strip()
                return cleaned
            last_generation_error = AssistantGenerationError(
                "Ollama devolvió una respuesta vacía."
            )

        assert last_generation_error is not None
        raise last_generation_error

    def _status(
        self, available: bool, state: str, message: str
    ) -> dict[str, Any]:
        return {
            "provider": "ollama",
            "model": self._model,
            "available": available,
            "state": state,
            "message": message,
            "ollama_available": False,
            "local_only": True,
        }
