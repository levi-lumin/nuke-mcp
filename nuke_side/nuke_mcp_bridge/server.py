"""Socket server that exposes registered commands to the MCP server.

Protocol (version 1): newline-delimited JSON over TCP on 127.0.0.1.
  request : {"id": <any>, "cmd": "<name>", "params": {...}}
  response: {"id": <same>, "ok": true,  "result": <json>}
         or {"id": <same>, "ok": false, "error": "<message>", "traceback": "<str>"}

Each client connection gets its own reader thread; command bodies are always
executed on Nuke's main thread (GUI: nuke.executeInMainThreadWithResult;
headless ``nuke -t``: a queue drained by ``serve_forever()``).
"""

import json
import os
import queue
import socket
import threading
import traceback

import nuke

from . import registry
from .serialize import jsonable

PROTOCOL_VERSION = 1
HOST = "127.0.0.1"
DEFAULT_PORT = 49512

_state = {"server": None}


def _log(msg):
    print("[nuke-mcp] " + msg)


# --------------------------------------------------------------------------- #
# Main-thread execution
# --------------------------------------------------------------------------- #
class _GuiRunner(object):
    def run(self, fn):
        return nuke.executeInMainThreadWithResult(fn)


class _HeadlessRunner(object):
    """Queue work for the main thread, which must be sitting in serve_forever()."""

    def __init__(self):
        self.q = queue.Queue()

    def run(self, fn):
        box = {}
        done = threading.Event()
        self.q.put((fn, box, done))
        done.wait()
        return box["result"]

    def pump(self, timeout=0.1):
        try:
            fn, box, done = self.q.get(timeout=timeout)
        except queue.Empty:
            return
        try:
            box["result"] = fn()
        except BaseException as e:  # never let the main loop die
            box["result"] = ("error", {"error": str(e), "traceback": traceback.format_exc()})
        done.set()


def invoke(cmd, params, use_undo=True):
    """Run a Command *on the current thread* (must be main). Returns ('ok', json)
    or ('error', {...}). Wraps undoable commands in one undo group, rolled back on
    error."""
    undo = None
    if use_undo and cmd.undo:
        undo = nuke.Undo()
        undo.begin(cmd.undo)
    try:
        result = cmd.func(**params)
        payload = jsonable(result)
    except Exception as e:
        if undo is not None:
            try:
                undo.cancel()
            except Exception:
                pass
            undo = None
        return ("error", {"error": "%s: %s" % (type(e).__name__, e), "traceback": traceback.format_exc()})
    finally:
        if undo is not None:
            undo.end()
    return ("ok", payload)


# --------------------------------------------------------------------------- #
# Server
# --------------------------------------------------------------------------- #
class BridgeServer(object):
    def __init__(self, port, headless):
        self.port = port
        self.headless = headless
        self.runner = _HeadlessRunner() if headless else _GuiRunner()
        self.sock = None
        self.running = False
        self.clients = set()
        self._lock = threading.Lock()

    # lifecycle ---------------------------------------------------------------
    def start(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((HOST, self.port))
        s.listen(8)
        s.settimeout(0.5)
        self.sock = s
        self.running = True
        t = threading.Thread(target=self._accept_loop, name="nuke-mcp-accept", daemon=True)
        t.start()
        _log("listening on %s:%d (%s)" % (HOST, self.port, "headless" if self.headless else "GUI"))

    def stop(self):
        self.running = False
        with self._lock:
            for c in list(self.clients):
                try:
                    c.shutdown(socket.SHUT_RDWR)
                    c.close()
                except OSError:
                    pass
            self.clients.clear()
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
        _log("stopped")

    # networking --------------------------------------------------------------
    def _accept_loop(self):
        while self.running:
            try:
                conn, _addr = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            conn.settimeout(None)
            with self._lock:
                self.clients.add(conn)
            threading.Thread(
                target=self._client_loop, args=(conn,), name="nuke-mcp-client", daemon=True
            ).start()

    def _client_loop(self, conn):
        f = conn.makefile("rwb")
        try:
            for line in f:
                if not self.running:
                    break
                line = line.strip()
                if not line:
                    continue
                resp = self._handle_line(line)
                f.write(json.dumps(resp).encode("utf-8") + b"\n")
                f.flush()
        except (OSError, ValueError):
            pass
        finally:
            with self._lock:
                self.clients.discard(conn)
            try:
                f.close()
                conn.close()
            except OSError:
                pass

    def _handle_line(self, line):
        rid = None
        try:
            req = json.loads(line.decode("utf-8"))
            rid = req.get("id")
            name = req.get("cmd")
            params = req.get("params") or {}
            if not isinstance(params, dict):
                raise TypeError("params must be an object")
        except Exception as e:
            return {"id": rid, "ok": False, "error": "bad request: %s" % e, "traceback": ""}

        cmd = registry.get(name)
        if cmd is None:
            return {
                "id": rid,
                "ok": False,
                "error": "unknown command %r (call list_commands)" % name,
                "traceback": "",
            }
        call = lambda: invoke(cmd, params)  # noqa: E731
        status, payload = self.runner.run(call) if cmd.main_thread else call()
        if status == "ok":
            return {"id": rid, "ok": True, "result": payload}
        payload.update(id=rid, ok=False)
        return payload


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def port():
    return int(os.environ.get("NUKE_MCP_PORT", DEFAULT_PORT))


def is_running():
    s = _state["server"]
    return bool(s and s.running)


def start(port_=None, headless=None):
    """Start the bridge. Returns True if listening."""
    if is_running():
        _log("already running on port %d" % _state["server"].port)
        return True
    if headless is None:
        headless = not nuke.GUI
    registry.load_commands()
    for err in registry.load_errors():
        _log("failed to load %s:\n%s" % (err["module"], err["traceback"]))
    srv = BridgeServer(port_ or port(), headless)
    try:
        srv.start()
    except OSError as e:
        _log("could not listen on port %d: %s (another Nuke already serving?)" % (srv.port, e))
        return False
    _state["server"] = srv
    return True


def stop():
    s = _state["server"]
    if s:
        s.stop()
    _state["server"] = None


def status():
    s = _state["server"]
    return {
        "running": is_running(),
        "port": s.port if s else port(),
        "headless": s.headless if s else (not nuke.GUI),
        "commands": len(registry.describe_all()),
    }


def serve_forever(port_=None):
    """Headless mode (``nuke -t``): start and process requests on this (main)
    thread until stop() is called, e.g. by the ``shutdown`` command."""
    # nuke -t starts with undo disabled; undo groups are how commands roll back
    # on error (and how batch is atomic), so turn it on.
    nuke.Undo.enable()
    if not start(port_, headless=True):
        raise RuntimeError("nuke-mcp: could not start server")
    srv = _state["server"]
    try:
        while srv.running:
            srv.runner.pump(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        stop()
