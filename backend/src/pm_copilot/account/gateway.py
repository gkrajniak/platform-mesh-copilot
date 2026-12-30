import json
import re
from dataclasses import dataclass, field
from typing import Any

import httpx2
from pydantic import SecretStr

from pm_copilot.account.content import (
    ACCOUNT_SCOPE,
    ORGANIZATION_SCOPE,
    NodeScope,
    is_copilot_managed,
    luigi_nodes_of,
    navigation_node_of,
)

KCP_PATH_PATTERN = re.compile(r"^root:orgs(:[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")
KCP_PATH_PLACEHOLDER = "{kcp_path}"
ORGANIZATIONS_PATH = "root:orgs"

CONDITION_FIELDS = "conditions { type status reason message observedGeneration }"
CONTENT_CONFIGURATION_FIELDS = (
    "metadata { name labels generation } "
    "spec { inlineConfiguration { content } } "
    f"status {{ {CONDITION_FIELDS} configurationResult }}"
)
VERSION_TYPENAME = "{ ui_platform_mesh_io { v1alpha1 { __typename } } }"
QUERY_TYPE_SUFFIX = "Query"
LIST_CONTENT_CONFIGURATIONS = f"""
query {{
  ui_platform_mesh_io {{
    v1alpha1 {{
      ContentConfigurations {{ items {{ {CONTENT_CONFIGURATION_FIELDS} }} }}
    }}
  }}
}}
"""
GET_CONTENT_CONFIGURATION = f"""
query ($name: String!) {{
  ui_platform_mesh_io {{
    v1alpha1 {{
      ContentConfiguration(name: $name) {{ {CONTENT_CONFIGURATION_FIELDS} }}
    }}
  }}
}}
"""


def create_content_configuration_mutation(input_type: str) -> str:
    return f"""
mutation ($object: {input_type}!, $dryRun: Boolean) {{
  ui_platform_mesh_io {{
    v1alpha1 {{
      createContentConfiguration(object: $object, dryRun: $dryRun) {{
        {CONTENT_CONFIGURATION_FIELDS}
      }}
    }}
  }}
}}
"""


def update_content_configuration_mutation(input_type: str) -> str:
    return f"""
mutation ($name: String!, $object: {input_type}!, $dryRun: Boolean) {{
  ui_platform_mesh_io {{
    v1alpha1 {{
      updateContentConfiguration(name: $name, object: $object, dryRun: $dryRun) {{
        {CONTENT_CONFIGURATION_FIELDS}
      }}
    }}
  }}
}}
"""


def input_type_name(version_typename: str, kind: str) -> str:
    if not version_typename.endswith(QUERY_TYPE_SUFFIX):
        raise GatewayQueryError([f"Unexpected GraphQL type name {version_typename}"])
    return f"{version_typename.removesuffix(QUERY_TYPE_SUFFIX)}{kind}_Input"


class InvalidKcpPathError(ValueError):
    def __init__(self, kcp_path: str) -> None:
        super().__init__(f"'{kcp_path}' is not the workspace path of an organization or account")
        self.kcp_path = kcp_path


class GatewayAccessDeniedError(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"The gateway refused the request with status {status_code}")
        self.status_code = status_code


class GatewayQueryError(Exception):
    def __init__(self, messages: list[str]) -> None:
        super().__init__("; ".join(messages) or "The gateway returned no data")
        self.messages = messages


@dataclass(frozen=True)
class AccountAccess:
    token: SecretStr
    kcp_path: str

    def __post_init__(self) -> None:
        if not KCP_PATH_PATTERN.fullmatch(self.kcp_path):
            raise InvalidKcpPathError(self.kcp_path)

    @property
    def is_organization(self) -> bool:
        return self.kcp_path.rsplit(":", 1)[0] == ORGANIZATIONS_PATH

    @property
    def organization_path(self) -> str:
        organization = self.kcp_path.removeprefix(f"{ORGANIZATIONS_PATH}:").split(":")[0]
        return f"{ORGANIZATIONS_PATH}:{organization}"

    @property
    def node_scope(self) -> NodeScope:
        return ORGANIZATION_SCOPE if self.is_organization else ACCOUNT_SCOPE


@dataclass(frozen=True)
class Condition:
    type: str
    status: str
    reason: str | None = None
    message: str | None = None
    observed_generation: int | None = None


@dataclass(frozen=True)
class ContentConfigurationSummary:
    name: str
    conditions: list[Condition]
    labels: dict[str, str] = field(default_factory=dict)
    content: str | None = None
    configuration_result: str | None = None
    generation: int | None = None

    def condition(self, condition_type: str) -> Condition | None:
        return next((c for c in self.conditions if c.type == condition_type), None)

    @property
    def ready(self) -> bool:
        ready = self.condition("Ready")
        if ready is None or ready.status != "True":
            return False
        return (
            self.generation is None
            or ready.observed_generation is None
            or ready.observed_generation >= self.generation
        )


class AccountGateway:
    def __init__(self, http: httpx2.AsyncClient, url_template: str) -> None:
        if KCP_PATH_PLACEHOLDER not in url_template:
            raise ValueError(f"The gateway URL must contain {KCP_PATH_PLACEHOLDER}")
        self._http = http
        self._url_template = url_template

    def url(self, kcp_path: str) -> str:
        return self._url_template.replace(KCP_PATH_PLACEHOLDER, kcp_path)

    async def list_content_configurations(
        self, access: AccountAccess
    ) -> list[ContentConfigurationSummary]:
        data = await self._query(access, LIST_CONTENT_CONFIGURATIONS)
        items = data["ui_platform_mesh_io"]["v1alpha1"]["ContentConfigurations"]["items"]
        return [content_configuration_summary(item) for item in items]

    async def create_content_configuration(
        self, access: AccountAccess, content_configuration: dict[str, Any], *, dry_run: bool
    ) -> ContentConfigurationSummary:
        input_type = await self._input_type(access, content_configuration)
        data = await self._query(
            access,
            create_content_configuration_mutation(input_type),
            {"object": content_configuration, "dryRun": dry_run},
        )
        created = data["ui_platform_mesh_io"]["v1alpha1"]["createContentConfiguration"]
        return content_configuration_summary(created)

    async def update_content_configuration(
        self, access: AccountAccess, content_configuration: dict[str, Any], *, dry_run: bool
    ) -> ContentConfigurationSummary:
        input_type = await self._input_type(access, content_configuration)
        data = await self._query(
            access,
            update_content_configuration_mutation(input_type),
            {
                "name": content_configuration["metadata"]["name"],
                "object": content_configuration,
                "dryRun": dry_run,
            },
        )
        updated = data["ui_platform_mesh_io"]["v1alpha1"]["updateContentConfiguration"]
        return content_configuration_summary(updated)

    async def find_content_configuration(
        self, access: AccountAccess, name: str
    ) -> ContentConfigurationSummary | None:
        items = await self.list_content_configurations(access)
        return next((item for item in items if item.name == name), None)

    async def _input_type(
        self, access: AccountAccess, content_configuration: dict[str, Any]
    ) -> str:
        typename = await self._query(access, VERSION_TYPENAME)
        return input_type_name(
            typename["ui_platform_mesh_io"]["v1alpha1"]["__typename"],
            content_configuration["kind"],
        )

    async def get_content_configuration(
        self, access: AccountAccess, name: str
    ) -> ContentConfigurationSummary:
        data = await self._query(access, GET_CONTENT_CONFIGURATION, {"name": name})
        item = data["ui_platform_mesh_io"]["v1alpha1"]["ContentConfiguration"]
        return content_configuration_summary(item)

    async def _query(
        self, access: AccountAccess, query: str, variables: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        response = await self._http.post(
            self.url(access.kcp_path),
            json={"query": query, "variables": variables or {}},
            headers={"Authorization": f"Bearer {access.token.get_secret_value()}"},
        )
        if response.status_code in (httpx2.codes.UNAUTHORIZED, httpx2.codes.FORBIDDEN):
            raise GatewayAccessDeniedError(response.status_code)
        response.raise_for_status()
        body = response.json()
        errors = [str(error.get("message", error)) for error in body.get("errors") or []]
        if errors or not body.get("data"):
            raise GatewayQueryError(errors)
        return dict(body["data"])


def content_configuration_summary(item: dict[str, Any]) -> ContentConfigurationSummary:
    status = item.get("status") or {}
    conditions = status.get("conditions") or []
    inline = ((item.get("spec") or {}).get("inlineConfiguration")) or {}
    return ContentConfigurationSummary(
        name=item["metadata"]["name"],
        labels=dict(item["metadata"].get("labels") or {}),
        generation=item["metadata"].get("generation"),
        content=inline.get("content"),
        configuration_result=status.get("configurationResult"),
        conditions=[
            Condition(
                type=condition["type"],
                status=condition["status"],
                reason=condition.get("reason"),
                message=condition.get("message"),
                observed_generation=condition.get("observedGeneration"),
            )
            for condition in conditions
        ],
    )


def format_content_configurations(kcp_path: str, items: list[ContentConfigurationSummary]) -> str:
    if not items:
        return f"The workspace {kcp_path} has no ContentConfigurations of its own."
    lines = [f"ContentConfigurations in the workspace {kcp_path}:"]
    for item in items:
        conditions = ", ".join(
            f"{condition.type}={condition.status}"
            + (f" ({condition.reason})" if condition.reason else "")
            for condition in item.conditions
        )
        lines.append(f"- {item.name}: {conditions or 'no conditions yet'}")
        if is_copilot_managed(item.labels):
            if node := navigation_node_of(item.content):
                lines.append(
                    f"  created by the copilot, so it may update it: node {node.model_dump_json()}"
                )
            continue
        if not (item.configuration_result or item.content):
            continue
        nodes = luigi_nodes_of(item.configuration_result) or luigi_nodes_of(item.content)
        if nodes is None:
            lines.append("  not created by the copilot; its nodes could not be read")
        else:
            nodes_json = json.dumps(nodes, separators=(",", ":"))
            lines.append(f"  not created by the copilot, read-only: nodes {nodes_json}")
    return "\n".join(lines)
