from dataclasses import dataclass, field
from typing import Any

import pytest
from pydantic import AnyHttpUrl, SecretStr

from pm_copilot.account.apply import apply_navigation_node
from pm_copilot.account.content import NavigationNode
from pm_copilot.account.gateway import AccountAccess, Condition, ContentConfigurationSummary

pytestmark = pytest.mark.anyio

ACCESS = AccountAccess(SecretStr("id-token"), "root:orgs:sub:a1")
DOCS = NavigationNode(label="Docs", path_segment="docs", url=AnyHttpUrl("https://example.com/"))


def summary(ready: str | None) -> ContentConfigurationSummary:
    return ContentConfigurationSummary("copilot-docs", [Condition("Ready", ready)] if ready else [])


@dataclass
class FakeGateway:
    reads: list[ContentConfigurationSummary]
    created: list[tuple[dict[str, Any], bool]] = field(default_factory=list)
    read_names: list[str] = field(default_factory=list)

    async def create_content_configuration(
        self, access: AccountAccess, content_configuration: dict[str, Any], *, dry_run: bool
    ) -> ContentConfigurationSummary:
        self.created.append((content_configuration, dry_run))
        return summary(None)

    async def get_content_configuration(
        self, access: AccountAccess, name: str
    ) -> ContentConfigurationSummary:
        self.read_names.append(name)
        return self.reads.pop(0)


async def no_sleep(seconds: float) -> None:
    return None


async def test_creates_the_node_and_waits_until_it_is_ready() -> None:
    gateway = FakeGateway([summary("False"), summary("True")])

    applied = await apply_navigation_node(gateway, ACCESS, DOCS, sleep=no_sleep)

    assert applied.ready
    [(content_configuration, dry_run)] = gateway.created
    assert content_configuration["metadata"]["name"] == "copilot-docs"
    assert dry_run is False
    assert gateway.read_names == ["copilot-docs", "copilot-docs"]


async def test_stops_waiting_after_the_ready_wait() -> None:
    gateway = FakeGateway([summary("False")] * 5)

    applied = await apply_navigation_node(
        gateway,
        ACCESS,
        DOCS,
        ready_wait=3,
        interval=1,
        sleep=no_sleep,
    )

    assert not applied.ready
    assert len(gateway.read_names) == 3
