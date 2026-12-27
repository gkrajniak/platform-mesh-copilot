import pytest
from pydantic import SecretStr

from pm_copilot.config import Settings
from pm_copilot.main import create_anthropic_client


def test_uses_the_proxy_token_and_url_when_a_token_is_set(settings: Settings) -> None:
    proxied = settings.model_copy(
        update={
            "anthropic_api_key": SecretStr("old-key"),
            "anthropic_base_url": "http://localhost:6655",
            "anthropic_auth_token": SecretStr("proxy-token"),
        }
    )

    client = create_anthropic_client(proxied)

    assert str(client.base_url).rstrip("/") == "http://localhost:6655"
    assert client.api_key is None
    assert client.auth_headers == {"Authorization": "Bearer proxy-token"}


def test_uses_the_api_key_without_a_proxy_token(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    direct = settings.model_copy(
        update={"anthropic_api_key": SecretStr("api-key"), "anthropic_auth_token": None}
    )

    client = create_anthropic_client(direct)

    assert client.api_key == "api-key"
    assert client.auth_token is None
    assert client.auth_headers == {"Authorization": "Bearer api-key"}
