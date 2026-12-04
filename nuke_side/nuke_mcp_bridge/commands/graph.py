"""Node-graph commands: inspect, create, edit, connect, delete nodes."""

import nuke

from ..registry import command
from ..serialize import jsonable, knob_value, node_path

# Knobs that are noise in a node summary.
_SKIP_KNOBS = {"xpos", "ypos", "selected", "name", "help", "onCreate", "onDestroy",
               "knobChanged", "updateUI", "autolabel", "panel", "indicators"}


# --------------------------------------------------------------------------- #
# helpers (importable by extension commands)
# --------------------------------------------------------------------------- #
def resolve_node(name):
    """Node by full dotted name; 'root' for the root. Raises KeyError."""
    if name in ("root", "Root", ""):
        return nuke.root()
    n = nuke.toNode(name)
    if n is None:
        raise KeyError("no node named %r" % name)
    return n


def resolve_group(name):
    if not name or name == "root":
        return nuke.root()
    g = resolve_node(name)
    if not isinstance(g, nuke.Group):
        raise TypeError("%r is a %s, not a Group" % (name, g.Class()))
    return g


def node_summary(n):
    inputs = []
    for i in range(n.inputs()):
        src = n.input(i)
        inputs.append(node_path(src) if src is not None else None)
    d = {
        "name": node_path(n),
        "class": n.Class(),
        "inputs": inputs,
        "pos": [n.xpos(), n.ypos()],
    }
    for k in ("label", "disable"):
        if k in n.knobs():
            v = n[k].value()
            if v:
                d[k] = v
    if n.isSelected() if hasattr(n, "isSelected") else False:
        d["selected"] = True
    return d


def set_knob(node, knob_name, value):
    """Set a knob from a JSON value. Forms:
      scalar / string / bool      -> knob.setValue(v)
      [a, b, c, ...]              -> per-channel setValue(v, i); a shorter list
                                     sets only the leading channels (RGB of RGBA)
      {"expression": "...", "channel": i?}  -> setExpression
      {"script": "..."}           -> fromScript (Nuke's .nk syntax)
      {"keys": {frame: value or [values]}}  -> keyframes
    Returns the knob's new value."""
    k = node.knobs().get(knob_name)
    if k is None:
        raise KeyError("%s has no knob %r" % (node_path(node), knob_name))
    if isinstance(value, dict):
        if "expression" in value:
            ch = value.get("channel")
            if ch is None:
                k.setExpression(value["expression"])
            else:
                k.setExpression(value["expression"], int(ch))
        elif "script" in value:
            k.fromScript(value["script"])
        elif "keys" in value:
            k.setAnimated()
            for frame, v in value["keys"].items():
                if isinstance(v, (list, tuple)):
                    for i, x in enumerate(v):
                        k.setValueAt(x, float(frame), i)
                else:
                    k.setValueAt(v, float(frame))
        else:
            raise ValueError("dict value needs 'expression', 'script' or 'keys'")
    elif isinstance(value, (list, tuple)):
        if isinstance(k, nuke.Array_Knob) and not isinstance(k, nuke.Enumeration_Knob):
            if hasattr(k, "clearAnimated") and k.isAnimated():
                k.clearAnimated()
            if len(value) > k.arraySize():
                raise ValueError("%s.%s takes at most %d values, got %d"
                                 % (node_path(node), knob_name, k.arraySize(), len(value)))
            # Fewer values than channels sets the leading ones only (e.g. RGB of an RGBA colour).
            for i, x in enumerate(value):
                k.setValue(x, i)
        else:
            k.setValue(value)
    else:
        k.setValue(value)
    return knob_value(k)


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #
@command()
def list_nodes(group="root", node_class=None, recursive=False, selected_only=False, name_contains=None):
    """List nodes (name, class, inputs, position, label). Filter by class
    (e.g. "Constant"), substring of name, selection; recursive descends into Groups."""
    with resolve_group(group):
        nodes = nuke.allNodes(recurseGroups=bool(recursive))
    out = []
    for n in nodes:
        if node_class and n.Class() != node_class:
            continue
        if selected_only and not n.isSelected():
            continue
        if name_contains and name_contains.lower() not in n.fullName().lower():
            continue
        out.append(node_summary(n))
    out.sort(key=lambda d: d["name"])
    return out


@command()
def get_node(name, knobs="non_default"):
    """One node in detail. knobs: "non_default" (default), "all", "none", or a
    list of knob names. Also returns its dependents (downstream nodes)."""
    n = resolve_node(name)
    d = node_summary(n) if n is not nuke.root() else {"name": "root", "class": "Root"}
    if n is not nuke.root():
        d["dependents"] = sorted(node_path(x) for x in n.dependent(nuke.INPUTS | nuke.HIDDEN_INPUTS, False))
    all_k = n.knobs()
    if knobs == "none":
        return d
    if isinstance(knobs, (list, tuple)):
        missing = [k for k in knobs if k not in all_k]
        if missing:
            raise KeyError("%s has no knob(s) %s" % (node_path(n), missing))
        sel = [all_k[k] for k in knobs]
    elif knobs == "all":
        sel = [k for k in all_k.values() if k.name() not in _SKIP_KNOBS]
    else:
        sel = [k for k in all_k.values() if k.name() not in _SKIP_KNOBS and k.notDefault()]
    d["knobs"] = {k.name(): knob_value(k) for k in sel}
    return d


@command(undo="MCP: set knobs")
def set_knobs(changes):
    """Set knobs on one or more nodes in ONE undo step.
    changes = {"Constant1": {"color": [1, 0.14, 0, 1]}, "Blur1": {"size": 4}}.
    Values: scalar, list (per channel; [r, g, b] on an RGBA knob keeps alpha), {"expression": str, "channel": i?},
    {"script": str} or {"keys": {frame: value}}. Position via "xpos"/"ypos".
    Returns the new values."""
    out = {}
    for node_name, knobs in changes.items():
        n = resolve_node(node_name)
        out[node_path(n)] = {k: set_knob(n, k, v) for k, v in knobs.items()}
    return out


@command(undo="MCP: create node")
def create_node(node_class, name=None, knobs=None, inputs=None, group="root", position=None):
    """Create a node without touching the selection. inputs: list of source node
    names (null to leave an input empty). position: [x, y]; omitted = placed
    automatically under input 0."""
    with resolve_group(group):
        ctor = getattr(nuke.nodes, node_class, None)
        if ctor is None:
            raise ValueError("unknown node class %r" % node_class)
        n = ctor()
        try:
            if name:
                n.setName(name, uncollide=True)
            for i, src in enumerate(inputs or []):
                n.setInput(i, resolve_node(src) if src else None)
            for k, v in (knobs or {}).items():
                set_knob(n, k, v)
            if position:
                n.setXYpos(int(position[0]), int(position[1]))
            else:
                n.autoplace()
        except Exception:
            nuke.delete(n)
            raise
    return node_summary(n)


@command(undo="MCP: delete nodes")
def delete_nodes(names):
    """Delete nodes by name."""
    nodes = [resolve_node(x) for x in names]
    for n in nodes:
        nuke.delete(n)
    return {"deleted": list(names)}


@command(undo="MCP: set inputs")
def set_inputs(node, inputs):
    """Connect inputs. inputs = {"0": "Read1", "1": null} (index -> source name,
    null disconnects)."""
    n = resolve_node(node)
    for idx, src in inputs.items():
        n.setInput(int(idx), resolve_node(src) if src else None)
    return node_summary(n)


@command(undo="MCP: rename")
def rename_node(name, new_name):
    """Rename a node. Returns the name it actually got."""
    n = resolve_node(name)
    n.setName(new_name, uncollide=True)
    return {"name": node_path(n)}


@command()
def select_nodes(names, add=False):
    """Select nodes (replacing the selection unless add=True)."""
    if not add:
        for n in nuke.selectedNodes():
            n.setSelected(False)
    for x in names:
        resolve_node(x).setSelected(True)
    return {"selected": [node_path(n) for n in nuke.selectedNodes()]}


@command()
def knob_info(name, knob):
    """A knob's class, value, tooltip, and (for menus) the allowed values."""
    n = resolve_node(name)
    k = n.knobs().get(knob)
    if k is None:
        raise KeyError("%s has no knob %r" % (node_path(n), knob))
    d = knob_value(k)
    d.update(label=k.label(), tooltip=k.tooltip(), script=k.toScript())
    if isinstance(k, nuke.Enumeration_Knob):
        d["values"] = list(k.values())
    if isinstance(k, nuke.Array_Knob):
        d["array_size"] = k.arraySize()
    return jsonable(d)
