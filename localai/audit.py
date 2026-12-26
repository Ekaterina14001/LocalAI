"""Журнал действий без текста документов и без имён файлов."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

MAX_EVENTS = 500


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def make_event(event: str, ok: bool = True, **fields: Any) -> dict[str, Any]:
    safe: dict[str, Any] = {"ts": utc_now(), "event": event, "ok": bool(ok)}
    for key, value in fields.items():
        if key in {"doc_id", "count", "kind", "code", "chars"}:
            safe[key] = value
    return safe


def append_event(events: list[dict[str, Any]], event: dict[str, Any]) -> list[dict[str, Any]]:
    events.append(event)
    if len(events) > MAX_EVENTS:
        del events[: len(events) - MAX_EVENTS]
    return events


def event_contains_forbidden_text(event: dict[str, Any], forbidden: str) -> bool:
    if not forbidden:
        return False
    blob = " ".join(str(v) for v in event.values())
    return forbidden in blob
