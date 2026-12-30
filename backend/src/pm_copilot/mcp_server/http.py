from collections.abc import Iterable

from starlette.applications import Starlette

from pm_copilot.libraries.models import Library
from pm_copilot.mcp_server.server import ResourcesFactory, create_server

MCP_PATH = "/mcp"


def create_http_app(resources: ResourcesFactory, libraries: Iterable[Library]) -> Starlette:
    return create_server(resources, libraries).streamable_http_app(
        streamable_http_path=MCP_PATH, stateless_http=True
    )
