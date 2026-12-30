from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import anyio

from pm_copilot.account.content import (
    NavigationNode,
    build_content_configuration,
    content_configuration_name,
    is_copilot_managed,
)
from pm_copilot.account.gateway import AccountAccess, ContentConfigurationSummary

READY_WAIT_SECONDS = 30.0
POLL_INTERVAL_SECONDS = 1.0

type Operation = Literal["create", "update"]


class NotCopilotManagedError(Exception):
    def __init__(self, name: str) -> None:
        super().__init__(
            f"ContentConfiguration {name} already exists and was not created by the copilot, "
            "so the copilot may not change it"
        )
        self.name = name


class ContentConfigurations(Protocol):
    async def find_content_configuration(
        self, access: AccountAccess, name: str
    ) -> ContentConfigurationSummary | None: ...

    async def create_content_configuration(
        self, access: AccountAccess, content_configuration: dict[str, Any], *, dry_run: bool
    ) -> ContentConfigurationSummary: ...

    async def update_content_configuration(
        self, access: AccountAccess, content_configuration: dict[str, Any], *, dry_run: bool
    ) -> ContentConfigurationSummary: ...

    async def get_content_configuration(
        self, access: AccountAccess, name: str
    ) -> ContentConfigurationSummary: ...


@dataclass(frozen=True)
class AppliedContentConfiguration:
    summary: ContentConfigurationSummary
    ready: bool
    operation: Operation


async def choose_operation(
    gateway: ContentConfigurations, access: AccountAccess, node: NavigationNode
) -> Operation:
    name = content_configuration_name(node)
    existing = await gateway.find_content_configuration(access, name)
    if existing is None:
        return "create"
    if not is_copilot_managed(existing.labels):
        raise NotCopilotManagedError(name)
    return "update"


async def write_navigation_node(
    gateway: ContentConfigurations,
    access: AccountAccess,
    node: NavigationNode,
    operation: Operation,
    *,
    dry_run: bool,
) -> ContentConfigurationSummary:
    content_configuration = build_content_configuration(node, access.node_scope)
    if operation == "update":
        return await gateway.update_content_configuration(
            access, content_configuration, dry_run=dry_run
        )
    return await gateway.create_content_configuration(
        access, content_configuration, dry_run=dry_run
    )


async def apply_navigation_node(
    gateway: ContentConfigurations,
    access: AccountAccess,
    node: NavigationNode,
    ready_wait: float = READY_WAIT_SECONDS,
    interval: float = POLL_INTERVAL_SECONDS,
    sleep: Callable[[float], Awaitable[None]] = anyio.sleep,
) -> AppliedContentConfiguration:
    operation = await choose_operation(gateway, access, node)
    summary = await write_navigation_node(gateway, access, node, operation, dry_run=False)
    waited = 0.0
    while not summary.ready and waited < ready_wait:
        await sleep(interval)
        waited += interval
        summary = await gateway.get_content_configuration(access, summary.name)
    return AppliedContentConfiguration(summary, summary.ready, operation)
