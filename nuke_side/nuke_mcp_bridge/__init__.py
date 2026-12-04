"""nuke_mcp_bridge: lets an MCP server drive a running Nuke session.

    import nuke_mcp_bridge
    nuke_mcp_bridge.start()          # GUI: listen on 127.0.0.1:$NUKE_MCP_PORT (49512)
    nuke_mcp_bridge.stop()
    nuke_mcp_bridge.serve_forever()  # headless `nuke -t`: block and serve

Add commands with ``@nuke_mcp_bridge.command`` in a .py file under
``~/.nuke/nuke_mcp_commands/`` and call the ``reload_commands`` command.
"""

from .registry import command, load_commands  # noqa: F401
from .server import (  # noqa: F401
    PROTOCOL_VERSION,
    is_running,
    serve_forever,
    start,
    status,
    stop,
)

__version__ = "0.1.0"
