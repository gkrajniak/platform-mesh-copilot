import json
from typing import Any

import httpx2
import pytest
from pydantic import SecretStr

from pm_copilot.account.gateway import AccountAccess
from pm_copilot.account.portal_view import (
    PortalContentView,
    PortalView,
    UnreadableView,
    format_portal_views,
)

pytestmark = pytest.mark.anyio

KCP_URL = "https://kcp.example"
TOKEN = "portal-id-token"
ACCOUNT = AccountAccess(SecretStr(TOKEN), "root:orgs:sub:a1")
ORGANIZATION = AccountAccess(SecretStr(TOKEN), "root:orgs:sub")
ACCOUNT_NODE_TYPE = "main.core_platform-mesh_io_account"


def item(name: str, *nodes: dict[str, Any], managed: bool = False) -> dict[str, Any]:
    labels = {"app.kubernetes.io/managed-by": "pm-copilot"} if managed else {}
    result = json.dumps({"luigiConfigFragment": {"data": {"nodes": list(nodes)}}})
    return {
        "metadata": {"name": name, "labels": labels},
        "status": {"conditions": [], "configurationResult": result},
    }


def node(path_segment: str, entity_type: str = ACCOUNT_NODE_TYPE) -> dict[str, Any]:
    return {"pathSegment": path_segment, "entityType": entity_type}


VIEWS = {
    "root:orgs:sub": [
        item("copilot-hello-node", node("hello-node"), managed=True),
        item("main-iam-ui", node("members", "main")),
    ],
    "root:orgs:sub:a1": [
        item("copilot-hello", node("hello"), managed=True),
        item("httpbin-ui", node("httpbins")),
    ],
}


def portal_view(
    views: dict[str, list[dict[str, Any]]] | None = None,
    status: dict[str, int] | None = None,
    requests: list[httpx2.Request] | None = None,
) -> PortalContentView:
    served = VIEWS if views is None else views

    def handle(request: httpx2.Request) -> httpx2.Response:
        if requests is not None:
            requests.append(request)
        kcp_path = request.url.path.split("/clusters/")[1].split("/")[0]
        if status and kcp_path in status:
            return httpx2.Response(status[kcp_path])
        return httpx2.Response(200, json={"items": served.get(kcp_path, [])})

    return PortalContentView(httpx2.AsyncClient(transport=httpx2.MockTransport(handle)), KCP_URL)


async def test_reads_the_portal_views_of_the_organization_and_the_account_as_the_user() -> None:
    requests: list[httpx2.Request] = []

    await portal_view(requests=requests).shown_on(ACCOUNT)

    assert [str(request.url) for request in requests] == [
        f"{KCP_URL}/services/contentconfigurations/clusters/root:orgs:sub"
        "/apis/ui.platform-mesh.io/v1alpha1/contentconfigurations",
        f"{KCP_URL}/services/contentconfigurations/clusters/root:orgs:sub:a1"
        "/apis/ui.platform-mesh.io/v1alpha1/contentconfigurations",
    ]
    assert all(request.headers["Authorization"] == f"Bearer {TOKEN}" for request in requests)


async def test_reads_only_the_organization_view_when_the_organization_is_open() -> None:
    requests: list[httpx2.Request] = []

    views = await portal_view(requests=requests).shown_on(ORGANIZATION)

    assert [view.kcp_path for view in views] == ["root:orgs:sub"]
    assert len(requests) == 1


async def test_lists_the_nodes_the_portal_adds_to_the_account_pages() -> None:
    views = await portal_view().shown_on(ACCOUNT)

    lines = format_portal_views({"copilot-hello"}, views)

    assert lines[0].startswith("The portal also shows these nodes on the open pages")
    assert lines[1:] == [
        "- copilot-hello-node (in the organization root:orgs:sub, shown on the pages of all its "
        "accounts; created by the copilot, it can update it only with the organization open): "
        f'nodes [{{"pathSegment":"hello-node","entityType":"{ACCOUNT_NODE_TYPE}"}}]',
        "- httpbin-ui (from the platform or a provider): "
        f'nodes [{{"pathSegment":"httpbins","entityType":"{ACCOUNT_NODE_TYPE}"}}]',
    ]


async def test_lists_the_organization_nodes_when_the_organization_is_open() -> None:
    views = await portal_view().shown_on(ORGANIZATION)

    lines = format_portal_views({"copilot-hello-node"}, views)

    assert lines[1:] == [
        '- main-iam-ui (from the platform or a provider): nodes [{"pathSegment":"members",'
        '"entityType":"main"}]'
    ]


async def test_reports_a_view_the_user_may_not_read() -> None:
    views = await portal_view(status={"root:orgs:sub": 403}).shown_on(ACCOUNT)

    assert views[0] == UnreadableView("root:orgs:sub", "the user may not read it")
    lines = format_portal_views({"copilot-hello"}, views)
    assert lines[-1] == (
        "The portal's view of root:orgs:sub could not be read (the user may not read it), so "
        "nodes the portal adds from there are missing."
    )
    assert any(line.startswith("- httpbin-ui") for line in lines)


async def test_reports_a_view_that_fails() -> None:
    views = await portal_view(status={"root:orgs:sub:a1": 500}).shown_on(ACCOUNT)

    assert isinstance(views[1], UnreadableView)
    assert "500" in views[1].error


def test_adds_nothing_when_the_portal_adds_no_nodes() -> None:
    assert format_portal_views(set(), [PortalView("root:orgs:sub:a1", "open", [])]) == []


@pytest.mark.parametrize(
    ("kcp_path", "organization_path", "is_organization"),
    [
        ("root:orgs:sub", "root:orgs:sub", True),
        ("root:orgs:sub:a1", "root:orgs:sub", False),
        ("root:orgs:sub:a1:team", "root:orgs:sub", False),
    ],
)
def test_finds_the_organization_of_the_open_path(
    kcp_path: str, organization_path: str, is_organization: bool
) -> None:
    access = AccountAccess(SecretStr(TOKEN), kcp_path)

    assert access.organization_path == organization_path
    assert access.is_organization is is_organization
