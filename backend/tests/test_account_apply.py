import json
from dataclasses import dataclass, field
from typing import Any

import pytest
from pydantic import AnyHttpUrl, SecretStr

from pm_copilot.account.apply import (
    NotCopilotManagedError,
    apply_navigation_node,
    choose_operation,
)
from pm_copilot.account.content import NavigationNode
from pm_copilot.account.gateway import AccountAccess, Condition, ContentConfigurationSummary

pytestmark = pytest.mark.anyio

ACCESS = AccountAccess(SecretStr("id-token"), "root:orgs:sub:a1")
DOCS = NavigationNode(label="Docs", path_segment="docs", url=AnyHttpUrl("https://example.com/"))
COPILOT_LABELS = {"app.kubernetes.io/managed-by": "pm-copilot"}


def summary(
    ready: str | None,
    *,
    generation: int = 1,
    observed: int = 1,
    labels: dict[str, str] | None = None,
) -> ContentConfigurationSummary:
    conditions = [Condition("Ready", ready, observed_generation=observed)] if ready else []
    return ContentConfigurationSummary(
        "copilot-docs", conditions, labels=labels or {}, generation=generation
    )


@dataclass
class FakeGateway:
    reads: list[ContentConfigurationSummary]
    existing: ContentConfigurationSummary | None = None
    written: ContentConfigurationSummary = field(default_factory=lambda: summary(None))
    writes: list[tuple[str, dict[str, Any], bool]] = field(default_factory=list)
    read_names: list[str] = field(default_factory=list)

    async def find_content_configuration(
        self, access: AccountAccess, name: str
    ) -> ContentConfigurationSummary | None:
        return self.existing

    async def create_content_configuration(
        self, access: AccountAccess, content_configuration: dict[str, Any], *, dry_run: bool
    ) -> ContentConfigurationSummary:
        self.writes.append(("create", content_configuration, dry_run))
        return self.written

    async def update_content_configuration(
        self, access: AccountAccess, content_configuration: dict[str, Any], *, dry_run: bool
    ) -> ContentConfigurationSummary:
        self.writes.append(("update", content_configuration, dry_run))
        return self.written

    async def get_content_configuration(
        self, access: AccountAccess, name: str
    ) -> ContentConfigurationSummary:
        self.read_names.append(name)
        return self.reads.pop(0)


async def no_sleep(seconds: float) -> None:
    return None


async def test_creates_a_new_node_and_waits_until_it_is_ready() -> None:
    gateway = FakeGateway([summary("False"), summary("True")])

    applied = await apply_navigation_node(gateway, ACCESS, DOCS, sleep=no_sleep)

    assert applied.ready
    assert applied.operation == "create"
    [(operation, content_configuration, dry_run)] = gateway.writes
    assert operation == "create"
    assert content_configuration["metadata"]["name"] == "copilot-docs"
    assert dry_run is False
    assert gateway.read_names == ["copilot-docs", "copilot-docs"]


async def test_updates_a_node_the_copilot_created() -> None:
    gateway = FakeGateway(
        [summary("True", generation=2, observed=2)],
        existing=summary("True", labels=COPILOT_LABELS),
        written=summary("True", generation=2, observed=1),
    )

    applied = await apply_navigation_node(gateway, ACCESS, DOCS, sleep=no_sleep)

    assert applied.operation == "update"
    assert applied.ready
    assert [operation for operation, _, _ in gateway.writes] == ["update"]
    assert gateway.read_names == ["copilot-docs"]


async def test_refuses_to_change_a_content_configuration_it_did_not_create() -> None:
    gateway = FakeGateway([], existing=summary("True", labels={"owner": "someone"}))

    with pytest.raises(NotCopilotManagedError):
        await apply_navigation_node(gateway, ACCESS, DOCS, sleep=no_sleep)

    assert gateway.writes == []


async def test_chooses_create_when_nothing_exists() -> None:
    assert await choose_operation(FakeGateway([]), ACCESS, DOCS) == "create"


async def test_stops_waiting_after_the_ready_wait() -> None:
    gateway = FakeGateway([summary("False")] * 5)

    applied = await apply_navigation_node(
        gateway, ACCESS, DOCS, ready_wait=3, interval=1, sleep=no_sleep
    )

    assert not applied.ready
    assert len(gateway.read_names) == 3


def test_counts_ready_only_for_the_current_generation() -> None:
    assert not summary("True", generation=2, observed=1).ready
    assert summary("True", generation=2, observed=2).ready
    assert not summary("False").ready
    assert ContentConfigurationSummary("x", [Condition("Ready", "True")]).ready


@pytest.mark.parametrize(
    ("kcp_path", "entity_label", "entity_type"),
    [
        ("root:orgs:sub", "main", "main"),
        ("root:orgs:sub:a1", "core_platform-mesh_io_account", "main.core_platform-mesh_io_account"),
        (
            "root:orgs:sub:a1:team",
            "core_platform-mesh_io_account",
            "main.core_platform-mesh_io_account",
        ),
    ],
)
async def test_writes_the_node_for_the_level_that_is_open(
    kcp_path: str, entity_label: str, entity_type: str
) -> None:
    gateway = FakeGateway([summary("True")])
    access = AccountAccess(SecretStr("id-token"), kcp_path)

    await apply_navigation_node(gateway, access, DOCS, sleep=no_sleep)

    [(_, content_configuration, _)] = gateway.writes
    assert content_configuration["metadata"]["labels"]["ui.platform-mesh.io/entity"] == entity_label
    content = json.loads(content_configuration["spec"]["inlineConfiguration"]["content"])
    assert content["luigiConfigFragment"]["data"]["nodes"][0]["entityType"] == entity_type
