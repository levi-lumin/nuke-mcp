"""Script, render, viewer and colour tools."""

from typing import Any


def register(mcp, nuke):
    @mcp.tool()
    def script_info() -> dict:
        """Open script: path, modified, fps, format, frame range, current frame,
        colour management (OCIO config, working space, viewer process), node counts."""
        return nuke.call("script_info")

    @mcp.tool()
    def save_script(path: str | None = None) -> dict:
        """Save the script (or Save As to `path`). Only when the user asks."""
        return nuke.call("save_script", path=path)

    @mcp.tool()
    def set_frame(frame: int) -> dict:
        """Move the timeline to a frame."""
        return nuke.call("set_frame", frame=frame)

    @mcp.tool()
    def view_node(name: str, viewer_input: int = 0) -> dict:
        """Show a node in the Viewer (GUI only)."""
        return nuke.call("view_node", name=name, viewer_input=viewer_input)

    @mcp.tool()
    def render(write: str, first: int | None = None, last: int | None = None, step: int = 1) -> dict:
        """Render a Write node in the open Nuke. Freezes the GUI until done:
        for long renders run `Nuke -x` headless instead."""
        return nuke.call("render", write=write, first=first, last=last, step=step)

    @mcp.tool()
    def sample_pixel(name: str, x: float | None = None, y: float | None = None,
                     frame: int | None = None, channels: list[str] | None = None) -> dict:
        """Read pixel values (working space) from a node's output; default
        centre pixel, current frame, rgba."""
        return nuke.call("sample_pixel", name=name, x=x, y=y, frame=frame, channels=channels)

    @mcp.tool()
    def convert_color(color: str | list[float], source: str = "display", target: str = "scene_linear",
                      display: str | None = None, view: str | None = None) -> dict:
        """Convert an RGB colour with the script's own OCIO config, computed by Nuke.
        color: "#rrggbb" or [r, g, b]. source "display" (default) means "as it looks
        on screen through the Viewer's view transform" so the result, put in a
        Constant, displays as that hex. Otherwise give an OCIO colourspace/role
        (e.g. "sRGB - Texture" for a plain sRGB-encoded value). target defaults to
        the working space ("scene_linear")."""
        return nuke.call("convert_color", color=color, source=source, target=target,
                         display=display, view=view)
