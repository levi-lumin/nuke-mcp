"""Core commands: handshake, introspection, Python execution, batching."""

import ast
import contextlib
import io
import os
import threading

import nuke

from .. import registry
from ..registry import command

_NAMESPACE = {}


def _namespace():
    if not _NAMESPACE:
        import nukescripts  # noqa: F401  (GUI and -t both have it)

        _NAMESPACE.update({"nuke": nuke, "nukescripts": nukescripts, "__name__": "__nuke_mcp__"})
    return _NAMESPACE


@command()
def ping():
    """Handshake: Nuke version, mode, current script and bridge protocol."""
    from .. import server

    return {
        "pong": True,
        "protocol": server.PROTOCOL_VERSION,
        "nuke_version": nuke.NUKE_VERSION_STRING,
        "nukex": bool(nuke.env.get("nukex")),
        "gui": bool(nuke.GUI),
        "pid": os.getpid(),
        "script": nuke.root().name(),
        "modified": bool(nuke.root().modified()),
    }


@command(main_thread=False)
def list_commands():
    """Every registered command with its signature and docstring, plus any
    command modules that failed to load."""
    return {
        "commands": registry.describe_all(),
        "load_errors": registry.load_errors(),
        "extension_dirs": registry.extension_dirs(),
    }


@command()
def reload_commands():
    """Re-import all built-in and extension command modules (no Nuke restart)."""
    n = registry.load_commands(reload=True)
    return {"commands": n, "load_errors": registry.load_errors()}


@command(undo="MCP: Python")
def exec_python(code, reset_namespace=False):
    """Run Python inside Nuke (one undo step). The namespace persists between
    calls and has `nuke` and `nukescripts`. If the last statement is an
    expression its value is returned as `result` (REPL style); otherwise the
    value of a variable named `result` is returned if the code set one.
    stdout/stderr are captured."""
    if reset_namespace:
        _NAMESPACE.clear()
    ns = _namespace()
    ns.pop("result", None)
    tree = ast.parse(code, "<mcp>", "exec")
    last_expr = None
    if tree.body and isinstance(tree.body[-1], ast.Expr):
        last_expr = ast.Expression(tree.body.pop().value)
    # exec/eval of caller code is this command's purpose. The bridge only listens
    # on 127.0.0.1, so the trust boundary is "processes run by this user".
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        exec(compile(tree, "<mcp>", "exec"), ns)
        if last_expr is not None:
            ns["result"] = eval(compile(last_expr, "<mcp>", "eval"), ns)
    return {"result": ns.get("result"), "stdout": out.getvalue(), "stderr": err.getvalue()}


@command(undo="MCP: batch")
def batch(calls, stop_on_error=True):
    """Run several commands in one main-thread hop and ONE undo step.
    `calls` is a list of {"cmd": name, "params": {...}}. With stop_on_error
    (default) the first failure raises, which rolls back the whole batch."""
    from ..server import invoke

    results = []
    for i, c in enumerate(calls):
        cmd = registry.get(c.get("cmd"))
        if cmd is None:
            raise KeyError("calls[%d]: unknown command %r" % (i, c.get("cmd")))
        if cmd.name == "batch":
            raise ValueError("calls[%d]: nested batch is not allowed" % i)
        status, payload = invoke(cmd, c.get("params") or {}, use_undo=False)
        if status == "error" and stop_on_error:
            raise RuntimeError("calls[%d] (%s) failed: %s" % (i, cmd.name, payload["error"]))
        results.append({"cmd": cmd.name, "ok": status == "ok", "result": payload if status == "ok" else payload["error"]})
    return results


@command()
def shutdown():
    """Stop the bridge server (headless: ends serve_forever and lets Nuke exit)."""
    from .. import server

    # Stop after this response has been sent.
    threading.Timer(0.2, server.stop).start()
    return {"stopping": True}
