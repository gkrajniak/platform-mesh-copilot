import json
from dataclasses import dataclass
from typing import Any, Literal

import httpx2

from pm_copilot.account.content import ACCOUNT_ENTITY, is_copilot_managed, luigi_nodes_of
from pm_copilot.account.gateway import (
    AccountAccess,
    ContentConfigurationSummary,
    GatewayAccessDeniedError,
    content_configuration_summary,
)

CONTENT_VIEW_PATH = (
    "/services/contentconfigurations/clusters/{kcp_path}"
    "/apis/ui.platform-mesh.io/v1alpha1/contentconfigurations"
)

type ViewLevel = Literal["organization", "open"]


@dataclass(frozen=True)
class PortalView:
    kcp_path: str
    level: ViewLevel
    items: list[ContentConfigurationSummary]


@dataclass(frozen=True)
class UnreadableView:
    kcp_path: str
    error: str


class PortalContentView:
    def __init__(self, http: httpx2.AsyncClient, kcp_url: str) -> None:
        self._http = http
        self._kcp_url = kcp_url.rstrip("/")

    def url(self, kcp_path: str) -> str:
        return self._kcp_url + CONTENT_VIEW_PATH.format(kcp_path=kcp_path)

    async def list_content_configurations(
        self, access: AccountAccess, kcp_path: str
    ) -> list[ContentConfigurationSummary]:
        response = await self._http.get(
            self.url(kcp_path),
            headers={"Authorization": f"Bearer {access.token.get_secret_value()}"},
        )
        if response.status_code in (httpx2.codes.UNAUTHORIZED, httpx2.codes.FORBIDDEN):
            raise GatewayAccessDeniedError(response.status_code)
        response.raise_for_status()
        return [content_configuration_summary(item) for item in response.json().get("items") or []]

    async def shown_on(self, access: AccountAccess) -> list[PortalView | UnreadableView]:
        views: list[tuple[str, ViewLevel]] = [(access.kcp_path, "open")]
        if not access.is_organization:
            views.insert(0, (access.organization_path, "organization"))
        results: list[PortalView | UnreadableView] = []
        for kcp_path, level in views:
            try:
                items = await self.list_content_configurations(access, kcp_path)
                results.append(PortalView(kcp_path, level, items))
            except GatewayAccessDeniedError:
                results.append(UnreadableView(kcp_path, "the user may not read it"))
            except (httpx2.HTTPError, ValueError) as error:
                results.append(UnreadableView(kcp_path, repr(error)))
        return results


def shows_on_accounts(node: Any) -> bool:
    return isinstance(node, dict) and ACCOUNT_ENTITY in str(node.get("entityType", ""))


def view_nodes(item: ContentConfigurationSummary, level: ViewLevel) -> list[Any]:
    nodes = luigi_nodes_of(item.configuration_result) or luigi_nodes_of(item.content) or []
    if level == "organization":
        return [node for node in nodes if shows_on_accounts(node)]
    return nodes


def origin_of(item: ContentConfigurationSummary, view: PortalView) -> str:
    if view.level == "open":
        return "from the platform or a provider"
    origin = f"in the organization {view.kcp_path}, shown on the pages of all its accounts"
    if is_copilot_managed(item.labels):
        origin += "; created by the copilot, it can update it only with the organization open"
    return origin


def format_portal_views(
    workspace_names: set[str], views: list[PortalView | UnreadableView]
) -> list[str]:
    nodes_lines: list[str] = []
    errors: list[str] = []
    for view in views:
        if isinstance(view, UnreadableView):
            errors.append(
                f"The portal's view of {view.kcp_path} could not be read ({view.error}), so "
                "nodes the portal adds from there are missing."
            )
            continue
        for item in view.items:
            if view.level == "open" and item.name in workspace_names:
                continue
            nodes = view_nodes(item, view.level)
            if nodes:
                nodes_json = json.dumps(nodes, separators=(",", ":"))
                nodes_lines.append(f"- {item.name} ({origin_of(item, view)}): nodes {nodes_json}")
    if nodes_lines:
        nodes_lines.insert(
            0,
            "The portal also shows these nodes on the open pages; they are not in this "
            "workspace, so they are read-only here:",
        )
    return nodes_lines + errors
