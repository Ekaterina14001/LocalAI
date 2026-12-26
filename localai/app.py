"""Точка входа: графический клиент или короткая проверка без окна."""

from __future__ import annotations

import argparse
import sys

from localai import __version__
from localai.llm import probe_model
from localai.store import Store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LocalAI — локальный помощник бухгалтера")
    parser.add_argument("--check", action="store_true", help="Проверить хранилище и локальную модель без окна")
    parser.add_argument("--version", action="store_true", help="Показать версию")
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    if args.check:
        return run_check()
    from localai.ui import run_ui

    run_ui()
    return 0


def run_check() -> int:
    store = Store()
    settings = store.settings()
    status = probe_model(settings)
    print(f"LocalAI {__version__}")
    print(f"Хранилище: {store.root}")
    print(f"Адрес модели: {settings.base_url}")
    print(status.message)
    if status.models:
        print("Модели: " + ", ".join(status.models[:12]))
    store.record("check_ran", ok=True)
    store.save()
    return 0 if status.available else 2


if __name__ == "__main__":
    sys.exit(main())
