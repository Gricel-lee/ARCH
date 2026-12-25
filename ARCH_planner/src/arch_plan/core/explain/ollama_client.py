"""Client of a local Ollama server (HTTP API, standard library only).

``OllamaClient.chat`` sends ``POST /api/chat`` (no streaming) and returns the text of the
answer. Failures raise an ``ExplanationModelError`` with what to do:

* Ollama is not running: ``OllamaUnavailableError`` ("start it with `ollama serve`");
* the model is not pulled: ``OllamaModelMissingError`` ("run `ollama pull qwen3:8b`");
* no answer within ``TIMEOUT_SECONDS``, or any other error of the server: ``ExplanationModelError``.

Any client with the same ``model`` attribute and ``chat`` / ``status`` methods
(``ChatClient``) can replace it, e.g. in tests.
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from collections.abc import Sequence
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict

from arch_plan.core.explain.config import ExplainParams
from arch_plan.core.explain.prompt import ChatMessage


class ExplanationModelError(RuntimeError):
    """The explanation model could not answer."""


class OllamaUnavailableError(ExplanationModelError):
    """The Ollama server is not reachable."""


class OllamaModelMissingError(ExplanationModelError):
    """The model is not pulled in Ollama."""


class ModelStatus(BaseModel):
    """Whether the explanation model can be used, and what to do if not."""

    model_config = ConfigDict(frozen=True)

    host: str
    model: str
    ready: bool
    message: str


class ChatClient(Protocol):
    """What the explainer needs from a model client."""

    model: str

    def chat(self, messages: Sequence[ChatMessage], schema: dict[str, Any] | None = None) -> str:
        """Text of the model's answer to ``messages`` (JSON following ``schema`` if given)."""
        ...

    def status(self) -> ModelStatus:
        """Whether the model can be used."""
        ...


def pull_hint(model: str) -> str:
    """The command that downloads ``model``."""
    return f"run `ollama pull {model}`"


def same_model(name: str, wanted: str) -> bool:
    """True if the Ollama model ``name`` is ``wanted`` (a name without tag means ``:latest``)."""

    def with_tag(model: str) -> str:
        return model if ":" in model else f"{model}:latest"

    return with_tag(name) == with_tag(wanted)


class OllamaClient:
    """Chat with one model of a local Ollama server."""

    def __init__(self, params: ExplainParams | None = None) -> None:
        """Use the model, host and options of ``params`` (defaults: ``ExplainParams()``)."""
        self.params: ExplainParams = params or ExplainParams()
        self.model: str = self.params.MODEL
        self.host: str = self.params.HOST.rstrip("/")

    # ------------------------------------------------------------------
    # HTTP
    # ------------------------------------------------------------------

    def unavailable(self) -> OllamaUnavailableError:
        """Error raised when the server does not answer."""
        return OllamaUnavailableError(
            f"Ollama is not running at {self.host}: start it with `ollama serve` "
            f"(and {pull_hint(self.model)} if the model is not downloaded yet)."
        )

    def model_missing(self) -> OllamaModelMissingError:
        """Error raised when the model is not pulled."""
        return OllamaModelMissingError(
            f"The model '{self.model}' is not available in Ollama at {self.host}: {pull_hint(self.model)}."
        )

    def request(self, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 10.0) -> Any:
        """JSON answer of ``method path`` on the server.

        Raises:
            OllamaUnavailableError: if the server is not reachable.
            OllamaModelMissingError: if the server answers that the model is not found.
            ExplanationModelError: on a timeout or another error of the server.
        """
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            f"{self.host}{path}", data=data, method=method, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raise self.http_error(error) from error
        except TimeoutError as error:
            raise ExplanationModelError(
                f"The model '{self.model}' did not answer within {timeout:.0f} s "
                "(EXPLANATION.TIMEOUT_SECONDS of config.json)."
            ) from error
        except (urllib.error.URLError, ConnectionError) as error:
            if isinstance(getattr(error, "reason", None), (TimeoutError, socket.timeout)):
                raise ExplanationModelError(f"Ollama at {self.host} did not answer within {timeout:.0f} s.") from error
            raise self.unavailable() from error

    def http_error(self, error: urllib.error.HTTPError) -> ExplanationModelError:
        """The error matching an HTTP error answer of the server."""
        try:
            detail = json.loads(error.read().decode("utf-8")).get("error", "")
        except (ValueError, AttributeError):
            detail = ""
        if error.code == 404 and "not found" in str(detail).lower():
            return self.model_missing()
        return ExplanationModelError(f"Ollama answered {error.code}: {detail or error.reason}")

    # ------------------------------------------------------------------
    # API
    # ------------------------------------------------------------------

    def pulled_models(self) -> list[str]:
        """Names of the models pulled in Ollama.

        Raises:
            OllamaUnavailableError: if the server is not reachable.
        """
        answer = self.request("GET", "/api/tags")
        return [str(m.get("name", "")) for m in answer.get("models", [])]

    def status(self) -> ModelStatus:
        """Whether the server runs and the model is pulled (never raises)."""
        try:
            pulled = self.pulled_models()
        except ExplanationModelError as error:
            return ModelStatus(host=self.host, model=self.model, ready=False, message=str(error))
        if not any(same_model(name, self.model) for name in pulled):
            return ModelStatus(host=self.host, model=self.model, ready=False, message=str(self.model_missing()))
        return ModelStatus(host=self.host, model=self.model, ready=True, message=f"{self.model} is ready")

    def chat_body(self, messages: Sequence[ChatMessage], schema: dict[str, Any] | None) -> dict[str, Any]:
        """Body of ``POST /api/chat``."""
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [m.model_dump() for m in messages],
            "stream": False,
            "options": {"temperature": self.params.TEMPERATURE, "num_ctx": self.params.CONTEXT_TOKENS},
        }
        if schema is not None:
            body["format"] = schema
        if self.params.THINK is not None:
            body["think"] = self.params.THINK
        return body

    def chat(self, messages: Sequence[ChatMessage], schema: dict[str, Any] | None = None) -> str:
        """Text of the model's answer to ``messages`` (JSON following ``schema`` if given).

        Raises:
            ExplanationModelError: (or a subclass) if the model cannot answer.
        """
        answer = self.request("POST", "/api/chat", self.chat_body(messages, schema), self.params.TIMEOUT_SECONDS)
        content = answer.get("message", {}).get("content")
        if not isinstance(content, str) or not content.strip():
            raise ExplanationModelError(f"The model '{self.model}' gave an empty answer.")
        return content
