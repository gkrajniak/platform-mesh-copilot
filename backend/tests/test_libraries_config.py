from pathlib import Path
from typing import cast

import httpx2
import pytest
from fastapi.testclient import TestClient
from langchain_anthropic.chat_models import convert_to_anthropic_tool
from langchain_core.retrievers import BaseRetriever

from pm_copilot.agent.graph import build_tools
from pm_copilot.config import Settings
from pm_copilot.documents.readme import ReadmeReader
from pm_copilot.github.client import GitHubClient
from pm_copilot.libraries.config import LibrariesFileError, load_libraries
from pm_copilot.libraries.models import Library
from pm_copilot.main import create_app

ACME_LIBRARIES = """
[[libraries]]
organization = "acme"
name = "shell"
kind = "app"

[[libraries]]
organization = "acme"
name = "widgets"
kind = "ui"
repository = "frontend"
directory = "libs/widgets"
documents = ["docs/usage.md"]
"""


def libraries_file(tmp_path: Path, content: str) -> Path:
    path = tmp_path / "libraries.toml"
    path.write_text(content)
    return path


def test_bundled_file_lists_the_covered_libraries() -> None:
    libraries = load_libraries()

    assert len(libraries) == 13
    assert {library.organization for library in libraries} == {
        "openmfp",
        "platform-mesh",
        "luigi-project",
    }


def test_a_libraries_file_derives_the_repository_and_its_url(tmp_path: Path) -> None:
    shell, widgets = load_libraries(libraries_file(tmp_path, ACME_LIBRARIES))

    assert shell.github_repository == "shell"
    assert str(shell.repository_url) == "https://github.com/acme/shell"
    assert widgets == Library.model_validate(
        {
            "organization": "acme",
            "name": "widgets",
            "kind": "ui",
            "repository_url": "https://github.com/acme/frontend/tree/HEAD/libs/widgets",
            "github_repository": "frontend",
            "directory": "libs/widgets",
            "documents": ["docs/usage.md"],
        }
    )


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("libraries = []", "is invalid"),
        (
            '[[libraries]]\norganization = "acme"\nname = "shell"\nkind = "app"\n' * 2,
            "library 'acme/shell' is listed twice",
        ),
        (
            '[[libraries]]\norganization = "acme"\nname = "shell"\nkind = "app"\nowner = "x"\n',
            "is invalid",
        ),
        ('[[libraries]]\norganization = "acme"\nname = "shell"\nkind = "game"\n', "is invalid"),
        ('[[libraries]]\norganization = "Acme Inc"\nname = "shell"\nkind = "app"\n', "is invalid"),
        ("[[libraries]\n", "is not valid TOML"),
    ],
)
def test_an_invalid_libraries_file_is_rejected_with_its_path(
    tmp_path: Path, content: str, message: str
) -> None:
    path = libraries_file(tmp_path, content)

    with pytest.raises(LibrariesFileError, match=message) as error:
        load_libraries(path)

    assert str(path) in str(error.value)


def test_a_missing_libraries_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(LibrariesFileError, match="Cannot read the libraries file"):
        load_libraries(tmp_path / "missing.toml")


def test_the_app_serves_the_libraries_of_the_configured_file(
    settings: Settings, tmp_path: Path
) -> None:
    configured = settings.model_copy(
        update={"libraries_file": libraries_file(tmp_path, ACME_LIBRARIES)}
    )

    response = TestClient(create_app(configured)).get("/libraries")

    assert [f"{item['organization']}/{item['name']}" for item in response.json()] == [
        "acme/shell",
        "acme/widgets",
    ]


def test_agent_tools_offer_only_the_configured_organizations(tmp_path: Path) -> None:
    globex = '[[libraries]]\norganization = "globex"\nname = "portal"\nkind = "app"\n'
    libraries = load_libraries(libraries_file(tmp_path, ACME_LIBRARIES + globex))
    readmes = ReadmeReader(GitHubClient(httpx2.AsyncClient()), libraries)

    tools = build_tools(cast(BaseRetriever, None), readmes, None)

    schemas = {
        tool.name: convert_to_anthropic_tool(tool)["input_schema"]["properties"]
        for tool in tools
        if tool.name in {"get_readme", "get_document", "list_documents"}
    }
    assert {name: schema["organization"]["enum"] for name, schema in schemas.items()} == {
        "get_readme": ["acme", "globex"],
        "get_document": ["acme", "globex"],
        "list_documents": ["acme", "globex"],
    }
