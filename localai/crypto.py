"""Шифрование локального хранилища ключом, привязанным к учётной записи ОС."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from localai.paths import restrict_file

AAD = b"LocalAI-store-v1"
NONCE_LEN = 12
KEY_LEN = 32


class CryptoError(Exception):
    pass


def load_or_create_key(data_dir: Path) -> bytes:
    if sys.platform == "win32":
        return _windows_key(data_dir)
    return _file_key(data_dir / "store.key")


def encrypt_bytes(key: bytes, plaintext: bytes) -> bytes:
    nonce = os.urandom(NONCE_LEN)
    return nonce + AESGCM(key).encrypt(nonce, plaintext, AAD)


def decrypt_bytes(key: bytes, blob: bytes) -> bytes:
    if len(blob) < NONCE_LEN + 16:
        raise CryptoError("Повреждённое локальное хранилище")
    nonce, ciphertext = blob[:NONCE_LEN], blob[NONCE_LEN:]
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, AAD)
    except Exception as exc:
        raise CryptoError("Не удалось расшифровать локальное хранилище") from exc


def _file_key(path: Path) -> bytes:
    if path.exists():
        key = path.read_bytes()
        if len(key) != KEY_LEN:
            raise CryptoError("Некорректный ключ хранилища")
        restrict_file(path)
        return key
    key = os.urandom(KEY_LEN)
    path.write_bytes(key)
    restrict_file(path)
    return key


def _windows_key(data_dir: Path) -> bytes:
    wrapped_path = data_dir / "store.key.dpapi"
    if wrapped_path.exists():
        wrapped = wrapped_path.read_bytes()
        key = _dpapi_unprotect(wrapped)
        if len(key) != KEY_LEN:
            raise CryptoError("Некорректный ключ хранилища")
        restrict_file(wrapped_path)
        return key
    key = os.urandom(KEY_LEN)
    wrapped_path.write_bytes(_dpapi_protect(key))
    restrict_file(wrapped_path)
    return key


def _dpapi_protect(data: bytes) -> bytes:
    return _dpapi_crypt(data, protect=True)


def _dpapi_unprotect(data: bytes) -> bytes:
    return _dpapi_crypt(data, protect=False)


def _dpapi_crypt(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    flags = 0x1  # CRYPTPROTECT_UI_FORBIDDEN
    if protect:
        ok = crypt32.CryptProtectData(
            ctypes.byref(blob_in),
            "LocalAI",
            None,
            None,
            None,
            flags,
            ctypes.byref(blob_out),
        )
    else:
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(blob_in),
            None,
            None,
            None,
            None,
            flags,
            ctypes.byref(blob_out),
        )
    if not ok:
        raise CryptoError("DPAPI не смог защитить ключ хранилища")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)
