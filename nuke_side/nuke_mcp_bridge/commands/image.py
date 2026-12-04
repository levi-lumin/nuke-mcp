"""Image commands: pixel sampling and OCIO colour conversion using Nuke's own
colour pipeline (so results match what the Viewer shows)."""

import contextlib
import time
import uuid

import nuke

from ..registry import command
from ..serialize import node_path
from .graph import resolve_node


@contextlib.contextmanager
def no_undo():
    """Make temporary nodes without leaving entries in the undo history."""
    was_disabled = nuke.Undo.disabled()
    nuke.Undo.disable()
    try:
        yield
    finally:
        if not was_disabled:
            nuke.Undo.enable()


@contextlib.contextmanager
def temp_nodes():
    """Collect nodes created inside the block and delete them afterwards."""
    made = []
    with no_undo():
        try:
            yield made
        finally:
            for n in made:
                try:
                    nuke.delete(n)
                except Exception:
                    pass


def sample(node, x=None, y=None, frame=None, channels=("rgba.red", "rgba.green", "rgba.blue", "rgba.alpha")):
    """Sample a node at pixel (x, y) (default: centre of its format)."""
    if x is None or y is None:
        x, y = node.width() / 2.0, node.height() / 2.0
    f = nuke.frame() if frame is None else int(frame)
    # In the GUI a sample taken right after an edit (from a previous request) can
    # come back all zeros while the Viewer is still re-rendering. Retry briefly;
    # a genuinely black pixel only costs ~0.6 s.
    for _ in range(4):
        vals = [node.sample(c, float(x), float(y), 1, 1, f) for c in channels]
        if any(vals) or not nuke.GUI:
            break
        time.sleep(0.2)
    return vals


@command()
def sample_pixel(name, x=None, y=None, frame=None, channels=None):
    """Read pixel values from a node's output at (x, y), default centre.
    channels default rgba. Values are in the working space (scene linear)."""
    n = resolve_node(name)
    chans = channels or ["rgba.red", "rgba.green", "rgba.blue", "rgba.alpha"]
    vals = sample(n, x, y, frame, chans)
    return {"node": node_path(n), "x": x, "y": y, "values": dict(zip(chans, vals))}


def _parse_color(value):
    if isinstance(value, str):
        h = value.strip().lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) != 6:
            raise ValueError("hex colour must be #rgb or #rrggbb, got %r" % value)
        return [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    vals = [float(v) for v in value]
    if len(vals) != 3:
        raise ValueError("colour must have 3 values (RGB)")
    return vals


def _default_display_view():
    """Display and view of the active Viewer (else the root monitor LUT),
    parsed from Nuke's 'View (Display)' string."""
    s = None
    for v in nuke.allNodes("Viewer"):
        if "viewerProcess" in v.knobs():
            s = v["viewerProcess"].value()
            break
    if not s and "monitorLut" in nuke.root().knobs():
        s = nuke.root()["monitorLut"].value()
    if s and " (" in s:
        view, display = s.rsplit(" (", 1)
        return display.rstrip(")"), view
    # Not an OCIO "View (Display)" string (e.g. Nuke-default colour management):
    # use the OCIO config's default display and view.
    with temp_nodes() as made:
        o = nuke.nodes.OCIODisplay()
        made.append(o)
        return o["display"].value(), o["view"].value()


@command()
def convert_color(color, source="display", target="scene_linear", display=None, view=None):
    """Convert one RGB colour with the script's OCIO config, via Nuke itself.

    color  -- "#rrggbb" hex (read as 0-255 / 255) or [r, g, b].
    source -- "display": colour as seen on screen through the Viewer's view
              transform (default; display/view taken from the Viewer unless
              given), or any OCIO colourspace/role name (e.g. "sRGB - Texture",
              "scene_linear", "ACEScct").
    target -- OCIO colourspace/role to convert to (default "scene_linear",
              the working space, i.e. what Constant/Grade knobs expect).
    Returns the converted [r, g, b]. Display-referred colours that the view
    transform cannot reach (very saturated) may come back with values outside 0-1.
    """
    rgb = _parse_color(color)
    used = {}
    if source == "display":
        d, v = _default_display_view()
        used = {"display": display or d, "view": view or v}
    # Sampling freshly made temp nodes has been seen to return 0,0,0 once, so
    # every result is checked by converting it back and comparing with the input.
    for _attempt in range(3):
        out = _run_chain(rgb, source, target, used, inverse=False)
        back = _run_chain(out, source, target, used, inverse=True)
        if all(abs(a - b) <= 1e-3 * max(1.0, abs(b)) for a, b in zip(back, rgb)):
            break
    else:
        raise RuntimeError("convert_color round trip failed: %s -> %s -> %s" % (rgb, out, back))
    res = {"input": rgb, "source": source, "target": target,
           "rgb": [round(x, 6) for x in out], "roundtrip": [round(x, 6) for x in back]}
    res.update(used)
    return res


def _run_chain(rgb, source, target, used, inverse):
    """source -> target (or target -> source when inverse) on temp nodes; returns RGB."""
    with temp_nodes() as made:
        tag = "_mcp_tmp_%s" % uuid.uuid4().hex[:10]

        def mk(cls, inp=None):
            n = getattr(nuke.nodes, cls)(**({"inputs": [inp]} if inp is not None else {}))
            n.setName(tag + "_" + cls, uncollide=True)
            made.append(n)
            return n

        last = mk("Constant")
        last["color"].setValue([rgb[0], rgb[1], rgb[2], 1.0])
        lin = "scene_linear" if source == "display" else source

        def colorspace(inp, a, b):
            if a == b:
                return inp
            cs = mk("OCIOColorSpace", inp)
            cs["in_colorspace"].setValue(a)
            cs["out_colorspace"].setValue(b)
            if cs["in_colorspace"].value() != a or cs["out_colorspace"].value() != b:
                raise ValueError("colourspace %r or %r not in this OCIO config" % (a, b))
            return cs

        def display(inp, invert):
            o = mk("OCIODisplay", inp)
            o["display"].setValue(used["display"])
            o["view"].setValue(used["view"])
            o["invert"].setValue(invert)
            if o["display"].value() != used["display"] or o["view"].value() != used["view"]:
                raise ValueError("display/view %r/%r not in this OCIO config"
                                 % (used["display"], used["view"]))
            return o

        if not inverse:
            if source == "display":
                last = display(last, True)
            last = colorspace(last, lin, target)
        else:
            last = colorspace(last, target, lin)
            if source == "display":
                last = display(last, False)
        return sample(last, channels=("rgba.red", "rgba.green", "rgba.blue"))
