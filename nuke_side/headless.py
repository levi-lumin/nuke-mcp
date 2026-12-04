"""Serve the bridge from a headless Nuke:

    Nuke -t /path/to/nuke-mcp/nuke_side/headless.py [script.nk] [--port N]

Blocks until the `shutdown` command (or Ctrl+C). Useful for batch work on a
script without a GUI, and for the test suite.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import nuke  # noqa: E402
import nuke_mcp_bridge  # noqa: E402

args = sys.argv[1:]
port = None
if "--port" in args:
    i = args.index("--port")
    port = int(args[i + 1])
    del args[i:i + 2]
if args:
    nuke.scriptOpen(args[0])

nuke_mcp_bridge.serve_forever(port)
