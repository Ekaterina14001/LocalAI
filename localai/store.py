"""Зашифрованное локальное хранилище настроек, извлечённого текста и журнала."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from localai.audit import append_event, make_event
from localai.config import Settings
from localai.crypto import CryptoError, decrypt_bytes, encrypt_bytes, load_or_create_key
from localai.paths import data_dir, ensure_private_dir, restrict_file

STORE_NAME = "store.enc"


class Store:
    def __init__(self, root: Path | None = None) -> None:
        self.root = ensure_private_dir(root or data_dir())
        self.path = self.root / STORE_NAME
        self.key = load_or_create_key(self.root)
        self.data = self._empty()
        self.load()

    def _empty(self) -> dict[str, Any]:
        return {
            "settings": Settings().to_dict(),
            "documents": [],
            "chat": [],
            "audit": [make_event("store_opened")],
        }

    def load(self) -> None:
        if not self.path.exists():
            self.save()
            return
        blob = self.path.read_bytes()
        try:
            raw = decrypt_bytes(self.key, blob)
            loaded = json.loads(raw.decode("utf-8"))
        except (CryptoError, json.JSONDecodeError, UnicodeDecodeError):
            self.data = self._empty()
            self.record("store_unreadable", ok=False, code="decrypt_failed")
            self.save()
            return
        empty = self._empty()
        empty.update({k: loaded.get(k, empty[k]) for k in empty})
        empty["settings"] = Settings.from_dict(loaded.get("settings")).to_dict()
        self.data = empty
        restrict_file(self.path)

    def save(self) -> None:
        payload = json.dumps(self.data, ensure_ascii=False).encode("utf-8")
        blob = encrypt_bytes(self.key, payload)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_bytes(blob)
        restrict_file(tmp)
        tmp.replace(self.path)
        restrict_file(self.path)

    def settings(self) -> Settings:
        return Settings.from_dict(self.data.get("settings"))

    def set_settings(self, settings: Settings) -> None:
        self.data["settings"] = settings.normalized().to_dict()
        self.record("settings_saved")
        self.save()

    def documents(self) -> list[dict[str, Any]]:
        return list(self.data.get("documents") or [])

    def set_documents(self, documents: list[dict[str, Any]]) -> None:
        self.data["documents"] = documents
        self.save()

    def chat(self) -> list[dict[str, str]]:
        return list(self.data.get("chat") or [])

    def set_chat(self, chat: list[dict[str, str]]) -> None:
        self.data["chat"] = chat[-40:]
        self.save()

    def record(self, event: str, ok: bool = True, **fields: Any) -> None:
        events = list(self.data.get("audit") or [])
        append_event(events, make_event(event, ok=ok, **fields))
        self.data["audit"] = events

    def clear_working_data(self) -> None:
        settings = self.data.get("settings")
        self.data = self._empty()
        if settings:
            self.data["settings"] = settings
        self.record("working_data_cleared")
        self.save()

    def audit_events(self) -> list[dict[str, Any]]:
        return list(self.data.get("audit") or [])
