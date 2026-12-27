import json
from typing import Annotated, Any

from pydantic import AnyHttpUrl, BaseModel, Field, StringConstraints

ACCOUNT_ENTITY = "core_platform-mesh_io_account"
ACCOUNT_ENTITY_TYPE = f"main.{ACCOUNT_ENTITY}"
ENTITY_LABEL = "ui.platform-mesh.io/entity"
MANAGED_BY_LABEL = "app.kubernetes.io/managed-by"
MANAGED_BY = "pm-copilot"
NAME_PREFIX = "copilot-"
CONTENT_CONFIGURATION_API_VERSION = "ui.platform-mesh.io/v1alpha1"
CONTENT_CONFIGURATION_KIND = "ContentConfiguration"

type PathSegment = Annotated[
    str,
    StringConstraints(min_length=1, max_length=50, pattern=r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$"),
]
type Icon = Annotated[str, StringConstraints(max_length=50, pattern=r"^[a-z0-9-]+$")]


class NavigationNode(BaseModel):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)] = (
        Field(description="Text of the node in the account's side navigation")
    )
    path_segment: PathSegment = Field(
        description="URL path segment of the node: lowercase letters, digits and dashes"
    )
    url: AnyHttpUrl = Field(description="http or https URL the node shows in the portal")
    icon: Icon | None = Field(
        default=None, description="SAP icon name without the 'sap-icon://' prefix, e.g. 'document'"
    )
    order: int = Field(default=900, ge=0, le=10_000, description="Position; lower comes first")


def content_configuration_name(node: NavigationNode) -> str:
    return f"{NAME_PREFIX}{node.path_segment}"


def luigi_node(node: NavigationNode) -> dict[str, Any]:
    luigi: dict[str, Any] = {
        "pathSegment": node.path_segment,
        "label": node.label,
        "order": node.order,
        "entityType": ACCOUNT_ENTITY_TYPE,
        "url": str(node.url),
    }
    if node.icon:
        luigi["icon"] = node.icon
    return luigi


def build_content_configuration(node: NavigationNode) -> dict[str, Any]:
    content = {
        "name": node.path_segment,
        "luigiConfigFragment": {"data": {"nodes": [luigi_node(node)]}},
    }
    return {
        "apiVersion": CONTENT_CONFIGURATION_API_VERSION,
        "kind": CONTENT_CONFIGURATION_KIND,
        "metadata": {
            "name": content_configuration_name(node),
            "labels": {ENTITY_LABEL: ACCOUNT_ENTITY, MANAGED_BY_LABEL: MANAGED_BY},
        },
        "spec": {
            "inlineConfiguration": {
                "contentType": "json",
                "content": json.dumps(content, indent=2),
            }
        },
    }
