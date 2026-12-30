from pm_copilot.config import get_settings
from pm_copilot.libraries.config import load_libraries
from pm_copilot.mcp_server.server import connect_resources, create_server

if __name__ == "__main__":
    settings = get_settings()
    libraries = load_libraries(settings.libraries_file)
    create_server(lambda: connect_resources(settings, libraries), libraries).run(transport="stdio")
