"""MCP server exposing a running Nuke session (via nuke_mcp_bridge) as tools.

Tool modules live in nuke_mcp/tools/; each defines ``register(mcp, nuke)`` where
``nuke`` is a ``Bridge`` whose ``call(cmd, **params)`` runs a bridge command and
turns failures into MCP tool errors. To add a capability:

  1. write a bridge command (Nuke side, ``@command``), then either
  2a. call it straight away with the generic ``call`` tool, or
  2b. add a typed wrapper tool in a tools/ module (needs an MCP server restart).
"""

import importlib
import pkgutil

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import tools as tools_pkg
from .client import NukeClient, NukeConnectionError, NukeError

INSTRUCTIONS = """\
Controls a running Foundry Nuke session through the nuke_mcp_bridge plugin.
Changes are live in the user's open Nuke and each tool call that edits the
script is ONE undo step (the user can Ctrl+Z it). Nothing is saved to disk
unless save_script is called: don't save unless asked.
Node names are full dotted paths inside groups (Group1.Blur1); "root" is the Root node.
Colour knob values are in the script's working space (usually scene-linear);
use convert_color to turn on-screen/hex colours into working-space values.
For anything without a dedicated tool use exec_python, or `call` for a bridge
command listed by list_commands."""

mcp = MCPServer("nuke", instructions=INSTRUCTIONS, version="0.1.0")


class Bridge:
    def __init__(self, client):
        self.client = client

    def call(self, cmd, **params):
        params = {k: v for k, v in params.items() if v is not None}
        try:
            result = self.client.call(cmd, **params)
            # Always hand MCP a single JSON object: mcp v2 splits a returned list
            # into one content block per item.
            return result if isinstance(result, dict) else {"result": result}
        except NukeConnectionError as e:
            raise ToolError(str(e)) from None
        except NukeError as e:
            tb = e.traceback.strip().splitlines()
            tail = "\n".join(tb[-6:]) if tb else ""
            raise ToolError(f"{e}\n{tail}".strip()) from None


bridge = Bridge(NukeClient())

for _info in pkgutil.iter_modules(tools_pkg.__path__):
    importlib.import_module(f"{tools_pkg.__name__}.{_info.name}").register(mcp, bridge)


def main():
    mcp.run()


if __name__ == "__main__":
    main()
