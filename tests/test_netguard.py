import pytest

from localai.netguard import LocalNetworkError, validate_local_model_url


def test_allows_localhost_ollama():
    assert validate_local_model_url("http://127.0.0.1:11434") == "http://127.0.0.1:11434"


def test_allows_localhost_name():
    assert validate_local_model_url("http://localhost:1234/") == "http://localhost:1234"


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1:11434",
        "http://example.com:11434",
        "http://8.8.8.8:11434",
        "http://192.168.1.10:11434",
        "http://ollama.local:11434",
        "ftp://127.0.0.1:11434",
        "http://user:pass@127.0.0.1:11434",
    ],
)
def test_rejects_non_local_or_unsafe_urls(url):
    with pytest.raises(LocalNetworkError):
        validate_local_model_url(url)
