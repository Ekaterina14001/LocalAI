from pathlib import Path

from localai.audit import event_contains_forbidden_text
from localai.store import Store


SECRET = "ООО Ромашка ИНН 7701234567 сумма 150000"


def test_store_is_encrypted_and_private(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("LOCALAI_DATA_DIR", str(tmp_path / "data"))
    store = Store()
    store.set_documents(
        [
            {
                "doc_id": "abc123",
                "name": "secret.csv",
                "path": str(tmp_path / "secret.csv"),
                "kind": "table",
                "text": SECRET,
                "warning": "",
                "ok": True,
                "chars": len(SECRET),
                "sha256": "00",
            }
        ]
    )
    store.record("document_read", doc_id="abc123", kind="table", chars=len(SECRET))
    store.save()

    blob = store.path.read_bytes()
    assert SECRET.encode("utf-8") not in blob
    assert b"secret.csv" not in blob
    mode = store.path.stat().st_mode & 0o777
    assert mode & 0o077 == 0

    reloaded = Store(store.root)
    assert reloaded.documents()[0]["text"] == SECRET


def test_audit_keeps_ids_without_document_text(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("LOCALAI_DATA_DIR", str(tmp_path / "data"))
    store = Store()
    store.record("document_read", ok=True, doc_id="abc123", kind="table", chars=10)
    store.save()
    for event in store.audit_events():
        assert not event_contains_forbidden_text(event, SECRET)
        assert "text" not in event
        assert "name" not in event
        assert "path" not in event


def test_settings_reject_cloud_url(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("LOCALAI_DATA_DIR", str(tmp_path / "data"))
    store = Store()
    from localai.config import Settings
    from localai.netguard import LocalNetworkError
    import pytest

    with pytest.raises(LocalNetworkError):
        store.set_settings(Settings(base_url="http://api.openai.com"))
    assert store.settings().base_url.startswith("http://127.0.0.1")
