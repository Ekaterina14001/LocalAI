"""Настройки клиента. Адрес модели всегда проверяется как локальный."""

from __future__ import annotations

from dataclasses import dataclass

from localai.netguard import LocalNetworkError, validate_local_model_url

DEFAULT_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = ""
DEFAULT_API = "auto"
API_CHOICES = ("auto", "ollama", "openai")


@dataclass
class Settings:
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    api: str = DEFAULT_API

    def normalized(self) -> "Settings":
        api = self.api if self.api in API_CHOICES else DEFAULT_API
        url = validate_local_model_url(self.base_url or DEFAULT_BASE_URL)
        return Settings(base_url=url, model=(self.model or "").strip(), api=api)

    def to_dict(self) -> dict[str, str]:
        return {"base_url": self.base_url, "model": self.model, "api": self.api}

    @classmethod
    def from_dict(cls, data: dict | None) -> "Settings":
        data = data or {}
        settings = cls(
            base_url=str(data.get("base_url") or DEFAULT_BASE_URL),
            model=str(data.get("model") or DEFAULT_MODEL),
            api=str(data.get("api") or DEFAULT_API),
        )
        try:
            return settings.normalized()
        except LocalNetworkError:
            return cls()
