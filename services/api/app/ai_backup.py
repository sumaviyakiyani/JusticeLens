"""Legacy backup of real provider clients. Groq does legal reasoning; Gemini does embeddings.
Both are plain HTTPS calls, so keys stay on the server."""
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from .config import get_settings

T = TypeVar("T", bound=BaseModel)


class AIError(Exception):
    pass


def _groq_schema(model: type[BaseModel]) -> dict:
    schema = model.model_json_schema()

    def normalize(value: object) -> None:
        if isinstance(value, dict):
            properties = value.get("properties")
            if isinstance(properties, dict):
                value["additionalProperties"] = False
                value["required"] = list(properties)
                for property_schema in properties.values():
                    normalize(property_schema)
            for nested in value.values():
                normalize(nested)
        elif isinstance(value, list):
            for nested in value:
                normalize(nested)

    normalize(schema)
    return schema


class GroqLLM:
    def __init__(self):
        s = get_settings()
        if not (s.groq_api_key and s.groq_model):
            raise AIError(
                "Set GROQ_API_KEY and GROQ_MODEL in the server .env file."
            )
        self.key, self.model = s.groq_api_key, s.groq_model

    def structured(
        self,
        system: str,
        messages: list[dict],
        out: type[T],
        max_tokens: int = 8000,
    ) -> T:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                *messages,
            ],
            "temperature": 0,
            "max_completion_tokens": max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": out.__name__,
                    "schema": _groq_schema(out),
                    "strict": True,
                },
            },
        }
        for _ in range(2):
            try:
                r = httpx.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    json=body,
                    timeout=180,
                    headers={
                        "Authorization": f"Bearer {self.key}",
                        "Content-Type": "application/json",
                    },
                )
            except httpx.HTTPError as e:
                raise AIError(
                    f"Could not reach the Groq API: {type(e).__name__}"
                ) from e
            if r.status_code != 200:
                raise AIError(
                    f"Groq API error {r.status_code}: {r.text[:200]}"
                )
            try:
                content = r.json()["choices"][0]["message"]["content"]
                if not content:
                    raise AIError("Groq returned an empty response.")
                return out.model_validate_json(content)
            except AIError:
                raise
            except (KeyError, IndexError, TypeError, ValueError, ValidationError):
                continue
        raise AIError("Groq returned an unusable structured response.")


class GeminiEmbedder:
    def __init__(self):
        s = get_settings()
        if not s.gemini_api_key:
            raise AIError(
                "Embeddings are not configured. "
                "Set GEMINI_API_KEY in the server .env file."
            )
        self.key, self.model, self.dim = (
            s.gemini_api_key,
            s.gemini_embedding_model,
            s.embedding_dim,
        )

    def embed(
        self,
        texts: list[str],
        task: str = "RETRIEVAL_DOCUMENT",
    ) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), 50):
            reqs = [{
                "model": f"models/{self.model}",
                "content": {"parts": [{"text": t}]},
                "taskType": task,
                "outputDimensionality": self.dim,
            } for t in texts[i:i + 50]]
            try:
                r = httpx.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:batchEmbedContents",
                    json={"requests": reqs},
                    headers={"x-goog-api-key": self.key},
                    timeout=120,
                )
            except httpx.HTTPError as e:
                raise AIError(
                    f"Could not reach the Gemini API: {type(e).__name__}"
                ) from e
            if r.status_code != 200:
                raise AIError(
                    f"Gemini API error {r.status_code}: {r.text[:200]}"
                )
            vecs = [e["values"] for e in r.json()["embeddings"]]
            if any(len(v) != self.dim for v in vecs):
                raise AIError(
                    "Embedding size mismatch: the database expects "
                    f"{self.dim} dimensions (EMBEDDING_DIM)."
                )
            out += vecs
        return out


def get_llm() -> GroqLLM:
    return GroqLLM()


def get_embedder() -> GeminiEmbedder:
    return GeminiEmbedder()
