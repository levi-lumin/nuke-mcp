# Run by Nuke (GUI only) because this folder is on the plugin path, via one line in
# ~/.nuke/init.py:  nuke.pluginAddPath('/path/to/nuke-mcp/nuke_side')
#
# Adds an "MCP" menu to the main menu bar and starts the bridge automatically
# unless NUKE_MCP_AUTOSTART=0. If several Nukes are open, only the first one
# gets the port; the others log a message and stay idle (use the menu to start).
import os

import nuke
import nuke_mcp_bridge


def _start():
    if nuke_mcp_bridge.start():
        nuke.message("nuke-mcp listening on port %d" % nuke_mcp_bridge.status()["port"])
    else:
        nuke.message("nuke-mcp could not start: port in use? See the terminal/Script Editor.")


def _stop():
    nuke_mcp_bridge.stop()


def _status():
    s = nuke_mcp_bridge.status()
    nuke.message("nuke-mcp: %s on port %d, %d commands"
                 % ("running" if s["running"] else "stopped", s["port"], s["commands"]))


def _reload():
    n = nuke_mcp_bridge.load_commands(reload=True)
    nuke.message("nuke-mcp: reloaded %d commands" % n)


_m = nuke.menu("Nuke").addMenu("MCP")
_m.addCommand("Start Server", _start)
_m.addCommand("Stop Server", _stop)
_m.addCommand("Status", _status)
_m.addCommand("Reload Commands", _reload)

if os.environ.get("NUKE_MCP_AUTOSTART", "1") != "0":
    nuke_mcp_bridge.start()
