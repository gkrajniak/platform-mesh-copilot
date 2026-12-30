import json

import pytest
from pydantic import AnyHttpUrl, ValidationError

from pm_copilot.account.content import (
    ORGANIZATION_SCOPE,
    NavigationNode,
    build_content_configuration,
    is_copilot_managed,
    navigation_node_of,
)

DOCS = NavigationNode(
    label="Docs", path_segment="docs", url=AnyHttpUrl("https://example.com/docs"), icon="document"
)


def test_builds_a_content_configuration_for_account_pages() -> None:
    content_configuration = build_content_configuration(DOCS)

    assert content_configuration["apiVersion"] == "ui.platform-mesh.io/v1alpha1"
    assert content_configuration["kind"] == "ContentConfiguration"
    assert content_configuration["metadata"] == {
        "name": "copilot-docs",
        "labels": {
            "ui.platform-mesh.io/entity": "core_platform-mesh_io_account",
            "app.kubernetes.io/managed-by": "pm-copilot",
        },
    }
    inline = content_configuration["spec"]["inlineConfiguration"]
    assert inline["contentType"] == "json"
    assert json.loads(inline["content"]) == {
        "name": "docs",
        "luigiConfigFragment": {
            "data": {
                "nodes": [
                    {
                        "pathSegment": "docs",
                        "label": "Docs",
                        "order": 900,
                        "entityType": "main.core_platform-mesh_io_account",
                        "url": "https://example.com/docs",
                        "icon": "document",
                    }
                ]
            }
        },
    }


def test_leaves_out_the_icon_when_none_is_given() -> None:
    node = NavigationNode(label="Docs", path_segment="docs", url=AnyHttpUrl("https://example.com/"))

    content = json.loads(
        build_content_configuration(node)["spec"]["inlineConfiguration"]["content"]
    )

    assert "icon" not in content["luigiConfigFragment"]["data"]["nodes"][0]


@pytest.mark.parametrize(
    "changes",
    [
        {"url": "javascript:alert(1)"},
        {"url": "file:///etc/passwd"},
        {"path_segment": "Docs"},
        {"path_segment": "docs/../admin"},
        {"path_segment": "-docs"},
        {"label": "  "},
        {"icon": "sap-icon://document"},
        {"order": -1},
    ],
)
def test_rejects_nodes_the_portal_should_not_get(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        NavigationNode.model_validate({**DOCS.model_dump(), **changes})


def test_reads_the_node_back_from_its_content() -> None:
    content = build_content_configuration(DOCS)["spec"]["inlineConfiguration"]["content"]

    assert navigation_node_of(content) == DOCS


@pytest.mark.parametrize(
    "content", [None, "", "not json", "{}", '{"luigiConfigFragment": {"data": {"nodes": []}}}']
)
def test_reads_no_node_from_other_content(content: str | None) -> None:
    assert navigation_node_of(content) is None


def test_knows_its_own_content_configurations_by_the_label() -> None:
    assert is_copilot_managed({"app.kubernetes.io/managed-by": "pm-copilot"})
    assert not is_copilot_managed({"app.kubernetes.io/managed-by": "someone"})
    assert not is_copilot_managed({})


@pytest.mark.parametrize("enabled", [True, False])
def test_sets_the_loading_indicator_only_when_asked(enabled: bool) -> None:
    node = DOCS.model_copy(update={"loading_indicator": enabled})

    content = json.loads(
        build_content_configuration(node)["spec"]["inlineConfiguration"]["content"]
    )

    assert content["luigiConfigFragment"]["data"]["nodes"][0]["loadingIndicator"] == {
        "enabled": enabled
    }
    assert navigation_node_of(json.dumps(content)) == node


def test_leaves_out_the_loading_indicator_by_default() -> None:
    content = json.loads(
        build_content_configuration(DOCS)["spec"]["inlineConfiguration"]["content"]
    )

    assert "loadingIndicator" not in content["luigiConfigFragment"]["data"]["nodes"][0]


def test_builds_a_content_configuration_for_organization_pages() -> None:
    content_configuration = build_content_configuration(DOCS, ORGANIZATION_SCOPE)

    assert content_configuration["metadata"]["labels"]["ui.platform-mesh.io/entity"] == "main"
    content = json.loads(content_configuration["spec"]["inlineConfiguration"]["content"])
    assert content["luigiConfigFragment"]["data"]["nodes"][0]["entityType"] == "main"
