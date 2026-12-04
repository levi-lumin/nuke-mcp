"""Command registry for the Nuke MCP bridge.

A *command* is a plain Python function registered with ``@command``. The bridge
server looks commands up by name and runs them on Nuke's main thread.

Commands are discovered from:
  1. every module in ``nuke_mcp_bridge/commands/`` (built-ins), and
  2. every ``*.py`` file in the extension directories: ``~/.nuke/nuke_mcp_commands/``
     plus any directories listed in ``NUKE_MCP_COMMAND_PATHS`` (os.pathsep-separated).

``reload_commands()`` re-imports all of them, so new or edited commands go live
without restarting Nuke.
"""

import importlib
import importlib.util
import inspect
import os
import pkgutil
import sys
import traceback

_COMMANDS = {}
_EXTENSION_MODULE_PREFIX = "nuke_mcp_ext_"
_load_errors = []


class Command(object):
    __slots__ = ("name", "func", "undo", "main_thread", "module")

    def __init__(self, name, func, undo, main_thread):
        self.name = name
        self.func = func
        self.undo = undo
        self.main_thread = main_thread
        self.module = func.__module__

    def describe(self):
        try:
            sig = str(inspect.signature(self.func))
        except (TypeError, ValueError):
            sig = "(...)"
        return {
            "name": self.name,
            "signature": sig,
            "doc": inspect.getdoc(self.func) or "",
            "undoable": bool(self.undo),
            "module": self.module,
        }


def command(name=None, undo=None, main_thread=True):
    """Register a function as a bridge command.

    name        -- command name (defaults to the function name)
    undo        -- undo-group label. Set it for commands that change the script:
                   the whole command becomes one Ctrl+Z step and is rolled back
                   if it raises.
    main_thread -- run on Nuke's main thread (default; required for nearly all
                   nuke API calls). Only pure-Python helpers should set False.

    Parameters arrive as keyword arguments from the JSON request, so give every
    parameter a sensible name and default; the docstring is shown to the client.
    """

    def deco(func):
        n = name or func.__name__
        _COMMANDS[n] = Command(n, func, undo, main_thread)
        return func

    return deco


def get(name):
    return _COMMANDS.get(name)


def describe_all():
    return sorted((c.describe() for c in _COMMANDS.values()), key=lambda d: d["name"])


def load_errors():
    return list(_load_errors)


def extension_dirs():
    dirs = [os.path.join(os.path.expanduser("~"), ".nuke", "nuke_mcp_commands")]
    extra = os.environ.get("NUKE_MCP_COMMAND_PATHS", "")
    dirs += [d for d in extra.split(os.pathsep) if d]
    return dirs


def _load_builtin(reload):
    from . import commands as pkg

    for info in pkgutil.iter_modules(pkg.__path__):
        modname = pkg.__name__ + "." + info.name
        try:
            if reload and modname in sys.modules:
                importlib.reload(sys.modules[modname])
            else:
                importlib.import_module(modname)
        except Exception:
            _load_errors.append({"module": modname, "traceback": traceback.format_exc()})


def _load_extensions():
    for d in extension_dirs():
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".py") or fn.startswith("_"):
                continue
            path = os.path.join(d, fn)
            modname = _EXTENSION_MODULE_PREFIX + fn[:-3]
            try:
                spec = importlib.util.spec_from_file_location(modname, path)
                mod = importlib.util.module_from_spec(spec)
                sys.modules[modname] = mod
                spec.loader.exec_module(mod)
            except Exception:
                _load_errors.append({"module": path, "traceback": traceback.format_exc()})


def load_commands(reload=False):
    """(Re)load all commands. Returns the number registered."""
    del _load_errors[:]
    _COMMANDS.clear()
    _load_builtin(reload)
    _load_extensions()
    return len(_COMMANDS)
