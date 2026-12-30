import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Any

from pydantic import AnyHttpUrl, BaseModel, Field, StringConstraints

ACCOUNT_ENTITY = "core_platform-mesh_io_account"
ACCOUNT_ENTITY_TYPE = f"main.{ACCOUNT_ENTITY}"
ORGANIZATION_ENTITY = "main"
ENTITY_LABEL = "ui.platform-mesh.io/entity"
MANAGED_BY_LABEL = "app.kubernetes.io/managed-by"
MANAGED_BY = "pm-copilot"
NAME_PREFIX = "copilot-"
CONTENT_CONFIGURATION_API_VERSION = "ui.platform-mesh.io/v1alpha1"
CONTENT_CONFIGURATION_KIND = "ContentConfiguration"
DEFAULT_ORDER = 900


@dataclass(frozen=True)
class NodeScope:
    entity_label: str
    entity_type: str


ORGANIZATION_SCOPE = NodeScope(ORGANIZATION_ENTITY, ORGANIZATION_ENTITY)
ACCOUNT_SCOPE = NodeScope(ACCOUNT_ENTITY, ACCOUNT_ENTITY_TYPE)


type PathSegment = Annotated[
    str,
    StringConstraints(min_length=1, max_length=50, pattern=r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$"),
]
type Icon = Annotated[str, StringConstraints(max_length=50, pattern=r"^[a-z0-9-]+$")]


class NavigationNode(BaseModel):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)] = (
        Field(description="Text of the node in the side navigation")
    )
    path_segment: PathSegment = Field(
        description="URL path segment of the node: lowercase letters, digits and dashes"
    )
    url: AnyHttpUrl = Field(description="http or https URL the node shows in the portal")
    icon: Icon | None = Field(
        default=None, description="SAP icon name without the 'sap-icon://' prefix, e.g. 'document'"
    )
    order: int = Field(
        default=DEFAULT_ORDER, ge=0, le=10_000, description="Position; lower comes first"
    )
    loading_indicator: bool | None = Field(
        default=None,
        description=(
            "Whether Luigi shows its loading indicator over the page. Luigi hides it only when "
            "the page uses Luigi Client, so a page without it (most external sites) stays "
            "covered by the spinner unless this is false. Leave it out to keep Luigi's default "
            "(shown); set it only when the user asks or agrees."
        ),
    )


def content_configuration_name(node: NavigationNode) -> str:
    return f"{NAME_PREFIX}{node.path_segment}"


def luigi_node(node: NavigationNode, scope: NodeScope) -> dict[str, Any]:
    luigi: dict[str, Any] = {
        "pathSegment": node.path_segment,
        "label": node.label,
        "order": node.order,
        "entityType": scope.entity_type,
        "url": str(node.url),
    }
    if node.icon:
        luigi["icon"] = node.icon
    if node.loading_indicator is not None:
        luigi["loadingIndicator"] = {"enabled": node.loading_indicator}
    return luigi


def build_content_configuration(
    node: NavigationNode, scope: NodeScope = ACCOUNT_SCOPE
) -> dict[str, Any]:
    content = {
        "name": node.path_segment,
        "luigiConfigFragment": {"data": {"nodes": [luigi_node(node, scope)]}},
    }
    return {
        "apiVersion": CONTENT_CONFIGURATION_API_VERSION,
        "kind": CONTENT_CONFIGURATION_KIND,
        "metadata": {
            "name": content_configuration_name(node),
            "labels": {ENTITY_LABEL: scope.entity_label, MANAGED_BY_LABEL: MANAGED_BY},
        },
        "spec": {
            "inlineConfiguration": {
                "contentType": "json",
                "content": json.dumps(content, indent=2),
            }
        },
    }


def is_copilot_managed(labels: Mapping[str, str]) -> bool:
    return labels.get(MANAGED_BY_LABEL) == MANAGED_BY


def luigi_nodes_of(configuration: str | None) -> list[Any] | None:
    if not configuration:
        return None
    try:
        nodes = json.loads(configuration)["luigiConfigFragment"]["data"]["nodes"]
    except ValueError, KeyError, TypeError:
        return None
    return nodes if isinstance(nodes, list) else None


def navigation_node_of(content: str | None) -> NavigationNode | None:
    if not content:
        return None
    try:
        nodes = json.loads(content)["luigiConfigFragment"]["data"]["nodes"]
        luigi = nodes[0]
        return NavigationNode.model_validate(
            {
                "label": luigi["label"],
                "path_segment": luigi["pathSegment"],
                "url": luigi["url"],
                "icon": luigi.get("icon"),
                "order": luigi.get("order", DEFAULT_ORDER),
                "loading_indicator": (luigi.get("loadingIndicator") or {}).get("enabled"),
            }
        )
    except ValueError, KeyError, IndexError, TypeError:
        return None
