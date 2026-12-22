"""Сеть разрешена только к локальной модели на этом компьютере."""

from __future__ import annotations

import http.client
import ipaddress
import socket
from urllib.parse import urlparse

ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}


class LocalNetworkError(Exception):
    pass


def validate_local_model_url(url: str) -> str:
    raw = (url or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme != "http":
        raise LocalNetworkError(
            "Адрес модели должен начинаться с http:// и указывать на этот компьютер."
        )
    if parsed.username or parsed.password:
        raise LocalNetworkError("В адресе модели не должно быть логина и пароля.")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise LocalNetworkError(
            "Разрешён только адрес локальной модели: localhost или 127.0.0.1."
        )
    if parsed.path not in ("", "/"):
        # Путь допустим: LM Studio и похожие серверы могут жить за префиксом.
        pass
    _resolve_loopback(host, parsed.port or 80)
    return raw.rstrip("/")


def local_http(
    method: str,
    url: str,
    body: bytes | None = None,
    timeout: float = 30.0,
    headers: dict[str, str] | None = None,
) -> tuple[int, bytes]:
    parsed = urlparse(url)
    validate_local_model_url(_origin(url))
    host = (parsed.hostname or "").lower()
    port = parsed.port or 80
    ip = _resolve_loopback(host, port)
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    req_headers = {
        "Host": host if parsed.port is None else f"{host}:{port}",
        "Accept": "application/json",
        "Connection": "close",
    }
    if body is not None:
        req_headers["Content-Type"] = "application/json"
    if headers:
        req_headers.update(headers)
    conn = http.client.HTTPConnection(ip, port, timeout=timeout)
    try:
        conn.request(method, path, body=body, headers=req_headers)
        response = conn.getresponse()
        data = response.read()
        if 300 <= response.status < 400:
            raise LocalNetworkError("Перенаправление с локальной модели запрещено.")
        return response.status, data
    except LocalNetworkError:
        raise
    except OSError as exc:
        raise LocalNetworkError("Локальная модель недоступна на этом компьютере.") from exc
    finally:
        conn.close()


def _origin(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if parsed.port:
        return f"{parsed.scheme}://{host}:{parsed.port}"
    return f"{parsed.scheme}://{host}"


def _resolve_loopback(host: str, port: int) -> str:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise LocalNetworkError("Не удалось найти локальный адрес модели.") from exc
    if not infos:
        raise LocalNetworkError("Не удалось найти локальный адрес модели.")
    chosen = None
    for info in infos:
        ip_text = info[4][0]
        ip = ipaddress.ip_address(ip_text)
        if not ip.is_loopback:
            raise LocalNetworkError(
                "Адрес модели указывает не на этот компьютер. Запрос отклонён."
            )
        if chosen is None:
            chosen = ip_text
    if chosen is None:
        raise LocalNetworkError("Адрес модели указывает не на этот компьютер.")
    return chosen
