"""Script-level commands: info, save, frame, render, viewer."""

import nuke

from ..registry import command
from ..serialize import node_path
from .graph import resolve_node

_ROOT_COLOR_KNOBS = ("colorManagement", "OCIO_config", "customOCIOConfigPath", "workingSpaceLUT",
                     "monitorLut", "monitorOutLUT", "floatLut", "int8Lut", "int16Lut", "logLut")


@command()
def script_info():
    """Current script: path, modified flag, fps, format, frame range, current
    frame, colour management, node counts by class, viewer processes."""
    r = nuke.root()
    fmt = r.format()
    counts = {}
    for n in nuke.allNodes(recurseGroups=True):
        counts[n.Class()] = counts.get(n.Class(), 0) + 1
    colour = {k: r[k].value() for k in _ROOT_COLOR_KNOBS if k in r.knobs()}
    viewers = {}
    for v in nuke.allNodes("Viewer"):
        if "viewerProcess" in v.knobs():
            viewers[v.name()] = v["viewerProcess"].value()
    return {
        "path": r.name(),
        "modified": bool(r.modified()),
        "fps": r.fps(),
        "format": {"name": fmt.name(), "width": fmt.width(), "height": fmt.height(),
                   "pixel_aspect": fmt.pixelAspect()},
        "first_frame": r.firstFrame(),
        "last_frame": r.lastFrame(),
        "frame": nuke.frame(),
        "colour": colour,
        "viewers": viewers,
        "node_counts": dict(sorted(counts.items())),
    }


@command()
def save_script(path=None):
    """Save the script (Ctrl+S), or Save As when a path is given."""
    if path:
        nuke.scriptSaveAs(path, overwrite=1)
    else:
        nuke.scriptSave()
    return {"path": nuke.root().name()}


@command()
def set_frame(frame):
    """Move the timeline to a frame."""
    nuke.frame(int(frame))
    return {"frame": nuke.frame()}


@command()
def render(write, first=None, last=None, step=1):
    """Execute a Write (or other executable) node for a frame range (default:
    the node's / script's range). Blocks Nuke while it runs: for long renders
    prefer a headless `nuke -x` render."""
    n = resolve_node(write)
    if first is None or last is None:
        if "use_limit" in n.knobs() and n["use_limit"].value():
            first, last = int(n["first"].value()), int(n["last"].value())
        else:
            first, last = nuke.root().firstFrame(), nuke.root().lastFrame()
    nuke.execute(n, int(first), int(last), int(step))
    out = {"node": node_path(n), "first": int(first), "last": int(last)}
    if "file" in n.knobs():
        out["file"] = n["file"].value()
    return out


@command()
def view_node(name, viewer_input=0):
    """Connect a node to the active Viewer (like pressing 1-9 in the DAG). GUI only."""
    if not nuke.GUI:
        raise RuntimeError("view_node needs the Nuke GUI")
    n = resolve_node(name)
    nuke.connectViewer(int(viewer_input), n)
    return {"viewing": node_path(n), "input": int(viewer_input)}
