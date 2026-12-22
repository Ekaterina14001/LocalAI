"""Каталог локального хранилища. Данные остаются на этом компьютере."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def data_dir() -> Path:
    override = os.environ.get("LOCALAI_DATA_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / "LocalAI"
        return Path.home() / "AppData" / "Local" / "LocalAI"
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / "LocalAI"
    return Path.home() / ".local" / "share" / "LocalAI"


def ensure_private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    if sys.platform == "win32":
        _restrict_windows_acl(path)
    return path


def restrict_file(path: Path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    if sys.platform == "win32":
        _restrict_windows_acl(path)


def _restrict_windows_acl(path: Path) -> None:
    """Оставить доступ текущему пользователю. Ошибки не должны ронять приложение."""
    import subprocess

    user = os.environ.get("USERNAME")
    if not user:
        return
    try:
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:(OI)(CI)F"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        pass
