"""Turn Nuke objects and knob values into JSON-safe data."""

import math

import nuke


def node_path(node):
    """Full dotted path of a node (``Group1.Blur1``); ``root`` for the root."""
    try:
        if node is nuke.root():
            return "root"
    except Exception:
        pass
    return node.fullName()


def knob_value(knob):
    """JSON-safe current value of a knob, plus expression/animation info."""
    out = {"class": knob.Class()}
    try:
        if isinstance(knob, nuke.Array_Knob) and not isinstance(
            knob, (nuke.Enumeration_Knob, nuke.Boolean_Knob)
        ):
            n = knob.arraySize()
            if n > 1:
                out["value"] = [jsonable(knob.value(i)) for i in range(n)]
            else:
                out["value"] = jsonable(knob.value())
            if knob.hasExpression():
                out["expression"] = knob.toScript()
            if knob.isAnimated():
                out["animated"] = True
        else:
            out["value"] = jsonable(knob.value())
    except Exception:
        try:
            out["script"] = knob.toScript()
        except Exception as e:
            out["error"] = str(e)
    return out


def jsonable(v, _depth=0):
    """Best-effort conversion of any value to JSON-compatible data."""
    if _depth > 20:
        return repr(v)
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return str(v)
        return v
    if isinstance(v, dict):
        return {str(k): jsonable(x, _depth + 1) for k, x in v.items()}
    if isinstance(v, (list, tuple, set, frozenset)):
        return [jsonable(x, _depth + 1) for x in v]
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    if isinstance(v, nuke.Node):
        return {"node": node_path(v), "class": v.Class()}
    if isinstance(v, nuke.Knob):
        return knob_value(v)
    return repr(v)
