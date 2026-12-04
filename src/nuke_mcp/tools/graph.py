"""Node-graph tools."""

from typing import Any, Literal


def register(mcp, nuke):
    @mcp.tool()
    def list_nodes(
        group: str = "root",
        node_class: str | None = None,
        recursive: bool = False,
        selected_only: bool = False,
        name_contains: str | None = None,
    ) -> dict:
        """List nodes with class, inputs, position and label. Filter by exact
        class (e.g. "Constant", "Read", "Write"), name substring or selection;
        `recursive` descends into Groups."""
        return nuke.call("list_nodes", group=group, node_class=node_class, recursive=recursive,
                         selected_only=selected_only, name_contains=name_contains)

    @mcp.tool()
    def get_node(name: str, knobs: Literal["non_default", "all", "none"] | list[str] = "non_default") -> dict:
        """Inspect one node: class, inputs, dependents, and knob values
        ("non_default" knobs by default, "all", "none", or a list of knob names)."""
        return nuke.call("get_node", name=name, knobs=knobs)

    @mcp.tool()
    def knob_info(name: str, knob: str) -> dict:
        """Details for one knob: class, value, label, tooltip, script form and,
        for dropdowns, the allowed values."""
        return nuke.call("knob_info", name=name, knob=knob)

    @mcp.tool()
    def set_knobs(changes: dict[str, dict[str, Any]]) -> dict:
        """Set knobs on one or more nodes as ONE undo step.
        changes = {"Constant1": {"color": [0.8, 0.1, 0.02]}, "Blur1": {"size": 4}}
        Value forms: number/string/bool; list = per channel (fewer values than
        channels sets only the leading ones, e.g. RGB of an RGBA colour, alpha kept);
        {"expression": "...", "channel": i}; {"script": "<.nk syntax>"};
        {"keys": {"1": v, "10": v}} for keyframes. Move nodes with "xpos"/"ypos".
        Returns the new values."""
        return nuke.call("set_knobs", changes=changes)

    @mcp.tool()
    def create_node(
        node_class: str,
        name: str | None = None,
        knobs: dict[str, Any] | None = None,
        inputs: list[str | None] | None = None,
        group: str = "root",
        position: list[int] | None = None,
    ) -> dict:
        """Create a node (one undo step) without disturbing the selection.
        inputs = source node names by input index (null = unconnected);
        knobs use the same value forms as set_knobs; position = [x, y], else
        placed automatically."""
        return nuke.call("create_node", node_class=node_class, name=name, knobs=knobs,
                         inputs=inputs, group=group, position=position)

    @mcp.tool()
    def delete_nodes(names: list[str]) -> dict:
        """Delete nodes (one undo step)."""
        return nuke.call("delete_nodes", names=names)

    @mcp.tool()
    def set_inputs(node: str, inputs: dict[str, str | None]) -> dict:
        """Connect a node's inputs: {"0": "Read1", "1": null} (index -> source,
        null disconnects). One undo step."""
        return nuke.call("set_inputs", node=node, inputs=inputs)

    @mcp.tool()
    def rename_node(name: str, new_name: str) -> dict:
        """Rename a node; returns the name it actually got (Nuke de-duplicates)."""
        return nuke.call("rename_node", name=name, new_name=new_name)

    @mcp.tool()
    def select_nodes(names: list[str], add: bool = False) -> dict:
        """Select nodes in the DAG (replaces the selection unless add=True)."""
        return nuke.call("select_nodes", names=names, add=add)
