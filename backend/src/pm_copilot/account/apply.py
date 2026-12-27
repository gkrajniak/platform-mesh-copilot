from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol

import anyio

from pm_copilot.account.content import NavigationNode, build_content_configuration
from pm_copilot.account.gateway import AccountAccess, ContentConfigurationSummary

READY_WAIT_SECONDS = 30.0
POLL_INTERVAL_SECONDS = 1.0


class ContentConfigurations(Protocol):
    async def create_content_configuration(
        self, access: AccountAccess, content_configuration: dict[str, Any], *, dry_run: bool
    ) -> ContentConfigurationSummary: ...

    async def get_content_configuration(
        self, access: AccountAccess, name: str
    ) -> ContentConfigurationSummary: ...


@dataclass(frozen=True)
class AppliedContentConfiguration:
    summary: ContentConfigurationSummary
    ready: bool


async def apply_navigation_node(
    gateway: ContentConfigurations,
    access: AccountAccess,
    node: NavigationNode,
    ready_wait: float = READY_WAIT_SECONDS,
    interval: float = POLL_INTERVAL_SECONDS,
    sleep: Callable[[float], Awaitable[None]] = anyio.sleep,
) -> AppliedContentConfiguration:
    summary = await gateway.create_content_configuration(
        access, build_content_configuration(node), dry_run=False
    )
    waited = 0.0
    while not summary.ready and waited < ready_wait:
        await sleep(interval)
        waited += interval
        summary = await gateway.get_content_configuration(access, summary.name)
    return AppliedContentConfiguration(summary, summary.ready)
