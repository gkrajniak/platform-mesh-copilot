import json
from dataclasses import dataclass, field
from typing import Any

import httpx2
import pytest
from pydantic import AnyHttpUrl, SecretStr

from pm_copilot.account.content import NavigationNode, build_content_configuration
from pm_copilot.account.gateway import (
    AccountAccess,
    AccountGateway,
    Condition,
    ContentConfigurationSummary,
    GatewayAccessDeniedError,
    GatewayQueryError,
    InvalidKcpPathError,
    format_content_configurations,
    input_type_name,
)

pytestmark = pytest.mark.anyio

URL_TEMPLATE = "https://pm.example:31000/gateway/api/clusters/{kcp_path}/graphql"
ACCESS = AccountAccess(SecretStr("id-token"), "root:orgs:sub:a1")


def listed(*items: dict[str, object]) -> dict[str, object]:
    return {
        "data": {"ui_platform_mesh_io": {"v1alpha1": {"ContentConfigurations": {"items": items}}}}
    }


@dataclass
class FakeGateway:
    response: httpx2.Response
    requests: list[httpx2.Request] = field(default_factory=list)

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self.response

    async def list(self) -> list[ContentConfigurationSummary]:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(self)) as http:
            return await AccountGateway(http, URL_TEMPLATE).list_content_configurations(ACCESS)


async def test_lists_the_content_configurations_with_their_conditions() -> None:
    gateway = FakeGateway(
        httpx2.Response(
            200,
            json=listed(
                {
                    "metadata": {"name": "httpbin"},
                    "status": {
                        "conditions": [
                            {"type": "Ready", "status": "True", "reason": None, "message": None}
                        ]
                    },
                },
                {"metadata": {"name": "fresh"}, "status": None},
            ),
        )
    )

    assert await gateway.list() == [
        ContentConfigurationSummary("httpbin", [Condition("Ready", "True")]),
        ContentConfigurationSummary("fresh", []),
    ]


async def test_queries_the_gateway_of_the_workspace_with_the_user_token() -> None:
    gateway = FakeGateway(httpx2.Response(200, json=listed()))

    await gateway.list()

    [request] = gateway.requests
    assert request.method == "POST"
    assert (
        str(request.url) == "https://pm.example:31000/gateway/api/clusters/root:orgs:sub:a1/graphql"
    )
    assert request.headers["Authorization"] == "Bearer id-token"
    assert "ContentConfigurations" in json.loads(request.content)["query"]


@pytest.mark.parametrize("status_code", [401, 403])
async def test_reports_a_refused_token(status_code: int) -> None:
    with pytest.raises(GatewayAccessDeniedError):
        await FakeGateway(httpx2.Response(status_code)).list()


async def test_reports_graphql_errors() -> None:
    gateway = FakeGateway(
        httpx2.Response(200, json={"data": None, "errors": [{"message": "forbidden"}]})
    )

    with pytest.raises(GatewayQueryError, match="forbidden"):
        await gateway.list()


@pytest.mark.parametrize(
    "kcp_path",
    ["root", "root:platform-mesh-system", "root:orgs", "root:orgs:Sub", "root:orgs:sub/../x", ""],
)
def test_accepts_only_organization_and_account_workspaces(kcp_path: str) -> None:
    with pytest.raises(InvalidKcpPathError):
        AccountAccess(SecretStr("id-token"), kcp_path)


def test_keeps_the_token_out_of_its_representation() -> None:
    assert "id-token" not in repr(ACCESS)


def test_needs_the_workspace_placeholder_in_the_url() -> None:
    with pytest.raises(ValueError, match="kcp_path"):
        AccountGateway(httpx2.AsyncClient(), "https://pm.example/gateway/graphql")


def test_formats_the_content_configurations_for_the_model() -> None:
    items = [
        ContentConfigurationSummary("httpbin", [Condition("Ready", "False", "Invalid")]),
        ContentConfigurationSummary("fresh", []),
    ]

    assert format_content_configurations("root:orgs:sub:a1", items) == (
        "ContentConfigurations in the workspace root:orgs:sub:a1:\n"
        "- httpbin: Ready=False (Invalid)\n"
        "- fresh: no conditions yet"
    )
    assert format_content_configurations("root:orgs:sub:a1", []) == (
        "The workspace root:orgs:sub:a1 has no ContentConfigurations of its own."
    )


TYPENAME = {"data": {"ui_platform_mesh_io": {"v1alpha1": {"__typename": "UiV1alpha1Query"}}}}


def created(name: str, ready: str | None = None) -> dict[str, object]:
    status = {"conditions": [{"type": "Ready", "status": ready}]} if ready else None
    return {"metadata": {"name": name}, "status": status}


@dataclass
class ScriptedGateway:
    responses: list[dict[str, Any]]
    requests: list[dict[str, object]] = field(default_factory=list)

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        return httpx2.Response(200, json=self.responses.pop(0))

    def gateway(self) -> AccountGateway:
        return AccountGateway(
            httpx2.AsyncClient(transport=httpx2.MockTransport(self)), URL_TEMPLATE
        )


def test_derives_the_input_type_from_the_version_type() -> None:
    assert input_type_name("UiPlatformMeshIoV1alpha1Query", "ContentConfiguration") == (
        "UiPlatformMeshIoV1alpha1ContentConfiguration_Input"
    )
    with pytest.raises(GatewayQueryError):
        input_type_name("Unexpected", "ContentConfiguration")


@pytest.mark.parametrize("dry_run", [True, False])
async def test_creates_a_content_configuration_with_the_gateway_input_type(dry_run: bool) -> None:
    scripted = ScriptedGateway(
        [
            TYPENAME,
            {
                "data": {
                    "ui_platform_mesh_io": {
                        "v1alpha1": {"createContentConfiguration": created("copilot-docs")}
                    }
                }
            },
        ]
    )
    content_configuration = {"kind": "ContentConfiguration", "metadata": {"name": "copilot-docs"}}

    summary = await scripted.gateway().create_content_configuration(
        ACCESS, content_configuration, dry_run=dry_run
    )

    assert summary == ContentConfigurationSummary("copilot-docs", [])
    typename_request, mutation = scripted.requests
    assert "__typename" in str(typename_request["query"])
    assert "$object: UiV1alpha1ContentConfiguration_Input!" in str(mutation["query"])
    assert mutation["variables"] == {"object": content_configuration, "dryRun": dry_run}


async def test_reads_one_content_configuration_by_name() -> None:
    scripted = ScriptedGateway(
        [
            {
                "data": {
                    "ui_platform_mesh_io": {
                        "v1alpha1": {"ContentConfiguration": created("copilot-docs", "True")}
                    }
                }
            }
        ]
    )

    summary = await scripted.gateway().get_content_configuration(ACCESS, "copilot-docs")

    assert summary.ready
    assert scripted.requests[0]["variables"] == {"name": "copilot-docs"}


async def test_updates_a_content_configuration_by_name() -> None:
    scripted = ScriptedGateway(
        [
            TYPENAME,
            {
                "data": {
                    "ui_platform_mesh_io": {
                        "v1alpha1": {"updateContentConfiguration": created("copilot-docs")}
                    }
                }
            },
        ]
    )
    content_configuration = {"kind": "ContentConfiguration", "metadata": {"name": "copilot-docs"}}

    await scripted.gateway().update_content_configuration(
        ACCESS, content_configuration, dry_run=True
    )

    mutation = scripted.requests[1]
    assert "updateContentConfiguration(name: $name" in str(mutation["query"])
    assert mutation["variables"] == {
        "name": "copilot-docs",
        "object": content_configuration,
        "dryRun": True,
    }


async def test_finds_a_content_configuration_with_its_labels_content_and_generation() -> None:
    item = {
        "metadata": {
            "name": "copilot-docs",
            "labels": {"app.kubernetes.io/managed-by": "pm-copilot"},
            "generation": 2,
        },
        "spec": {"inlineConfiguration": {"content": "{}"}},
        "status": {"conditions": [{"type": "Ready", "status": "True", "observedGeneration": 1}]},
    }
    scripted = ScriptedGateway([listed(item)])

    found = await scripted.gateway().find_content_configuration(ACCESS, "copilot-docs")

    assert found is not None
    assert found.labels == {"app.kubernetes.io/managed-by": "pm-copilot"}
    assert found.content == "{}"
    assert found.generation == 2
    assert not found.ready


async def test_finds_nothing_for_an_unknown_name() -> None:
    scripted = ScriptedGateway([listed()])

    assert await scripted.gateway().find_content_configuration(ACCESS, "copilot-docs") is None


def test_lists_the_fields_of_the_copilots_own_nodes_for_the_model() -> None:
    node = NavigationNode(
        label="Reports", path_segment="reports", url=AnyHttpUrl("https://example.com/")
    )
    content = build_content_configuration(node)["spec"]["inlineConfiguration"]["content"]
    items = [
        ContentConfigurationSummary(
            "copilot-reports",
            [Condition("Ready", "True")],
            labels={"app.kubernetes.io/managed-by": "pm-copilot"},
            content=content,
        ),
        ContentConfigurationSummary("httpbin", [], content=content),
    ]

    text = format_content_configurations("root:orgs:sub:a1", items)

    assert text.splitlines()[2] == (
        '  created by the copilot, so it may update it: node {"label":"Reports",'
        '"path_segment":"reports","url":"https://example.com/","icon":null,"order":900,'
        '"loading_indicator":null}'
    )
    assert text.splitlines()[3] == "- httpbin: no conditions yet"


def test_lists_the_nodes_of_other_content_configurations_read_only_with_all_their_keys() -> None:
    nodes = [
        {
            "pathSegment": "httpbin",
            "label": "HTTPBin",
            "url": "https://httpbin.org",
            "entityType": "main.core_platform-mesh_io_account",
            "loadingIndicator": {"enabled": False},
        }
    ]
    result = json.dumps({"luigiConfigFragment": {"data": {"nodes": nodes}}})
    items = [
        ContentConfigurationSummary(
            "httpbin",
            [Condition("Ready", "True")],
            content="name: httpbin\n",
            configuration_result=result,
        )
    ]

    text = format_content_configurations("root:orgs:sub:a1", items)

    assert text.splitlines()[2] == (
        '  not created by the copilot, read-only: nodes [{"pathSegment":"httpbin",'
        '"label":"HTTPBin","url":"https://httpbin.org",'
        '"entityType":"main.core_platform-mesh_io_account","loadingIndicator":{"enabled":false}}]'
    )


def test_reads_the_nodes_from_the_inline_json_when_the_operator_has_no_result_yet() -> None:
    content = json.dumps({"luigiConfigFragment": {"data": {"nodes": [{"label": "Docs"}]}}})
    items = [ContentConfigurationSummary("docs", [], content=content)]

    text = format_content_configurations("root:orgs:sub:a1", items)

    assert (
        text.splitlines()[2] == '  not created by the copilot, read-only: nodes [{"label":"Docs"}]'
    )


def test_says_when_the_nodes_of_another_content_configuration_cannot_be_read() -> None:
    items = [ContentConfigurationSummary("yaml-only", [], content="luigiConfigFragment:\n")]

    text = format_content_configurations("root:orgs:sub:a1", items)

    assert text.splitlines()[2] == "  not created by the copilot; its nodes could not be read"


async def test_reads_the_operators_configuration_result() -> None:
    item = {
        "metadata": {"name": "httpbin", "labels": {}, "generation": 1},
        "spec": {"inlineConfiguration": {"content": "name: httpbin\n"}},
        "status": {"conditions": [], "configurationResult": '{"luigiConfigFragment":{}}'},
    }
    scripted = ScriptedGateway([listed(item)])

    found = await scripted.gateway().find_content_configuration(ACCESS, "httpbin")

    assert found is not None
    assert found.configuration_result == '{"luigiConfigFragment":{}}'
