"""Core tools: handshake, generic command access, Python, batching."""

from typing import Any


def register(mcp, nuke):
    @mcp.tool()
    def ping() -> dict:
        """Check Nuke is reachable: version, GUI/headless, open script, modified flag."""
        return nuke.call("ping")

    @mcp.tool()
    def list_commands() -> dict:
        """List every command the Nuke-side bridge offers (incl. user extension
        commands from ~/.nuke/nuke_mcp_commands/), with signatures and docs.
        Any of them can be run with `call`."""
        return nuke.call("list_commands")

    @mcp.tool()
    def call(command: str, params: dict[str, Any] | None = None) -> dict:
        """Run any bridge command by name with keyword params. Use for commands
        that have no dedicated tool (see list_commands)."""
        return nuke.call(command, **(params or {}))

    @mcp.tool()
    def reload_commands() -> dict:
        """Re-import the Nuke-side command modules after editing/adding them
        (no Nuke restart). Returns the count and any load errors."""
        return nuke.call("reload_commands")

    @mcp.tool()
    def exec_python(code: str, reset_namespace: bool = False) -> dict:
        """Run Python inside the live Nuke session as ONE undo step. `nuke` and
        `nukescripts` are imported; the namespace persists between calls. The
        value of a trailing expression (or a `result` variable) is returned,
        along with captured stdout/stderr. Prefer the dedicated tools when one fits."""
        return nuke.call("exec_python", code=code, reset_namespace=reset_namespace)

    @mcp.tool()
    def batch(calls: list[dict[str, Any]], stop_on_error: bool = True) -> dict:
        """Run several bridge commands in one go as ONE undo step, e.g.
        [{"cmd": "create_node", "params": {...}}, {"cmd": "set_inputs", "params": {...}}].
        If one fails (stop_on_error) the whole batch is rolled back."""
        return nuke.call("batch", calls=calls, stop_on_error=stop_on_error)
